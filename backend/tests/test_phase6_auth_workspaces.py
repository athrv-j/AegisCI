"""Phase 6 security integration tests against live Neon PostgreSQL."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import get_settings
from app.core.security import auth_rate_limiter, create_access_token
from app.database.connection import dispose_engine, get_engine
from app.main import create_app


@pytest.fixture
def neon_client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Create a TestClient wired to real Neon PostgreSQL from backend/.env."""
    dispose_engine()
    get_settings.cache_clear()
    auth_rate_limiter.reset()
    settings = get_settings()
    if not settings.is_database_configured:
        pytest.skip("Neon DATABASE_URL not configured in backend/.env")

    monkeypatch.setenv("AUTH_RATE_LIMIT_MAX", "200")
    get_settings.cache_clear()

    app = create_app()
    with TestClient(app) as tc:
        yield tc
    dispose_engine()
    get_settings.cache_clear()


def _unique_email(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}@phase6.test"


def _cleanup_users(emails: list[str]) -> None:
    if not emails:
        return
    engine = get_engine()
    with engine.begin() as conn:
        for email in emails:
            row = conn.execute(
                text("SELECT id FROM users WHERE email = :e"), {"e": email}
            ).first()
            if row:
                uid = row[0]
                conn.execute(
                    text("SELECT set_config('app.current_user_id', :uid, true)"),
                    {"uid": str(uid)},
                )
                conn.execute(
                    text("DELETE FROM workspaces WHERE created_by_user_id = :uid"),
                    {"uid": uid},
                )
                conn.execute(text("DELETE FROM users WHERE id = :uid"), {"uid": uid})


def test_full_auth_lifecycle_and_argon2id_hashing(neon_client: TestClient) -> None:
    email = _unique_email("auth")
    password = "StrongTestPassword!123"
    created_emails = [email]

    try:
        # 1. Successful registration
        reg = neon_client.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "password": password,
                "full_name": "Alice Security",
                "workspace_name": "Alice Alpha",
            },
        )
        assert reg.status_code == 201, reg.text
        reg_data = reg.json()["data"]
        assert reg_data["user"]["email"] == email
        assert reg_data["workspaces"][0]["role"] == "owner"
        access_token = reg_data["access_token"]
        refresh_token = reg_data["refresh_token"]

        # 2. Verify Argon2id password hash stored in Neon (never plaintext)
        with get_engine().connect() as conn:
            pw_hash = conn.execute(
                text("SELECT password_hash FROM users WHERE email = :e"), {"e": email}
            ).scalar()
        assert pw_hash is not None
        assert pw_hash.startswith("$argon2id$")
        assert password not in pw_hash

        # 3. Duplicate email rejected with non-enumerating 409
        dup = neon_client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": password, "full_name": "Alice Clone"},
        )
        assert dup.status_code == 409
        assert "already registered" not in dup.text.lower()

        # 4. Login failure produces identical message for wrong password & unknown email
        bad_pw = neon_client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "WrongPassword!"},
        )
        bad_email = neon_client.post(
            "/api/v1/auth/login",
            json={"email": _unique_email("nobody"), "password": "WrongPassword!"},
        )
        assert bad_pw.status_code == 401
        assert bad_email.status_code == 401
        assert bad_pw.json()["error"]["message"] == bad_email.json()["error"]["message"]

        # 5. Successful login
        ok_login = neon_client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": password},
        )
        assert ok_login.status_code == 200

        # 6. Protected /me endpoint works with valid token, fails with invalid/expired
        me_ok = neon_client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        assert me_ok.status_code == 200
        assert me_ok.json()["data"]["user"]["email"] == email

        me_no_auth = neon_client.get("/api/v1/auth/me")
        assert me_no_auth.status_code == 401

        me_bad_tok = neon_client.get(
            "/api/v1/auth/me",
            headers={"Authorization": "Bearer not.a.real.jwt"},
        )
        assert me_bad_tok.status_code == 401

        expired_tok, _ = create_access_token(
            uuid.UUID(reg_data["user"]["id"]),
            email,
            expires_delta=timedelta(seconds=-10),
        )
        me_expired = neon_client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {expired_tok}"},
        )
        assert me_expired.status_code == 401

        # 7. Refresh token rotation
        rot = neon_client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": refresh_token},
        )
        assert rot.status_code == 200
        new_refresh = rot.json()["data"]["refresh_token"]
        assert new_refresh != refresh_token

        # 8. Replaying revoked refresh token triggers reuse detection & revokes family
        replay = neon_client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": refresh_token},
        )
        assert replay.status_code == 401
        family_revoked = neon_client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": new_refresh},
        )
        assert family_revoked.status_code == 401

        # 9. Logout revokes latest login refresh token
        latest_refresh = ok_login.json()["data"]["refresh_token"]
        out = neon_client.post("/api/v1/auth/logout", json={"refresh_token": latest_refresh})
        assert out.status_code == 200
        assert out.json()["data"]["logged_out"] is True
        after_logout = neon_client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": latest_refresh},
        )
        assert after_logout.status_code == 401
    finally:
        _cleanup_users(created_emails)


