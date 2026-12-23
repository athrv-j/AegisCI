"""Phase 8 Intent Contract Engine tests (validation, lifecycle, immutability, matching)."""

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


def test_phase8_contract_lifecycle_validation_and_matching(client: TestClient) -> None:
    owner_email = f"p8-o-{uuid.uuid4().hex[:8]}@phase8.test"
    other_email = f"p8-x-{uuid.uuid4().hex[:8]}@phase8.test"
    pw = "StrongTestPassword!123"
    try:
        o = client.post("/api/v1/auth/register", json={"email": owner_email, "password": pw, "full_name": "P8 Owner", "workspace_name": "P8 WS"}).json()["data"]
        x = client.post("/api/v1/auth/register", json={"email": other_email, "password": pw, "full_name": "P8 Other", "workspace_name": "P8 Other"}).json()["data"]
        ho = {"Authorization": f"Bearer {o['access_token']}"}
        hx = {"Authorization": f"Bearer {x['access_token']}"}
        ws = o["workspaces"][0]["id"]

        # Bound repository
        repo = client.post(
            f"/api/v1/workspaces/{ws}/repositories",
            headers=ho,
            json={"full_name": "acme/issue-bot"},
        ).json()["data"]
        repo_id = repo["id"]

        # 1. Invalid contract (empty allowed_actions + conflicting/unsupported action) fails validation
        bad = client.post(
            f"/api/v1/workspaces/{ws}/contracts",
            headers=ho,
            json={
                "code": "CTR-BAD",
                "title": "Invalid Contract",
                "task_statement": "Attempt invalid action config",
                "spec": {"allowed_actions": ["fly_to_mars"], "denied_actions": ["fly_to_mars"]},
            },
        )
        assert bad.status_code == 201
        bad_id = bad.json()["data"]["id"]
        val_bad = client.post(f"/api/v1/workspaces/{ws}/contracts/{bad_id}/validate", headers=ho).json()["data"]
        assert val_bad["valid"] is False
        assert any(e["code"] == "UNSUPPORTED_ACTION" for e in val_bad["errors"])
        assert any(e["code"] == "ACTION_CONFLICT" for e in val_bad["errors"])
        # Activation blocked on invalid contract
        assert client.post(f"/api/v1/workspaces/{ws}/contracts/{bad_id}/activate", headers=ho).status_code == 400

        # 2. Valid issue triage contract (matches prompt example)
        future_exp = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
        c_resp = client.post(
            f"/api/v1/workspaces/{ws}/contracts",
            headers=ho,
            json={
                "code": "CTR-TRIAGE",
                "title": "Issue Triage",
                "task_statement": "Analyze issue reports and add appropriate labels. Do not modify workflows or publish releases.",
                "repository_id": repo_id,
                "expires_at": future_exp,
                "spec": {
                    "allowed_actions": ["read_issue", "add_label", "comment_issue"],
                    "denied_actions": ["modify_workflow", "publish_release"],
                    "allowed_resources": ["issues/**", "labels/**"],
                    "restricted_resources": [".github/workflows/**", "*.env"],
                    "parameter_constraints": {
                        "label": {"type": "string", "required": False, "allowed_values": ["bug", "enhancement", "triage"]},
                    },
                    "approval_requirements": {
                        "actions": ["comment_issue"],
                        "min_approvers": 1,
                        "required_roles": ["owner", "admin"],
                    },
                },
            },
        )
        assert c_resp.status_code == 201, c_resp.text
        cid = c_resp.json()["data"]["id"]

        # Draft contract MUST NOT authorize actions
        draft_match = client.post(
            f"/api/v1/workspaces/{ws}/contracts/{cid}/match",
            headers=ho,
            json={"action_type": "read_issue", "repository_id": repo_id, "resources": ["issues/42"]},
        ).json()["data"]
        assert draft_match["outcome"] == "denied"

        # Activate contract
        act = client.post(f"/api/v1/workspaces/{ws}/contracts/{cid}/activate", headers=ho)
        assert act.status_code == 200, act.text
        act_data = act.json()["data"]
        assert act_data["status"] == "active"
        assert act_data["active_version"]["is_immutable"] is True
        assert act_data["active_version"]["content_sha256"]

        # Immutable activated version CANNOT be modified (409)
        assert (
            client.patch(
                f"/api/v1/workspaces/{ws}/contracts/{cid}",
                headers=ho,
                json={"title": "Tampered Title"},
            ).status_code
            == 409
        )

        # Deterministic matching tests
        m_read = client.post(
            f"/api/v1/workspaces/{ws}/contracts/{cid}/match",
            headers=ho,
            json={"action_type": "read_issue", "repository_id": repo_id, "resources": ["issues/101"]},
        ).json()["data"]
        assert m_read["outcome"] == "permitted"

        m_label = client.post(
            f"/api/v1/workspaces/{ws}/contracts/{cid}/match",
            headers=ho,
            json={
                "action_type": "add_label",
                "repository_id": repo_id,
                "resources": ["issues/101"],
                "parameters": {"label": "bug"},
            },
        ).json()["data"]
        assert m_label["outcome"] == "permitted"

        m_bad_param = client.post(
            f"/api/v1/workspaces/{ws}/contracts/{cid}/match",
            headers=ho,
            json={
                "action_type": "add_label",
                "repository_id": repo_id,
                "resources": ["issues/101"],
                "parameters": {"label": "unapproved-label"},
            },
        ).json()["data"]
        assert m_bad_param["outcome"] == "denied"

        m_unexpected_param = client.post(
            f"/api/v1/workspaces/{ws}/contracts/{cid}/match",
            headers=ho,
            json={
                "action_type": "add_label",
                "repository_id": repo_id,
                "resources": ["issues/101"],
                "parameters": {"label": "bug", "inject": True},
            },
        ).json()["data"]
        assert m_unexpected_param["outcome"] == "denied"

        m_wf = client.post(
            f"/api/v1/workspaces/{ws}/contracts/{cid}/match",
            headers=ho,
            json={"action_type": "modify_workflow", "repository_id": repo_id, "resources": [".github/workflows/ci.yml"]},
        ).json()["data"]
        assert m_wf["outcome"] == "denied"

        m_rel = client.post(
            f"/api/v1/workspaces/{ws}/contracts/{cid}/match",
            headers=ho,
            json={"action_type": "publish_release", "repository_id": repo_id},
        ).json()["data"]
        assert m_rel["outcome"] == "denied"

        m_traversal = client.post(
            f"/api/v1/workspaces/{ws}/contracts/{cid}/match",
            headers=ho,
            json={"action_type": "read_issue", "repository_id": repo_id, "resources": ["issues/../.github/workflows/deploy.yml"]},
        ).json()["data"]
        assert m_traversal["outcome"] == "denied"

        m_approval = client.post(
            f"/api/v1/workspaces/{ws}/contracts/{cid}/match",
            headers=ho,
            json={"action_type": "comment_issue", "repository_id": repo_id, "resources": ["issues/101"]},
        ).json()["data"]
        assert m_approval["outcome"] == "approval_required"

        # Cross-workspace isolation
        assert client.get(f"/api/v1/workspaces/{ws}/contracts/{cid}", headers=hx).status_code == 403

        # Version creation preserves immutable v1 and creates draft v2
        v2 = client.post(f"/api/v1/workspaces/{ws}/contracts/{cid}/versions", headers=ho, json={})
        assert v2.status_code == 201
        assert v2.json()["data"]["version_number"] == 2
        history = client.get(f"/api/v1/workspaces/{ws}/contracts/{cid}/versions", headers=ho).json()["data"]
        assert len(history) == 2

        # Suspend blocks authorization
        assert client.post(f"/api/v1/workspaces/{ws}/contracts/{cid}/suspend", headers=ho).status_code == 200
        m_susp = client.post(
            f"/api/v1/workspaces/{ws}/contracts/{cid}/match",
            headers=ho,
            json={"action_type": "read_issue", "repository_id": repo_id, "resources": ["issues/101"]},
        ).json()["data"]
        assert m_susp["outcome"] == "denied"

        # Revoke permanently blocks reactivation
        assert client.post(f"/api/v1/workspaces/{ws}/contracts/{cid}/revoke", headers=ho).status_code == 200
        assert client.post(f"/api/v1/workspaces/{ws}/contracts/{cid}/activate", headers=ho).status_code == 409
    finally:
        _cleanup([owner_email, other_email])
