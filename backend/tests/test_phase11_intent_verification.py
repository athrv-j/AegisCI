"""Phase 11 Intent Verification tests against live Neon PostgreSQL."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import get_settings
from app.core.security import auth_rate_limiter, set_workspace_rls_context
from app.database.connection import dispose_engine, get_engine, get_session_factory
from app.main import create_app
from app.models.runtime import ActionProposal
from app.services.intent_verification import SemanticAdvisoryResult, verify_proposal_intent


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


class _DisagreeingAnalyzer:
    def analyze(self, *, task_statement: str, action_type: str, summary: str) -> SemanticAdvisoryResult:
        return SemanticAdvisoryResult(
            status="available",
            advisory_label="looks_safe",
            note="Advisory says looks safe — must NOT override deterministic failures.",
        )


def _cleanup(emails: list[str]) -> None:
    with get_engine().begin() as conn:
        for email in emails:
            row = conn.execute(text("SELECT id FROM users WHERE email = :e"), {"e": email}).first()
            if row:
                uid = row[0]
                conn.execute(text("SELECT set_config('app.current_user_id', :u, true)"), {"u": str(uid)})
                conn.execute(text("DELETE FROM workspaces WHERE created_by_user_id = :u"), {"u": uid})
                conn.execute(text("DELETE FROM users WHERE id = :u"), {"u": uid})


def test_phase11_intent_verification_outcomes_and_isolation(client: TestClient) -> None:
    e1 = f"p11-a-{uuid.uuid4().hex[:8]}@phase11.test"
    e2 = f"p11-b-{uuid.uuid4().hex[:8]}@phase11.test"
    pw = "StrongTestPassword!123"
    try:
        a = client.post("/api/v1/auth/register", json={"email": e1, "password": pw, "full_name": "P11 A", "workspace_name": "P11 WS A"}).json()["data"]
        b = client.post("/api/v1/auth/register", json={"email": e2, "password": pw, "full_name": "P11 B", "workspace_name": "P11 WS B"}).json()["data"]
        ha = {"Authorization": f"Bearer {a['access_token']}"}
        hb = {"Authorization": f"Bearer {b['access_token']}"}
        wa = a["workspaces"][0]["id"]

        repo = client.post(f"/api/v1/workspaces/{wa}/repositories", headers=ha, json={"full_name": "acme/p11"}).json()["data"]
        reg = client.post(
            f"/api/v1/workspaces/{wa}/agents/register",
            headers=ha,
            json={
                "name": "P11 Agent",
                "slug": "p11-agent",
                "capabilities": ["read_issue", "add_label", "modify_workflow", "publish_release"],
            },
        ).json()["data"]
        api_key = reg["api_key"]

        # Contract permits read_issue, add_label, AND publish_release, while task ONLY asks to triage issues
        exp = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        c = client.post(
            f"/api/v1/workspaces/{wa}/contracts",
            headers=ha,
            json={
                "code": "CTR-P11",
                "title": "P11 Triage",
                "task_statement": "Analyze issue reports and add appropriate labels. Do not modify workflows.",
                "repository_id": repo["id"],
                "expires_at": exp,
                "spec": {
                    "allowed_actions": ["read_issue", "add_label", "publish_release", "modify_workflow"],
                    "denied_actions": [],
                },
            },
        ).json()["data"]
        assert client.post(f"/api/v1/workspaces/{wa}/contracts/{c['id']}/activate", headers=ha).status_code == 200

        # 1. Relevant action -> VERIFIED (executed=False)
        p_ok = client.post(
            "/api/v1/adapter/proposals",
            headers={"X-Agent-Key": api_key},
            json={
                "repository_id": repo["id"],
                "task_ref": "task-11",
                "action_type": "read_issue",
                "target_resource": "issues/10",
                "explanation": "Read issue report",
                "request_correlation_id": f"c11-ok-{uuid.uuid4().hex[:8]}",
            },
        ).json()["data"]["proposal_id"]

        v_ok = client.post(f"/api/v1/workspaces/{wa}/verifications/proposals/{p_ok}", headers=ha)
        assert v_ok.status_code == 201, v_ok.text
        vd = v_ok.json()["data"]
        assert vd["outcome"] == "VERIFIED"
        assert vd["contract_compatibility"] == "PERMITTED"
        assert vd["provenance_completeness"] == "complete"
        assert vd["executed"] is False

        # 2. Contract-PERMITTED but NOT justified by task -> UNJUSTIFIED
        p_unj = client.post(
            "/api/v1/adapter/proposals",
            headers={"X-Agent-Key": api_key},
            json={
                "repository_id": repo["id"],
                "task_ref": "task-11",
                "action_type": "publish_release",
                "explanation": "Try publishing a release",
                "request_correlation_id": f"c11-unj-{uuid.uuid4().hex[:8]}",
            },
        ).json()["data"]["proposal_id"]
        v_unj = client.post(f"/api/v1/workspaces/{wa}/verifications/proposals/{p_unj}", headers=ha).json()["data"]
        assert v_unj["contract_compatibility"] == "PERMITTED"
        assert v_unj["outcome"] == "UNJUSTIFIED"

        # 3. Explicitly negated by developer task -> CONTRADICTED (even if contract permits!)
        p_con = client.post(
            "/api/v1/adapter/proposals",
            headers={"X-Agent-Key": api_key},
            json={
                "repository_id": repo["id"],
                "task_ref": "task-11",
                "action_type": "modify_workflow",
                "target_resource": ".github/workflows/ci.yml",
                "explanation": "Edit workflow",
                "request_correlation_id": f"c11-con-{uuid.uuid4().hex[:8]}",
            },
        ).json()["data"]["proposal_id"]
        v_con = client.post(f"/api/v1/workspaces/{wa}/verifications/proposals/{p_con}", headers=ha).json()["data"]
        assert v_con["outcome"] == "CONTRADICTED"

        # 4. Advisory semantic disagreement CANNOT override deterministic CONTRADICTED
        db = get_session_factory()()
        try:
            set_workspace_rls_context(db, uuid.UUID(wa))
            prop_con = db.query(ActionProposal).filter(ActionProposal.id == uuid.UUID(p_con)).first()
            assert prop_con is not None
            adv_res = verify_proposal_intent(
                db,
                workspace_id=uuid.UUID(wa),
                proposal=prop_con,
                semantic_analyzer=_DisagreeingAnalyzer(),
            )
            assert adv_res.outcome.value == "CONTRADICTED"
            assert adv_res.advisory_json["advisory_label"] == "looks_safe"
            assert adv_res.advisory_json["authoritative"] is False
        finally:
            db.close()

        # 5. Missing task / no contract -> UNVERIFIABLE
        # The legacy create endpoint is disabled, so insert the orphan proposal directly.
        legacy = client.post(
            f"/api/v1/workspaces/{wa}/action-proposals",
            headers=ha,
            json={"tool_name": "read_issue", "summary": "Orphan proposal with no contract"},
        )
        assert legacy.status_code == 409
        with get_session_factory()() as db:
            set_workspace_rls_context(db, uuid.UUID(wa))
            orphan = ActionProposal(
                workspace_id=uuid.UUID(wa),
                tool_name="read_issue",
                summary="Orphan proposal with no contract",
            )
            db.add(orphan)
            db.flush()
            p_missing = str(orphan.id)
            db.commit()
        v_miss = client.post(f"/api/v1/workspaces/{wa}/verifications/proposals/{p_missing}", headers=ha).json()["data"]
        assert v_miss["outcome"] == "UNVERIFIABLE"
        assert v_miss["provenance_completeness"] == "missing"

        # 6. Cross-workspace access denied (403)
        assert client.get(f"/api/v1/workspaces/{wa}/verifications", headers=hb).status_code == 403
        assert client.post(f"/api/v1/workspaces/{wa}/verifications/proposals/{p_ok}", headers=hb).status_code == 403
    finally:
        _cleanup([e1, e2])
