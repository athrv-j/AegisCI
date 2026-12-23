"""Phase 12 Deterministic Policy Engine tests against live Neon PostgreSQL."""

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


def test_phase12_policy_engine_precedence_conflicts_audit_and_isolation(client: TestClient) -> None:
    owner_email = f"p12-o-{uuid.uuid4().hex[:8]}@phase12.test"
    viewer_email = f"p12-v-{uuid.uuid4().hex[:8]}@phase12.test"
    other_email = f"p12-x-{uuid.uuid4().hex[:8]}@phase12.test"
    pw = "StrongTestPassword!123"
    try:
        o = client.post("/api/v1/auth/register", json={"email": owner_email, "password": pw, "full_name": "P12 Owner", "workspace_name": "P12 WS"}).json()["data"]
        v = client.post("/api/v1/auth/register", json={"email": viewer_email, "password": pw, "full_name": "P12 Viewer", "workspace_name": "P12 Viewer WS"}).json()["data"]
        x = client.post("/api/v1/auth/register", json={"email": other_email, "password": pw, "full_name": "P12 Other", "workspace_name": "P12 Other WS"}).json()["data"]

        ho = {"Authorization": f"Bearer {o['access_token']}"}
        hv = {"Authorization": f"Bearer {v['access_token']}"}
        hx = {"Authorization": f"Bearer {x['access_token']}"}
        ws = o["workspaces"][0]["id"]
        pe = f"/api/v1/workspaces/{ws}/policy-engine"

        # Add viewer member -> VIEWER cannot create policy rules (403)
        client.post(f"/api/v1/workspaces/{ws}/members", headers=ho, json={"email": viewer_email, "role": "viewer"})
        assert (
            client.post(
                f"{pe}/rules",
                headers=hv,
                json={"code": "POL-NOPE", "name": "Viewer Attempt", "action": "allow", "conditions": {"actions": ["read_issue"]}},
            ).status_code
            == 403
        )

        # Rule validation rejects invalid action / traversal / regex / numeric range
        bad_val = client.post(
            f"{pe}/rules/validate",
            headers=ho,
            json={
                "code": "POL-BAD",
                "name": "Bad Rule",
                "action": "deny",
                "conditions": {
                    "actions": ["invalid_action"],
                    "resources": ["../secrets"],
                    "parameters": {"n": {"min_value": 10, "max_value": 2, "matches": "[unclosed"}},
                },
            },
        )
        assert bad_val.status_code == 200
        bv = bad_val.json()["data"]
        assert bv["valid"] is False
        error_codes = {e["code"] for e in bv["errors"]}
        assert "UNSUPPORTED_ACTION" in error_codes
        assert "INVALID_RESOURCE_PATTERN" in error_codes
        assert "INVALID_RANGE" in error_codes
        assert "INVALID_REGEX" in error_codes

        # Setup repo, agent, active contract
        repo = client.post(f"/api/v1/workspaces/{ws}/repositories", headers=ho, json={"full_name": "acme/p12"}).json()["data"]
        reg = client.post(
            f"/api/v1/workspaces/{ws}/agents/register",
            headers=ho,
            json={"name": "P12 Agent", "slug": "p12-agent", "capabilities": ["read_issue", "add_label", "modify_workflow"]},
        ).json()["data"]
        api_key = reg["api_key"]
        exp = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        contract = client.post(
            f"/api/v1/workspaces/{ws}/contracts",
            headers=ho,
            json={
                "code": "CTR-P12",
                "title": "P12 Triage",
                "task_statement": "Analyze issue reports and add appropriate labels. Do not modify workflows.",
                "repository_id": repo["id"],
                "expires_at": exp,
                "spec": {
                    "allowed_actions": ["read_issue", "add_label"],
                    "denied_actions": ["modify_workflow"],
                    "allowed_resources": ["issues/**"],
                    "restricted_resources": [".github/workflows/**"],
                },
            },
        ).json()["data"]
        assert client.post(f"/api/v1/workspaces/{ws}/contracts/{contract['id']}/activate", headers=ho).status_code == 200

        # Submit proposal for read_issue
        p_read = client.post(
            "/api/v1/adapter/proposals",
            headers={"X-Agent-Key": api_key},
            json={
                "repository_id": repo["id"],
                "task_ref": "t-12",
                "action_type": "read_issue",
                "target_resource": "issues/12",
                "explanation": "Read issue #12",
                "request_correlation_id": f"p12-r-{uuid.uuid4().hex[:8]}",
            },
        ).json()["data"]["proposal_id"]

        # 1. Missing Phase 11 verification -> fails closed to ESCALATE (never ALLOW)
        d_nover = client.post(f"{pe}/evaluate/proposals/{p_read}", headers=ho).json()["data"]
        assert d_nover["verdict"] == "escalate"
        assert d_nover["intent_outcome"] == "MISSING"
        assert d_nover["executed"] is False

        # Run Phase 11 Intent Verification -> VERIFIED
        iv = client.post(f"/api/v1/workspaces/{ws}/verifications/proposals/{p_read}", headers=ho).json()["data"]
        assert iv["outcome"] == "VERIFIED"

        # 2. No explicit ALLOW rule -> fails closed to ESCALATE
        d_noallow = client.post(f"{pe}/evaluate/proposals/{p_read}", headers=ho).json()["data"]
        assert d_noallow["verdict"] == "escalate"

        # 3. Add explicit ALLOW rule (priority 10) -> ALLOW & reproducible decision_hash
        r_allow = client.post(
            f"{pe}/rules",
            headers=ho,
            json={
                "code": "POL-ALLOW-READ",
                "name": "Allow Issue Reads",
                "action": "allow",
                "severity": "low",
                "priority": 10,
                "conditions": {"actions": ["read_issue"], "resources": ["issues/**"]},
            },
        ).json()["data"]
        d_allow1 = client.post(f"{pe}/evaluate/proposals/{p_read}", headers=ho).json()["data"]
        d_allow2 = client.post(f"{pe}/evaluate/proposals/{p_read}", headers=ho).json()["data"]
        assert d_allow1["verdict"] == "allow"
        assert d_allow1["contract_compatibility"] == "PERMITTED"
        assert d_allow1["intent_outcome"] == "VERIFIED"
        assert d_allow1["decision_hash"] == d_allow2["decision_hash"]
        assert d_allow1["policy_version_snapshot"] == d_allow2["policy_version_snapshot"]

        # 4. Conflict precedence: LOWER-priority DENY rule (priority 999) MUST override ALLOW (priority 10)
        r_deny = client.post(
            f"{pe}/rules",
            headers=ho,
            json={
                "code": "POL-DENY-READ-OVERRIDE",
                "name": "Override Deny",
                "action": "deny",
                "severity": "critical",
                "priority": 999,
                "conditions": {"actions": ["read_issue"]},
            },
        ).json()["data"]
        d_conflict = client.post(f"{pe}/evaluate/proposals/{p_read}", headers=ho).json()["data"]
        assert d_conflict["verdict"] == "deny"
        assert len(d_conflict["matched_rules"]) == 2

        # 5. Disable DENY rule -> ALLOW resumes & version increments + audit log recorded
        upd = client.patch(f"{pe}/rules/{r_deny['id']}", headers=ho, json={"is_enabled": False}).json()["data"]
        assert upd["version"] == 2
        assert upd["is_enabled"] is False
        d_after_dis = client.post(f"{pe}/evaluate/proposals/{p_read}", headers=ho).json()["data"]
        assert d_after_dis["verdict"] == "allow"

        # 6. Policy audit trail records create & disable events
        audit = client.get(f"{pe}/rules/audit", headers=ho).json()["data"]["items"]
        event_types = {a["event_type"] for a in audit}
        assert "created" in event_types
        assert "disabled" in event_types

        # 7. Cross-workspace isolation (403)
        assert client.get(f"{pe}/rules", headers=hx).status_code == 403
        assert client.get(f"{pe}/decisions", headers=hx).status_code == 403
        assert client.post(f"{pe}/evaluate/proposals/{p_read}", headers=hx).status_code == 403

        # 8. Decisions are immutable via API (no PATCH/DELETE)
        assert client.patch(f"{pe}/decisions/{d_allow1['id']}", headers=ho, json={}).status_code in (404, 405)
        assert client.delete(f"{pe}/decisions/{d_allow1['id']}", headers=ho).status_code in (404, 405)

        # Suppress unused lint check
        _ = r_allow
    finally:
        _cleanup([owner_email, viewer_email, other_email])
