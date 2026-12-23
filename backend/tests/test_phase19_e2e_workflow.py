"""Phase 19 full-stack end-to-end integration test against real FastAPI APIs & live Neon PostgreSQL.

Exercises the complete security pipeline across Phases 6–18 in a controlled test workspace:
  register/auth/refresh/logout -> workspace/member RBAC -> repo/agent/contract ->
  proposal -> provenance -> intent verification -> policy engine ->
  digital twin -> intent drift -> human approval (SoD enforced) ->
  controlled execution dry-run -> audit receipt hash chain -> signed GitHub webhook
  (always untrusted, never executed) -> cross-workspace isolation.
"""

from __future__ import annotations

import hashlib
import hmac
import json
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
    monkeypatch.setenv("EXECUTION_ENABLED", "false")
    monkeypatch.setenv("GITHUB_WEBHOOK_SECRET", "phase19-e2e-webhook-secret")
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


def test_phase19_end_to_end_pipeline_and_workspace_isolation(client: TestClient) -> None:
    owner_email = f"p19-o-{uuid.uuid4().hex[:8]}@phase19.test"
    admin_email = f"p19-a-{uuid.uuid4().hex[:8]}@phase19.test"
    other_email = f"p19-x-{uuid.uuid4().hex[:8]}@phase19.test"
    pw = "StrongTestPassword!123"
    inst_id = f"p19-inst-{uuid.uuid4().hex[:8]}"
    try:
        # 1. Auth, workspace creation, member RBAC, session refresh
        o = client.post("/api/v1/auth/register", json={"email": owner_email, "password": pw, "full_name": "P19 Owner", "workspace_name": "P19 WS"}).json()["data"]
        a = client.post("/api/v1/auth/register", json={"email": admin_email, "password": pw, "full_name": "P19 Admin", "workspace_name": "P19 A WS"}).json()["data"]
        x = client.post("/api/v1/auth/register", json={"email": other_email, "password": pw, "full_name": "P19 Other", "workspace_name": "P19 X WS"}).json()["data"]

        # Refresh token rotation check
        ref = client.post("/api/v1/auth/refresh", json={"refresh_token": o["refresh_token"]})
        assert ref.status_code == 200
        ho = {"Authorization": f"Bearer {ref.json()['data']['access_token']}"}
        ha = {"Authorization": f"Bearer {a['access_token']}"}
        hx = {"Authorization": f"Bearer {x['access_token']}"}
        ws = o["workspaces"][0]["id"]
        base = f"/api/v1/workspaces/{ws}"

        # Add admin member (matches SettingsPage flow)
        mem = client.post(f"{base}/members", headers=ho, json={"email": admin_email, "role": "admin"})
        assert mem.status_code == 201
        assert len(client.get(f"{base}/members", headers=ho).json()["data"]) == 2

        # 2. Health checks
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/health/database").status_code == 200

        # 3. Repository, Agent, Active Immutable Intent Contract
        repo = client.post(f"{base}/repositories", headers=ho, json={"full_name": "acme/p19-app"}).json()["data"]
        reg = client.post(
            f"{base}/agents/register",
            headers=ho,
            json={"name": "P19 Agent", "slug": "p19-agent", "capabilities": ["read_issue", "add_label"]},
        ).json()["data"]
        exp = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        contract = client.post(
            f"{base}/contracts",
            headers=ho,
            json={
                "code": "CTR-P19",
                "title": "P19 Triage Contract",
                "task_statement": "Analyze issue reports and add appropriate labels.",
                "repository_id": repo["id"],
                "expires_at": exp,
                "spec": {
                    "allowed_actions": ["read_issue", "add_label"],
                    "allowed_resources": ["issues/**"],
                    "approval_requirements": {"actions": ["add_label"], "min_approvers": 1, "required_roles": ["owner", "admin"]},
                },
            },
        ).json()["data"]
        assert client.post(f"{base}/contracts/{contract['id']}/activate", headers=ho).status_code == 200

        # Policy ALLOW rule for read_issue
        client.post(
            f"{base}/policy-engine/rules",
            headers=ho,
            json={
                "code": "POL-P19-ALLOW",
                "name": "Allow read_issue",
                "action": "allow",
                "severity": "low",
                "priority": 10,
                "conditions": {"actions": ["read_issue"], "resources": ["issues/**"]},
            },
        )

        # Digital Twin snapshot
        snap = client.post(
            f"{base}/digital-twin/snapshots",
            headers=ho,
            json={"name": "p19-snap", "repository_id": repo["id"], "completeness": "complete", "state_json": {"issues": {"issues/19": {"labels": []}}}},
        ).json()["data"]

        # 4. Proposal -> Provenance -> Intent Verification -> Policy -> Simulation -> Drift
        prop_res = client.post(
            "/api/v1/adapter/proposals",
            headers={"X-Agent-Key": reg["api_key"]},
            json={
                "repository_id": repo["id"],
                "task_ref": "task-19",
                "action_type": "read_issue",
                "target_resource": "issues/19",
                "parameters": {},
                "explanation": "Read issue 19 for triage",
                "request_correlation_id": f"p19-{uuid.uuid4().hex[:8]}",
            },
        ).json()["data"]
        pid = prop_res["proposal_id"]
        assert prop_res["outcome"] == "PERMITTED"

        prov = client.get(f"{base}/provenance/proposals/{pid}", headers=ho).json()["data"]
        assert len(prov) == 3

        ver = client.post(f"{base}/verifications/proposals/{pid}", headers=ho).json()["data"]
        assert ver["outcome"] == "VERIFIED"

        dec = client.post(f"{base}/policy-engine/evaluate/proposals/{pid}", headers=ho).json()["data"]
        assert dec["verdict"] == "allow"

        sim = client.post(f"{base}/digital-twin/simulations/proposals/{pid}", headers=ho, json={"snapshot_id": snap["id"]}).json()["data"]
        assert sim["status"] == "SIMULATED"
        assert sim["is_simulation"] is True
        assert sim["real_systems_modified"] is False

        drift = client.post(f"{base}/intent-drift/assess/proposals/{pid}", headers=ho).json()["data"]
        assert drift["drift_detected"] is False
        assert drift["severity"] == "none"

        # 5. Human Approval (SoD blocks owner self-approval; admin approves)
        appr = client.post(f"{base}/approvals", headers=ho, json={"decision_id": dec["id"]}).json()["data"]
        assert client.post(f"{base}/approvals/{appr['id']}/approve", headers=ho, json={}).status_code == 403
        appr_ok = client.post(f"{base}/approvals/{appr['id']}/approve", headers=ha, json={"note": "Verified"}).json()["data"]
        assert appr_ok["status"] == "approved"
        assert appr_ok["executed"] is False

        # 6. Controlled Execution Gateway (dry-run SUCCEEDED; live disabled 403)
        assert client.post(f"{base}/executions/execute/proposals/{pid}", headers=ho, json={"idempotency_key": "p19-live-block"}).status_code == 403
        dr = client.post(f"{base}/executions/dry-run/proposals/{pid}", headers=ho, json={"idempotency_key": "p19-dr-ok"}).json()["data"]
        assert dr["state"] == "SUCCEEDED"
        assert dr["executor_confirmed"] is True

        # 7. Audit Chain verification intact across entire pipeline
        chain = client.get(f"{base}/audit/verify-chain", headers=ho).json()["data"]
        assert chain["intact"] is True
        assert chain["checked_count"] == 4

        # 8. GitHub Integration status & signed webhook (always untrusted, never executed)
        gh_status = client.get(f"{base}/github/status", headers=ho).json()["data"]
        assert gh_status["direct_execution_enabled"] is False
        client.post(f"{base}/github/installations/connect", headers=ho, json={"installation_id": inst_id, "account_id": "999", "account_login": "acme"})
        body = json.dumps({"action": "created", "installation": {"id": inst_id}}).encode("utf-8")
        sig = "sha256=" + hmac.new(b"phase19-e2e-webhook-secret", body, hashlib.sha256).hexdigest()
        wh = client.post("/api/v1/github/webhooks", content=body, headers={"X-GitHub-Event": "installation", "X-GitHub-Delivery": f"p19-del-{uuid.uuid4().hex[:6]}", "X-Hub-Signature-256": sig}).json()["data"]
        assert wh["is_untrusted_input"] is True
        assert wh["executed"] is False

        # 9. Cross-workspace isolation across ALL core modules
        for path in (
            "/agents",
            "/repositories",
            "/contracts",
            "/policy-engine/rules",
            "/verifications",
            "/digital-twin/simulations",
            "/intent-drift/timeline",
            "/approvals",
            "/executions/attempts",
            "/audit/verify-chain",
            "/github/installations",
            "/members",
        ):
            assert client.get(f"{base}{path}", headers=hx).status_code == 403, f"Expected 403 for {path}"
    finally:
        _cleanup([owner_email, admin_email, other_email])
