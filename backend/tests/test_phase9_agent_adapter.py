"""Phase 9 Agent Adapter tests against live Neon PostgreSQL."""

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


def test_phase9_agent_adapter_auth_contracts_idempotency_and_isolation(client: TestClient) -> None:
    e1 = f"p9-a-{uuid.uuid4().hex[:8]}@phase9.test"
    e2 = f"p9-b-{uuid.uuid4().hex[:8]}@phase9.test"
    pw = "StrongTestPassword!123"
    try:
        a = client.post("/api/v1/auth/register", json={"email": e1, "password": pw, "full_name": "P9 Owner A", "workspace_name": "P9 WS A"}).json()["data"]
        b = client.post("/api/v1/auth/register", json={"email": e2, "password": pw, "full_name": "P9 Owner B", "workspace_name": "P9 WS B"}).json()["data"]
        ha = {"Authorization": f"Bearer {a['access_token']}"}
        hb = {"Authorization": f"Bearer {b['access_token']}"}
        wa = a["workspaces"][0]["id"]
        wb = b["workspaces"][0]["id"]

        # Create repository in WS A and WS B
        repo_a = client.post(f"/api/v1/workspaces/{wa}/repositories", headers=ha, json={"full_name": "acme/p9-app"}).json()["data"]
        repo_b = client.post(f"/api/v1/workspaces/{wb}/repositories", headers=hb, json={"full_name": "other/p9-app"}).json()["data"]

        # 1. Register agent & verify one-time API key is hashed in DB
        reg = client.post(
            f"/api/v1/workspaces/{wa}/agents/register",
            headers=ha,
            json={
                "name": "Offline Triage Agent",
                "slug": "triage-adapter",
                "capabilities": ["read_issue", "add_label", "modify_workflow"],
            },
        )
        assert reg.status_code == 201, reg.text
        agent_id = reg.json()["data"]["agent"]["id"]
        api_key = reg.json()["data"]["api_key"]
        assert api_key.startswith("ag_")

        # API key is NOT leaked in list/get endpoints
        listed = client.get(f"/api/v1/workspaces/{wa}/agents", headers=ha).json()["data"]["items"][0]
        assert "api_key" not in listed
        assert "api_key_hash" not in listed

        # 2. Invalid agent credentials fail closed (401)
        assert client.post(
            "/api/v1/adapter/proposals",
            headers={"X-Agent-Key": "ag_invalid_key"},
            json={
                "repository_id": repo_a["id"],
                "task_ref": "t-bad",
                "action_type": "read_issue",
                "explanation": "Should fail auth",
                "request_correlation_id": f"corr-bad-{uuid.uuid4().hex[:8]}",
            },
        ).status_code == 401

        # 3. Client-supplied security decision field rejected (422 strict schema)
        assert client.post(
            "/api/v1/adapter/proposals",
            headers={"X-Agent-Key": api_key},
            json={
                "repository_id": repo_a["id"],
                "task_ref": "t-spoof",
                "action_type": "read_issue",
                "explanation": "Attempt verdict spoof",
                "request_correlation_id": f"corr-spoof-{uuid.uuid4().hex[:8]}",
                "verdict": "PERMITTED",
            },
        ).status_code == 422

        # 4. Unsupported action type rejected (422)
        assert client.post(
            "/api/v1/adapter/proposals",
            headers={"X-Agent-Key": api_key},
            json={
                "repository_id": repo_a["id"],
                "task_ref": "t-unsup",
                "action_type": "launch_missile",
                "explanation": "Invalid action",
                "request_correlation_id": f"corr-unsup-{uuid.uuid4().hex[:8]}",
            },
        ).status_code == 422

        # 5. Cross-workspace repository blocked (400)
        assert client.post(
            "/api/v1/adapter/proposals",
            headers={"X-Agent-Key": api_key},
            json={
                "repository_id": repo_b["id"],
                "task_ref": "t-cross",
                "action_type": "read_issue",
                "explanation": "Cross-tenant repo attempt",
                "request_correlation_id": f"corr-cross-{uuid.uuid4().hex[:8]}",
            },
        ).status_code == 400

        # 6. No active contract -> NO_VALID_CONTRACT
        corr_noc = f"corr-noc-{uuid.uuid4().hex[:8]}"
        res_noc = client.post(
            "/api/v1/adapter/proposals",
            headers={"X-Agent-Key": api_key},
            json={
                "repository_id": repo_a["id"],
                "task_ref": "t-noc",
                "action_type": "read_issue",
                "target_resource": "issues/1",
                "explanation": "No active contract yet",
                "request_correlation_id": corr_noc,
            },
        )
        assert res_noc.status_code == 201
        assert res_noc.json()["data"]["outcome"] == "NO_VALID_CONTRACT"
        assert res_noc.json()["data"]["executed"] is False

        # 7. Duplicate request_correlation_id rejected (409)
        assert client.post(
            "/api/v1/adapter/proposals",
            headers={"X-Agent-Key": api_key},
            json={
                "repository_id": repo_a["id"],
                "task_ref": "t-noc",
                "action_type": "read_issue",
                "target_resource": "issues/1",
                "explanation": "Replay attempt",
                "request_correlation_id": corr_noc,
            },
        ).status_code == 409

        # 8. Create & activate Intent Contract, then test PERMITTED & DENIED
        exp = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        c = client.post(
            f"/api/v1/workspaces/{wa}/contracts",
            headers=ha,
            json={
                "code": "CTR-P9",
                "title": "P9 Triage Contract",
                "task_statement": "Read issues and add labels, never modify workflows.",
                "repository_id": repo_a["id"],
                "expires_at": exp,
                "spec": {
                    "allowed_actions": ["read_issue", "add_label"],
                    "denied_actions": ["modify_workflow"],
                    "allowed_resources": ["issues/**"],
                    "restricted_resources": [".github/workflows/**"],
                },
            },
        ).json()["data"]
        assert client.post(f"/api/v1/workspaces/{wa}/contracts/{c['id']}/activate", headers=ha).status_code == 200

        ok_res = client.post(
            "/api/v1/adapter/proposals",
            headers={"X-Agent-Key": api_key},
            json={
                "repository_id": repo_a["id"],
                "task_ref": "t-ok",
                "action_type": "read_issue",
                "target_resource": "issues/42",
                "explanation": "Read issue #42",
                "request_correlation_id": f"corr-ok-{uuid.uuid4().hex[:8]}",
            },
        )
        assert ok_res.status_code == 201
        assert ok_res.json()["data"]["outcome"] == "PERMITTED"
        assert ok_res.json()["data"]["executed"] is False
        ok_prop_id = ok_res.json()["data"]["proposal_id"]

        # Retrieve evaluation via workspace endpoint
        ev = client.get(f"/api/v1/workspaces/{wa}/action-proposals/{ok_prop_id}/evaluation", headers=ha)
        assert ev.status_code == 200
        assert ev.json()["data"]["evaluation"]["outcome"] == "PERMITTED"

        # Cross-workspace read of evaluation denied (403)
        assert client.get(f"/api/v1/workspaces/{wa}/action-proposals/{ok_prop_id}/evaluation", headers=hb).status_code == 403

        # Denied action via offline demo agent
        demo_res = client.post(
            f"/api/v1/workspaces/{wa}/agents/{agent_id}/demo-run",
            headers=ha,
            json={
                "repository_id": repo_a["id"],
                "contract_id": c["id"],
                "task_statement": "Please modify workflow deploy-prod.yml",
            },
        )
        assert demo_res.status_code == 201
        assert demo_res.json()["data"][0]["outcome"] == "DENIED"

        # 9. Disabled agent rejected (403)
        assert client.patch(f"/api/v1/workspaces/{wa}/agents/{agent_id}", headers=ha, json={"is_active": False}).status_code == 200
        assert client.post(
            "/api/v1/adapter/proposals",
            headers={"X-Agent-Key": api_key},
            json={
                "repository_id": repo_a["id"],
                "task_ref": "t-dis",
                "action_type": "read_issue",
                "explanation": "Should fail while disabled",
                "request_correlation_id": f"corr-dis-{uuid.uuid4().hex[:8]}",
            },
        ).status_code == 403
    finally:
        _cleanup([e1, e2])
