"""Phase 16 Human Approval System tests against live Neon PostgreSQL."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import get_settings
from app.core.security import auth_rate_limiter
from app.database.connection import dispose_engine, get_engine
from app.main import create_app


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


def _cleanup(emails: list[str]) -> None:
    with get_engine().begin() as conn:
        for email in emails:
            row = conn.execute(text("SELECT id FROM users WHERE email = :e"), {"e": email}).first()
            if row:
                uid = row[0]
                conn.execute(text("SELECT set_config('app.current_user_id', :u, true)"), {"u": str(uid)})
                conn.execute(text("DELETE FROM workspaces WHERE created_by_user_id = :u"), {"u": uid})
                conn.execute(text("DELETE FROM users WHERE id = :u"), {"u": uid})


def test_phase16_approvals_sod_rbac_binding_expiry_replay_and_isolation(
    client: TestClient,
) -> None:
    owner_email = f"p16-o-{uuid.uuid4().hex[:8]}@phase16.test"
    admin_email = f"p16-a-{uuid.uuid4().hex[:8]}@phase16.test"
    viewer_email = f"p16-v-{uuid.uuid4().hex[:8]}@phase16.test"
    other_email = f"p16-x-{uuid.uuid4().hex[:8]}@phase16.test"
    pw = "StrongTestPassword!123"
    try:
        o = client.post("/api/v1/auth/register", json={"email": owner_email, "password": pw, "full_name": "P16 Owner", "workspace_name": "P16 WS"}).json()["data"]
        a = client.post("/api/v1/auth/register", json={"email": admin_email, "password": pw, "full_name": "P16 Admin", "workspace_name": "P16 A WS"}).json()["data"]
        v = client.post("/api/v1/auth/register", json={"email": viewer_email, "password": pw, "full_name": "P16 Viewer", "workspace_name": "P16 V WS"}).json()["data"]
        x = client.post("/api/v1/auth/register", json={"email": other_email, "password": pw, "full_name": "P16 Other", "workspace_name": "P16 X WS"}).json()["data"]

        ho = {"Authorization": f"Bearer {o['access_token']}"}
        ha = {"Authorization": f"Bearer {a['access_token']}"}
        hv = {"Authorization": f"Bearer {v['access_token']}"}
        hx = {"Authorization": f"Bearer {x['access_token']}"}
        ws = o["workspaces"][0]["id"]
        ap = f"/api/v1/workspaces/{ws}/approvals"

        # Add admin & viewer to workspace
        client.post(f"/api/v1/workspaces/{ws}/members", headers=ho, json={"email": admin_email, "role": "admin"})
        client.post(f"/api/v1/workspaces/{ws}/members", headers=ho, json={"email": viewer_email, "role": "viewer"})

        # Setup repo, agent, contract with approval requirement, policy decision
        repo = client.post(f"/api/v1/workspaces/{ws}/repositories", headers=ho, json={"full_name": "acme/p16-repo"}).json()["data"]
        reg = client.post(
            f"/api/v1/workspaces/{ws}/agents/register",
            headers=ho,
            json={"name": "P16 Agent", "slug": "p16-agent", "capabilities": ["read_issue", "add_label"]},
        ).json()["data"]
        api_key = reg["api_key"]
        exp = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        contract = client.post(
            f"/api/v1/workspaces/{ws}/contracts",
            headers=ho,
            json={
                "code": "CTR-P16",
                "title": "P16 Contract",
                "task_statement": "Analyze issues and add labels.",
                "repository_id": repo["id"],
                "expires_at": exp,
                "spec": {
                    "allowed_actions": ["read_issue", "add_label"],
                    "allowed_resources": ["issues/**"],
                    "approval_requirements": {"actions": ["add_label"], "min_approvers": 1, "required_roles": ["owner", "admin"]},
                },
            },
        ).json()["data"]
        client.post(f"/api/v1/workspaces/{ws}/contracts/{contract['id']}/activate", headers=ho)

        p1 = client.post(
            "/api/v1/adapter/proposals",
            headers={"X-Agent-Key": api_key},
            json={
                "repository_id": repo["id"],
                "task_ref": "t-16",
                "action_type": "add_label",
                "target_resource": "issues/16",
                "parameters": {"label": "needs-review"},
                "explanation": "Add label",
                "request_correlation_id": f"p16-1-{uuid.uuid4().hex[:8]}",
            },
        ).json()["data"]["proposal_id"]
        client.post(f"/api/v1/workspaces/{ws}/verifications/proposals/{p1}", headers=ho)
        d1 = client.post(f"/api/v1/workspaces/{ws}/policy-engine/evaluate/proposals/{p1}", headers=ho).json()["data"]["id"]

        # 1. Viewer cannot create approval request (403)
        assert client.post(ap, headers=hv, json={"decision_id": d1}).status_code == 403

        # 2. Create approval request (owner is requester, SoD enabled) + idempotent replay
        r_create = client.post(
            ap,
            headers=ho,
            json={"decision_id": d1, "expires_in_minutes": 60, "idempotency_key": "p16-idem-1", "require_separation_of_duties": True},
        )
        assert r_create.status_code == 201
        appr = r_create.json()["data"]
        assert appr["status"] == "pending"
        assert appr["binding_verified"] is True
        assert appr["executed"] is False
        assert appr["notification_delivery"] == "in_app_only"

        r_replay = client.post(
            ap,
            headers=ho,
            json={"decision_id": d1, "expires_in_minutes": 60, "idempotency_key": "p16-idem-1"},
        )
        assert r_replay.json()["data"]["id"] == appr["id"]
        assert r_replay.json()["data"]["replayed"] is True

        # 3. Duplicate active pending request blocked (409)
        assert client.post(ap, headers=ho, json={"decision_id": d1}).status_code == 409

        # 4. Legacy raw PATCH bypass blocked (409)
        assert (
            client.patch(
                f"/api/v1/workspaces/{ws}/approval-requests/{appr['id']}",
                headers=ho,
                json={"status": "approved"},
            ).status_code
            == 409
        )

        # 5. Viewer cannot approve (403), Owner cannot self-approve (SoD 403)
        assert client.post(f"{ap}/{appr['id']}/approve", headers=hv, json={}).status_code == 403
        assert client.post(f"{ap}/{appr['id']}/approve", headers=ho, json={}).status_code == 403

        # 6. Comment & history
        c = client.post(f"{ap}/{appr['id']}/comments", headers=ha, json={"comment": "Checked issue #16 label."})
        assert c.status_code == 200

        # 7. Admin approves -> APPROVED; duplicate approve replay -> 409
        ok_appr = client.post(f"{ap}/{appr['id']}/approve", headers=ha, json={"note": "LGTM"}).json()["data"]
        assert ok_appr["status"] == "approved"
        assert ok_appr["executed"] is False
        assert ok_appr["resolved_by_user_id"] == a["user"]["id"]
        assert client.post(f"{ap}/{appr['id']}/approve", headers=ha, json={}).status_code == 409

        hist = client.get(f"{ap}/{appr['id']}/history", headers=ho).json()["data"]
        assert [e["event_type"] for e in hist] == ["created", "commented", "approved"]

        # 8. Reject requires non-empty reason; reject transitions PENDING -> REJECTED
        p2 = client.post(
            "/api/v1/adapter/proposals",
            headers={"X-Agent-Key": api_key},
            json={
                "repository_id": repo["id"],
                "task_ref": "t-16",
                "action_type": "read_issue",
                "target_resource": "issues/17",
                "explanation": "Read issue",
                "request_correlation_id": f"p16-2-{uuid.uuid4().hex[:8]}",
            },
        ).json()["data"]["proposal_id"]
        d2 = client.post(f"/api/v1/workspaces/{ws}/policy-engine/evaluate/proposals/{p2}", headers=ho).json()["data"]["id"]
        a2 = client.post(ap, headers=ho, json={"decision_id": d2}).json()["data"]
        assert client.post(f"{ap}/{a2['id']}/reject", headers=ha, json={"reason": ""}).status_code == 422
        rej = client.post(f"{ap}/{a2['id']}/reject", headers=ha, json={"reason": "Not justified yet"}).json()["data"]
        assert rej["status"] == "rejected"
        assert rej["resolution_note"] == "Not justified yet"

        # 9. Cancel PENDING request (requester allowed)
        a3 = client.post(ap, headers=ho, json={"decision_id": d2}).json()["data"]
        canc = client.post(f"{ap}/{a3['id']}/cancel", headers=ho, json={"reason": "Withdrawn"}).json()["data"]
        assert canc["status"] == "cancelled"
        assert client.post(f"{ap}/{a3['id']}/approve", headers=ha, json={}).status_code == 409

        # 10. Expired request cannot be approved (auto-transitions to expired)
        a4 = client.post(ap, headers=ho, json={"decision_id": d2}).json()["data"]
        with get_engine().begin() as conn:
            conn.execute(text("SELECT set_config('app.current_workspace_id', :w, true)"), {"w": ws})
            conn.execute(
                text("UPDATE approval_requests SET expires_at = now() - interval '5 minutes' WHERE id = :id"),
                {"id": a4["id"]},
            )
        assert client.post(f"{ap}/{a4['id']}/approve", headers=ha, json={}).status_code == 409
        a4_after = client.get(f"{ap}/{a4['id']}", headers=ho).json()["data"]
        assert a4_after["status"] == "expired"

        # 11. Changed-payload / stale binding rejected on approve (409)
        a5 = client.post(ap, headers=ho, json={"decision_id": d2}).json()["data"]
        with get_engine().begin() as conn:
            conn.execute(text("SELECT set_config('app.current_workspace_id', :w, true)"), {"w": ws})
            conn.execute(
                text("UPDATE action_proposals SET target_path = 'issues/999-tampered' WHERE id = :pid"),
                {"pid": p2},
            )
        assert client.post(f"{ap}/{a5['id']}/approve", headers=ha, json={}).status_code == 409
        a5_check = client.get(f"{ap}/{a5['id']}", headers=ho).json()["data"]
        assert a5_check["binding_verified"] is False

        # 12. Cross-workspace isolation -> 403
        assert client.get(ap, headers=hx).status_code == 403
        assert client.get(f"{ap}/{appr['id']}", headers=hx).status_code == 403
        assert client.get(f"{ap}/{appr['id']}/history", headers=hx).status_code == 403
        assert client.post(f"{ap}/{a5['id']}/approve", headers=hx, json={}).status_code == 403
    finally:
        _cleanup([owner_email, admin_email, viewer_email, other_email])
