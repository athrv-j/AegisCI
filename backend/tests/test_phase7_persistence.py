"""Phase 7 live Neon PostgreSQL persistence, isolation, pagination, and integrity tests."""

from __future__ import annotations

import uuid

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


def test_phase7_crud_empty_workspace_isolation_and_immutability(client: TestClient) -> None:
    e1 = f"p7-a-{uuid.uuid4().hex[:8]}@phase7.test"
    e2 = f"p7-b-{uuid.uuid4().hex[:8]}@phase7.test"
    pw = "StrongTestPassword!123"
    try:
        a = client.post("/api/v1/auth/register", json={"email": e1, "password": pw, "full_name": "P7 Owner A", "workspace_name": "P7 WS A"}).json()["data"]
        b = client.post("/api/v1/auth/register", json={"email": e2, "password": pw, "full_name": "P7 Owner B", "workspace_name": "P7 WS B"}).json()["data"]

        ha = {"Authorization": f"Bearer {a['access_token']}"}
        hb = {"Authorization": f"Bearer {b['access_token']}"}
        wa = a["workspaces"][0]["id"]
        wb = b["workspaces"][0]["id"]

        # New workspaces start completely empty
        assert client.get(f"/api/v1/workspaces/{wa}/agents", headers=ha).json()["data"]["total"] == 0
        assert client.get(f"/api/v1/workspaces/{wa}/repositories", headers=ha).json()["data"]["total"] == 0
        assert client.get(f"/api/v1/workspaces/{wa}/policy-rules", headers=ha).json()["data"]["total"] == 0
        assert client.get(f"/api/v1/workspaces/{wa}/action-proposals", headers=ha).json()["data"]["total"] == 0
        assert client.get(f"/api/v1/workspaces/{wa}/security-decisions", headers=ha).json()["data"]["total"] == 0
        assert client.get(f"/api/v1/workspaces/{wa}/audit-receipts", headers=ha).json()["data"]["total"] == 0

        # Create agent + repository + policy rule in WS A
        ag = client.post(
            f"/api/v1/workspaces/{wa}/agents",
            headers=ha,
            json={"name": "Triage Bot", "slug": "triage-bot", "provider": "custom"},
        )
        assert ag.status_code == 201
        ag_id = ag.json()["data"]["id"]

        # Duplicate slug rejected (409)
        assert client.post(
            f"/api/v1/workspaces/{wa}/agents",
            headers=ha,
            json={"name": "Triage Dup", "slug": "triage-bot"},
        ).status_code == 409

        repo = client.post(
            f"/api/v1/workspaces/{wa}/repositories",
            headers=ha,
            json={"full_name": "acme/triage-demo", "default_branch": "main"},
        )
        assert repo.status_code == 201
        repo_id = repo.json()["data"]["id"]

        # Legacy direct mutation bypass endpoints must fail closed (409)
        cross_prop = client.post(
            f"/api/v1/workspaces/{wb}/action-proposals",
            headers=hb,
            json={"agent_id": ag_id, "repository_id": repo_id, "tool_name": "read_issue", "summary": "Cross-tenant attempt"},
        )
        assert cross_prop.status_code == 409

        prop = client.post(
            f"/api/v1/workspaces/{wa}/action-proposals",
            headers=ha,
            json={"agent_id": ag_id, "repository_id": repo_id, "tool_name": "read_issue", "summary": "Read issue #1"},
        )
        assert prop.status_code == 409

        prov = client.post(
            f"/api/v1/workspaces/{wa}/provenance-records",
            headers=ha,
            json={"proposal_id": str(uuid.uuid4()), "source_type": "github_issue", "source_ref": "issue#1", "is_trusted": True},
        )
        assert prov.status_code == 409

        legacy_appr = client.post(
            f"/api/v1/workspaces/{wa}/approval-requests",
            headers=ha,
            json={"decision_id": str(uuid.uuid4())},
        )
        assert legacy_appr.status_code == 409

        legacy_pol = client.post(
            f"/api/v1/workspaces/{wa}/policy-rules",
            headers=ha,
            json={"code": "LEG-1", "name": "Legacy", "action": "deny", "expression": "true"},
        )
        assert legacy_pol.status_code == 409

        # Cross-workspace read denied (403)
        assert client.get(f"/api/v1/workspaces/{wa}/agents", headers=hb).status_code == 403
        assert client.get(f"/api/v1/workspaces/{wa}/repositories", headers=hb).status_code == 403

        # Audit receipts & security decisions have NO unrestricted write endpoints
        fake_id = str(uuid.uuid4())
        assert client.patch(f"/api/v1/workspaces/{wa}/audit-receipts/{fake_id}", headers=ha, json={}).status_code == 405
        assert client.delete(f"/api/v1/workspaces/{wa}/audit-receipts/{fake_id}", headers=ha).status_code == 405
        assert client.patch(f"/api/v1/workspaces/{wa}/security-decisions/{fake_id}", headers=ha, json={}).status_code == 405
        assert client.delete(f"/api/v1/workspaces/{wa}/security-decisions/{fake_id}", headers=ha).status_code == 405

        # Soft delete agent hides it from list queries
        assert client.delete(f"/api/v1/workspaces/{wa}/agents/{ag_id}", headers=ha).status_code == 200
        assert client.get(f"/api/v1/workspaces/{wa}/agents", headers=ha).json()["data"]["total"] == 0
    finally:
        _cleanup([e1, e2])
