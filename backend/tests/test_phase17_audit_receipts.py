"""Phase 17 Audit Integrity and Receipts tests against live Neon PostgreSQL."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.exc import ProgrammingError

from app.core.config import get_settings
from app.core.security import auth_rate_limiter
from app.database.connection import dispose_engine, get_engine
from app.main import create_app
from app.services.audit_receipts import (
    canonicalize_json,
    compute_receipt_hash,
    redact_secrets,
)


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    dispose_engine()
    get_settings.cache_clear()
    auth_rate_limiter.reset()
    if not get_settings().is_database_configured:
        pytest.skip("Neon DATABASE_URL not configured")
    monkeypatch.setenv("AUTH_RATE_LIMIT_MAX", "200")
    get_settings.cache_clear()
    with TestClient(create_app()) as tc:
        yield tc
    dispose_engine()
    get_settings.cache_clear()


@contextmanager
def _owner_connection() -> Iterator[Connection]:
    """Connect as the database owner, who can alter receipts (the runtime role cannot)."""
    settings = get_settings()
    url = settings.direct_database_url or settings.effective_database_url
    engine = create_engine(url)
    try:
        with engine.begin() as conn:
            yield conn
    finally:
        engine.dispose()


def _cleanup(emails: list[str]) -> None:
    with get_engine().begin() as conn:
        for email in emails:
            row = conn.execute(text("SELECT id FROM users WHERE email = :e"), {"e": email}).first()
            if row:
                uid = row[0]
                conn.execute(text("SELECT set_config('app.current_user_id', :u, true)"), {"u": str(uid)})
                conn.execute(text("DELETE FROM workspaces WHERE created_by_user_id = :u"), {"u": uid})
                conn.execute(text("DELETE FROM users WHERE id = :u"), {"u": uid})


def test_canonicalization_stable_digest_and_redaction() -> None:
    a = {"b": 1, "a": {"z": True, "y": "hello"}, "api_key": "super-secret"}
    b = {"a": {"y": "hello", "z": True}, "api_key": "super-secret", "b": 1}
    assert canonicalize_json(a) == canonicalize_json(b)
    redacted = redact_secrets(a)
    assert redacted["api_key"] == "[REDACTED]"

    ws = uuid.uuid4()
    h1 = compute_receipt_hash(
        schema_version="1.0",
        workspace_id=ws,
        sequence_number=1,
        previous_receipt_hash=None,
        event_type="policy_decision",
        event_ref_type="security_decision",
        event_ref_id="dec-1",
        recorded_at_iso="2026-12-22T00:00:00+00:00",
        envelope={"b": 1, "a": 2},
    )
    h2 = compute_receipt_hash(
        schema_version="1.0",
        workspace_id=ws,
        sequence_number=1,
        previous_receipt_hash=None,
        event_type="policy_decision",
        event_ref_type="security_decision",
        event_ref_id="dec-1",
        recorded_at_iso="2026-12-22T00:00:00+00:00",
        envelope={"a": 2, "b": 1},
    )
    assert h1 == h2


def test_phase17_audit_chain_tampering_missing_reorder_export_and_isolation(
    client: TestClient,
) -> None:
    owner_email = f"p17-o-{uuid.uuid4().hex[:8]}@phase17.test"
    admin_email = f"p17-a-{uuid.uuid4().hex[:8]}@phase17.test"
    other_email = f"p17-x-{uuid.uuid4().hex[:8]}@phase17.test"
    pw = "StrongTestPassword!123"
    try:
        o = client.post("/api/v1/auth/register", json={"email": owner_email, "password": pw, "full_name": "P17 Owner", "workspace_name": "P17 WS"}).json()["data"]
        a = client.post("/api/v1/auth/register", json={"email": admin_email, "password": pw, "full_name": "P17 Admin", "workspace_name": "P17 A WS"}).json()["data"]
        x = client.post("/api/v1/auth/register", json={"email": other_email, "password": pw, "full_name": "P17 Other", "workspace_name": "P17 X WS"}).json()["data"]

        ho = {"Authorization": f"Bearer {o['access_token']}"}
        ha = {"Authorization": f"Bearer {a['access_token']}"}
        hx = {"Authorization": f"Bearer {x['access_token']}"}
        ws = o["workspaces"][0]["id"]
        au = f"/api/v1/workspaces/{ws}/audit"
        client.post(f"/api/v1/workspaces/{ws}/members", headers=ho, json={"email": admin_email, "role": "admin"})

        # Setup repo, agent, contract, proposal -> generate policy, approval, execution receipts
        repo = client.post(f"/api/v1/workspaces/{ws}/repositories", headers=ho, json={"full_name": "acme/p17-repo"}).json()["data"]
        reg = client.post(
            f"/api/v1/workspaces/{ws}/agents/register",
            headers=ho,
            json={"name": "P17 Agent", "slug": "p17-agent", "capabilities": ["read_issue", "add_label"]},
        ).json()["data"]
        exp = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        contract = client.post(
            f"/api/v1/workspaces/{ws}/contracts",
            headers=ho,
            json={
                "code": "CTR-P17",
                "title": "P17 Contract",
                "task_statement": "Analyze issues and add labels.",
                "repository_id": repo["id"],
                "expires_at": exp,
                "spec": {"allowed_actions": ["read_issue", "add_label"], "allowed_resources": ["issues/**"]},
            },
        ).json()["data"]
        client.post(f"/api/v1/workspaces/{ws}/contracts/{contract['id']}/activate", headers=ho)
        p1 = client.post(
            "/api/v1/adapter/proposals",
            headers={"X-Agent-Key": reg["api_key"]},
            json={
                "repository_id": repo["id"],
                "task_ref": "t-17",
                "action_type": "read_issue",
                "target_resource": "issues/17",
                "explanation": "Read issue",
                "request_correlation_id": f"p17-{uuid.uuid4().hex[:8]}",
            },
        ).json()["data"]["proposal_id"]

        client.post(f"/api/v1/workspaces/{ws}/verifications/proposals/{p1}", headers=ho)
        dec_id = client.post(f"/api/v1/workspaces/{ws}/policy-engine/evaluate/proposals/{p1}", headers=ho).json()["data"]["id"]
        appr = client.post(f"/api/v1/workspaces/{ws}/approvals", headers=ho, json={"decision_id": dec_id}).json()["data"]
        client.post(f"/api/v1/workspaces/{ws}/approvals/{appr['id']}/approve", headers=ha, json={"note": "ok"})
        client.post(f"/api/v1/workspaces/{ws}/executions/dry-run/proposals/{p1}", headers=ho, json={"idempotency_key": "p17-dr-1"})

        # 1. Verify intact chain across policy_decision -> approval_created -> approval_approved -> execution_completed
        listed = sorted(
            client.get(f"{au}/receipts", headers=ho).json()["data"]["items"],
            key=lambda r: r["sequence_number"],
        )
        assert len(listed) == 4
        assert [r["event_type"] for r in listed] == [
            "policy_decision",
            "approval_created",
            "approval_approved",
            "execution_completed",
        ]
        assert [r["sequence_number"] for r in listed] == [1, 2, 3, 4]
        assert listed[0]["previous_receipt_hash"] is None
        assert listed[1]["previous_receipt_hash"] == listed[0]["receipt_hash"]

        ver_full = client.get(f"{au}/verify-chain", headers=ho).json()["data"]
        assert ver_full["intact"] is True
        assert ver_full["checked_count"] == 4
        assert ver_full["external_anchoring_status"] == "not_implemented"
        assert "database administrator" in ver_full["dba_immutability_disclaimer"].lower()

        # Segment verification
        ver_seg = client.get(f"{au}/verify-chain?from_seq=2&to_seq=3", headers=ho).json()["data"]
        assert ver_seg["intact"] is True
        assert ver_seg["checked_count"] == 2

        # Single verify & export
        sv = client.get(f"{au}/receipts/{listed[0]['id']}/verify", headers=ho).json()["data"]
        assert sv["valid"] is True
        exp_resp = client.get(f"{au}/export", headers=ho).json()["data"]
        assert exp_resp["count"] == 4
        assert exp_resp["chain_verification"]["intact"] is True

        # 2. Read-only protection: no PUT/PATCH/DELETE allowed
        assert client.patch(f"{au}/receipts/{listed[0]['id']}", headers=ho, json={}).status_code in (404, 405)
        assert client.delete(f"{au}/receipts/{listed[0]['id']}", headers=ho).status_code in (404, 405)
        assert client.put(f"{au}/receipts/{listed[0]['id']}", headers=ho, json={}).status_code in (404, 405)

        # 3. Cross-workspace isolation -> 403
        assert client.get(f"{au}/receipts", headers=hx).status_code == 403
        assert client.get(f"{au}/receipts/{listed[0]['id']}", headers=hx).status_code == 403
        assert client.get(f"{au}/receipts/{listed[0]['id']}/verify", headers=hx).status_code == 403
        assert client.get(f"{au}/verify-chain", headers=hx).status_code == 403
        assert client.get(f"{au}/export", headers=hx).status_code == 403

        # 4. The restricted runtime role cannot edit receipts at all
        with get_engine().connect() as conn:
            if conn.execute(text("SELECT current_user")).scalar() == "aegisci_runtime":
                with pytest.raises(ProgrammingError, match="permission denied"):
                    conn.execute(text("UPDATE audit_receipts SET event_type = 'x'"))

        # Tampering detection: the database owner alters an envelope -> ALTERED_CONTENT
        with _owner_connection() as conn:
            conn.execute(text("SELECT set_config('app.current_workspace_id', :w, true)"), {"w": ws})
            conn.execute(
                text("UPDATE audit_receipts SET envelope_json = CAST(:payload AS jsonb) WHERE id = :id"),
                {"id": listed[1]["id"], "payload": '{"tampered":true}'},
            )
        ver_tamp = client.get(f"{au}/verify-chain", headers=ho).json()["data"]
        assert ver_tamp["intact"] is False
        assert any(i["code"] == "ALTERED_CONTENT" for i in ver_tamp["issues"])

        # 5. Missing record detection: delete sequence 3 -> MISSING_SEQUENCE + BROKEN_CHAIN_LINK
        with _owner_connection() as conn:
            conn.execute(text("SELECT set_config('app.current_workspace_id', :w, true)"), {"w": ws})
            conn.execute(text("DELETE FROM audit_receipts WHERE id = :id"), {"id": listed[2]["id"]})
        ver_gap = client.get(f"{au}/verify-chain", headers=ho).json()["data"]
        assert ver_gap["intact"] is False
        gap_codes = {i["code"] for i in ver_gap["issues"]}
        assert "MISSING_SEQUENCE" in gap_codes
        assert "BROKEN_CHAIN_LINK" in gap_codes
    finally:
        _cleanup([owner_email, admin_email, other_email])