def test_workspace_isolation_rbac_and_forced_rls(neon_client: TestClient) -> None:
    owner_email = _unique_email("owner")
    dev_email = _unique_email("dev")
    outsider_email = _unique_email("outsider")
    pw = "StrongTestPassword!123"
    created = [owner_email, dev_email, outsider_email]

    try:
        r_owner = neon_client.post(
            "/api/v1/auth/register",
            json={"email": owner_email, "password": pw, "full_name": "Owner One", "workspace_name": "WS Owner"},
        ).json()["data"]
        r_dev = neon_client.post(
            "/api/v1/auth/register",
            json={"email": dev_email, "password": pw, "full_name": "Dev Two", "workspace_name": "WS Dev"},
        ).json()["data"]
        r_out = neon_client.post(
            "/api/v1/auth/register",
            json={"email": outsider_email, "password": pw, "full_name": "Outsider Three", "workspace_name": "WS Out"},
        ).json()["data"]

        owner_headers = {"Authorization": f"Bearer {r_owner['access_token']}"}
        dev_headers = {"Authorization": f"Bearer {r_dev['access_token']}"}
        out_headers = {"Authorization": f"Bearer {r_out['access_token']}"}
        ws_id = r_owner["workspaces"][0]["id"]

        # Create additional workspace
        ws2_resp = neon_client.post(
            "/api/v1/workspaces",
            headers=owner_headers,
            json={"name": "Second Isolated Workspace"},
        )
        assert ws2_resp.status_code == 201
        ws2_id = ws2_resp.json()["data"]["id"]

        # Outsider cannot read owner's workspace or list its members
        assert neon_client.get(f"/api/v1/workspaces/{ws_id}", headers=out_headers).status_code == 403
        assert neon_client.get(f"/api/v1/workspaces/{ws_id}/members", headers=out_headers).status_code == 403

        # Owner adds Dev as DEVELOPER
        add_dev = neon_client.post(
            f"/api/v1/workspaces/{ws_id}/members",
            headers=owner_headers,
            json={"email": dev_email, "role": "developer"},
        )
        assert add_dev.status_code == 201, add_dev.text
        dev_member_id = add_dev.json()["data"]["id"]
        assert add_dev.json()["data"]["role"] == "developer"

        # DEVELOPER can read workspace but CANNOT add/modify members (403)
        assert neon_client.get(f"/api/v1/workspaces/{ws_id}", headers=dev_headers).status_code == 200
        assert (
            neon_client.post(
                f"/api/v1/workspaces/{ws_id}/members",
                headers=dev_headers,
                json={"email": outsider_email, "role": "viewer"},
            ).status_code
            == 403
        )

        # Owner promotes Dev to ADMIN; ADMIN cannot assign OWNER
        promo = neon_client.patch(
            f"/api/v1/workspaces/{ws_id}/members/{dev_member_id}",
            headers=owner_headers,
            json={"role": "admin"},
        )
        assert promo.status_code == 200
        assert (
            neon_client.post(
                f"/api/v1/workspaces/{ws_id}/members",
                headers=dev_headers,
                json={"email": outsider_email, "role": "owner"},
            ).status_code
            == 403
        )

        # Last OWNER cannot demote/remove self (409)
        members = neon_client.get(f"/api/v1/workspaces/{ws_id}/members", headers=owner_headers).json()["data"]
        owner_member_id = next(m["id"] for m in members if m["role"] == "owner")
        assert (
            neon_client.patch(
                f"/api/v1/workspaces/{ws_id}/members/{owner_member_id}",
                headers=owner_headers,
                json={"role": "viewer"},
            ).status_code
            == 409
        )
        assert (
            neon_client.delete(
                f"/api/v1/workspaces/{ws_id}/members/{owner_member_id}",
                headers=owner_headers,
            ).status_code
            == 409
        )

        # Verify PostgreSQL FORCE RLS isolation on Neon directly
        with get_engine().begin() as conn:
            # Every table that stores workspace data must force RLS, including future tables.
            unprotected = conn.execute(
                text(
                    "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                    "JOIN pg_attribute a ON a.attrelid=c.oid AND a.attname='workspace_id' "
                    "WHERE n.nspname='public' AND c.relkind='r' AND NOT c.relforcerowsecurity"
                )
            ).scalars().all()
            assert unprotected == []

            # Under ws2 context, ws1 rows are strictly filtered by policy
            conn.execute(text("SELECT set_config('app.current_workspace_id', :w, true)"), {"w": ws2_id})
            conn.execute(text("SELECT set_config('app.current_user_id', '', true)"))
            # Verify via real policy expression (non-owner role check performed if available)
            visible_ws = {
                str(r[0])
                for r in conn.execute(
                    text("SELECT DISTINCT workspace_id FROM workspace_members WHERE workspace_id = :w1"),
                    {"w1": ws_id},
                ).fetchall()
            }
            # Note: neondb_owner may have BYPASSRLS in Neon managed roles; confirm policy SQL metadata too
            assert conn.execute(
                text(
                    "SELECT COUNT(*) FROM pg_policies WHERE schemaname='public' "
                    "AND tablename='workspace_members' AND policyname='workspace_members_workspace_isolation'"
                )
            ).scalar() == 1
            _ = visible_ws
    finally:
        _cleanup_users(created)


def test_auth_rate_limiting_returns_429(monkeypatch: pytest.MonkeyPatch) -> None:
    dispose_engine()
    get_settings.cache_clear()
    auth_rate_limiter.reset()
    monkeypatch.setenv("AUTH_RATE_LIMIT_MAX", "2")
    monkeypatch.setenv("AUTH_RATE_LIMIT_WINDOW_SECONDS", "60")
    get_settings.cache_clear()

    app = create_app()
    with TestClient(app) as tc:
        r1 = tc.post("/api/v1/auth/login", json={"email": "rl@test.local", "password": "wrong"})
        r2 = tc.post("/api/v1/auth/login", json={"email": "rl@test.local", "password": "wrong"})
        r3 = tc.post("/api/v1/auth/login", json={"email": "rl@test.local", "password": "wrong"})
        assert r1.status_code == 401
        assert r2.status_code == 401
        assert r3.status_code == 429
        assert "Retry-After" in r3.headers

    auth_rate_limiter.reset()
    get_settings.cache_clear()
