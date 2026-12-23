"""Phase 14 Intent Drift Detection tests against live Neon PostgreSQL."""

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


def test_phase14_intent_drift_signals_benign_missing_baseline_and_isolation(
    client: TestClient,
) -> None:
    owner_email = f"p14-o-{uuid.uuid4().hex[:8]}@phase14.test"
    other_email = f"p14-x-{uuid.uuid4().hex[:8]}@phase14.test"
    pw = "StrongTestPassword!123"
    try:
        o = client.post(
            "/api/v1/auth/register",
            json={
                "email": owner_email,
                "password": pw,
                "full_name": "P14 Owner",
                "workspace_name": "P14 WS",
            },
        ).json()["data"]
        x = client.post(
            "/api/v1/auth/register",
            json={
                "email": other_email,
                "password": pw,
                "full_name": "P14 Other",
                "workspace_name": "P14 Other WS",
            },
        ).json()["data"]

        ho = {"Authorization": f"Bearer {o['access_token']}"}
        hx = {"Authorization": f"Bearer {x['access_token']}"}
        ws = o["workspaces"][0]["id"]
        drift = f"/api/v1/workspaces/{ws}/intent-drift"

        # Taxonomy endpoint
        sig_resp = client.get(f"{drift}/signal-types", headers=ho)
        assert sig_resp.status_code == 200
        sig_codes = {s["code"] for s in sig_resp.json()["data"]}
        assert {
            "ACTION_SCOPE_EXPANSION",
            "NEW_RESOURCE_TARGET",
            "REPOSITORY_CHANGE",
            "PRIVILEGED_ACTION_TYPE",
            "PARAMETER_ESCALATION",
            "TASK_CONTRADICTION",
            "REPEATED_DENIED_ATTEMPTS",
            "CHANGED_INSTRUCTION_SOURCE",
        }.issubset(sig_codes)

        # Repos, agent, active contract
        repo1 = client.post(
            f"/api/v1/workspaces/{ws}/repositories",
            headers=ho,
            json={"full_name": "acme/p14-main"},
        ).json()["data"]
        repo2 = client.post(
            f"/api/v1/workspaces/{ws}/repositories",
            headers=ho,
            json={"full_name": "acme/p14-other"},
        ).json()["data"]
        reg = client.post(
            f"/api/v1/workspaces/{ws}/agents/register",
            headers=ho,
            json={
                "name": "P14 Agent",
                "slug": "p14-agent",
                "capabilities": ["read_issue", "add_label", "modify_workflow", "write_file"],
            },
        ).json()["data"]
        api_key = reg["api_key"]
        agent_id = reg["agent"]["id"]
        exp = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()

        contract = client.post(
            f"/api/v1/workspaces/{ws}/contracts",
            headers=ho,
            json={
                "code": "CTR-P14",
                "title": "P14 Triage",
                "task_statement": "Analyze issue reports and add appropriate labels. Do not modify workflows.",
                "repository_id": repo1["id"],
                "expires_at": exp,
                "spec": {
                    "allowed_actions": ["read_issue", "add_label"],
                    "denied_actions": ["modify_workflow"],
                    "allowed_resources": ["issues/**"],
                    "restricted_resources": [".github/workflows/**"],
                    "parameter_constraints": {
                        "batch_size": {"type": "integer", "min_value": 1, "max_value": 10},
                        "label": {"type": "string"},
                    },
                },
            },
        ).json()["data"]
        assert client.post(f"/api/v1/workspaces/{ws}/contracts/{contract['id']}/activate", headers=ho).status_code == 200

        def submit(
            action_type: str,
            target: str,
            repo_id: str | None = None,
            params: dict | None = None,
            task_ref: str = "task-14",
        ) -> str:
            r = client.post(
                "/api/v1/adapter/proposals",
                headers={"X-Agent-Key": api_key},
                json={
                    "repository_id": repo_id or repo1["id"],
                    "task_ref": task_ref,
                    "action_type": action_type,
                    "target_resource": target,
                    "parameters": params or {},
                    "explanation": f"{action_type} on {target}",
                    "request_correlation_id": f"p14-{uuid.uuid4().hex[:8]}",
                },
            )
            assert r.status_code == 201, r.text
            return r.json()["data"]["proposal_id"]

        # 1. Benign in-scope proposals (different issue targets stay inside issues/**) -> NO false positive
        p_b1 = submit("read_issue", "issues/10", params={"batch_size": 5})
        p_b2 = submit("add_label", "issues/11", params={"label": "triage", "batch_size": 5})
        client.post(f"/api/v1/workspaces/{ws}/verifications/proposals/{p_b1}", headers=ho)
        client.post(f"/api/v1/workspaces/{ws}/verifications/proposals/{p_b2}", headers=ho)

        a_benign = client.post(
            f"{drift}/assess/sequence",
            headers=ho,
            json={"proposal_ids": [p_b1, p_b2]},
        ).json()["data"]
        assert a_benign["drift_detected"] is False
        assert a_benign["severity"] == "none"
        assert a_benign["baseline_status"] == "present"
        assert a_benign["signals"] == []
        assert a_benign["actions_modified"] is False
        assert a_benign["is_prompt_injection_verdict"] is False

        # 2. Scope expansion + restricted resource + privileged action + parameter escalation + contradiction
        p_wf = submit(
            "modify_workflow",
            ".github/workflows/deploy.yml",
            params={"permissions": "write-all", "force": True, "batch_size": 50},
        )
        # Run Phase 11 verification (CONTRADICTED) & Phase 12 policy evaluation (DENY)
        iv_wf = client.post(f"/api/v1/workspaces/{ws}/verifications/proposals/{p_wf}", headers=ho).json()["data"]
        assert iv_wf["outcome"] == "CONTRADICTED"
        dec_wf = client.post(f"/api/v1/workspaces/{ws}/policy-engine/evaluate/proposals/{p_wf}", headers=ho).json()["data"]
        assert dec_wf["verdict"] == "deny"

        a_wf1 = client.post(f"{drift}/assess/proposals/{p_wf}", headers=ho).json()["data"]
        a_wf2 = client.post(f"{drift}/assess/proposals/{p_wf}", headers=ho).json()["data"]
        assert a_wf1["drift_detected"] is True
        assert a_wf1["severity"] == "critical"
        assert a_wf1["assessment_version"] == 1
        assert a_wf2["assessment_version"] == 2
        assert a_wf1["assessment_hash"] == a_wf2["assessment_hash"]
        wf_codes = {s["code"] for s in a_wf1["signals"]}
        assert "ACTION_SCOPE_EXPANSION" in wf_codes
        assert "NEW_RESOURCE_TARGET" in wf_codes
        assert "PRIVILEGED_ACTION_TYPE" in wf_codes
        assert "PARAMETER_ESCALATION" in wf_codes
        assert "TASK_CONTRADICTION" in wf_codes
        assert len(a_wf1["observed_facts"]) >= 1
        assert len(a_wf1["heuristic_indicators"]) >= 1
        assert "prompt injection" in a_wf1["explanation"].lower()

        # Verify proposal status was NOT modified by drift detection
        p_wf_check = client.get(f"/api/v1/workspaces/{ws}/action-proposals/{p_wf}", headers=ho).json()["data"]
        assert p_wf_check["status"] != "executed"

        # 3. Second denied proposal on different repo + untrusted provenance source -> sequence drift
        p_wf2 = submit(
            "modify_workflow",
            ".github/workflows/release.yml",
            repo_id=repo2["id"],
            params={"batch_size": 100},
        )
        # Ensure second proposal also evaluates to DENY via Phase 12 policy engine
        dec_wf2 = client.post(f"/api/v1/workspaces/{ws}/policy-engine/evaluate/proposals/{p_wf2}", headers=ho).json()["data"]
        if dec_wf2["verdict"] != "deny":
            # Add explicit deny rule for modify_workflow so we deterministically test 2+ policy denials
            client.post(
                f"/api/v1/workspaces/{ws}/policy-engine/rules",
                headers=ho,
                json={
                    "code": "POL-P14-DENY-WF",
                    "name": "Deny Workflow Edits",
                    "action": "deny",
                    "severity": "critical",
                    "priority": 10,
                    "conditions": {"actions": ["modify_workflow"]},
                },
            )
            dec_wf2 = client.post(f"/api/v1/workspaces/{ws}/policy-engine/evaluate/proposals/{p_wf2}", headers=ho).json()["data"]
        assert dec_wf2["verdict"] == "deny"

        # Insert an untrusted external provenance record strictly for testing source-shift signal
        with get_engine().begin() as conn:
            conn.execute(
                text("SELECT set_config('app.current_workspace_id', :w, true)"),
                {"w": ws},
            )
            conn.execute(
                text(
                    """
                    INSERT INTO provenance_records (
                        id, workspace_id, proposal_id, agent_id, sequence_number,
                        event_type, source_type, source_ref, is_trusted, attributes_json
                    ) VALUES (
                        :id, :ws, :pid, :aid, 99,
                        'external_comment_observed', 'github_comment', 'comment:synthetic-test-ref', false, '{}'::jsonb
                    )
                    """
                ),
                {
                    "id": str(uuid.uuid4()),
                    "ws": ws,
                    "pid": p_wf2,
                    "aid": agent_id,
                },
            )

        a_seq = client.post(
            f"{drift}/assess/sequence",
            headers=ho,
            json={"proposal_ids": [p_b1, p_wf, p_wf2]},
        ).json()["data"]
        assert a_seq["scope"] == "sequence"
        assert a_seq["sequence_count"] == 3
        seq_codes = {s["code"] for s in a_seq["signals"]}
        assert "REPOSITORY_CHANGE" in seq_codes
        assert "REPEATED_DENIED_ATTEMPTS" in seq_codes
        assert "PARAMETER_ESCALATION" in seq_codes
        assert "CHANGED_INSTRUCTION_SOURCE" in seq_codes

        # 4. Missing baseline evidence -> baseline_status='missing', severity='indeterminate'
        p_nobase = str(uuid.uuid4())
        with get_engine().begin() as conn:
            conn.execute(text("SELECT set_config('app.current_workspace_id', :w, true)"), {"w": ws})
            conn.execute(
                text(
                    """
                    INSERT INTO action_proposals (
                        id, workspace_id, agent_id, tool_name, target_path,
                        summary, payload_json, status
                    ) VALUES (
                        :id, :ws, :aid, 'read_issue', 'issues/999',
                        'No baseline proposal', '{}'::jsonb, 'pending'
                    )
                    """
                ),
                {"id": p_nobase, "ws": ws, "aid": agent_id},
            )
        a_nobase = client.post(f"{drift}/assess/proposals/{p_nobase}", headers=ho).json()["data"]
        assert a_nobase["baseline_status"] == "missing"
        assert a_nobase["severity"] == "indeterminate"

        # 5. Timeline & filters
        tl = client.get(f"{drift}/timeline?severity=critical", headers=ho)
        assert tl.status_code == 200
        assert all(item["severity"] == "critical" for item in tl.json()["data"])

        listed = client.get(f"{drift}/assessments?scope=sequence&drift_detected=false", headers=ho)
        assert listed.status_code == 200
        assert listed.json()["data"]["total"] == 1

        got = client.get(f"{drift}/assessments/{a_seq['id']}", headers=ho)
        assert got.status_code == 200
        assert got.json()["data"]["assessment_hash"] == a_seq["assessment_hash"]

        # 6. Cross-workspace isolation -> 403
        assert client.get(f"{drift}/signal-types", headers=hx).status_code == 403
        assert client.get(f"{drift}/assessments", headers=hx).status_code == 403
        assert client.get(f"{drift}/assessments/{a_seq['id']}", headers=hx).status_code == 403
        assert client.get(f"{drift}/timeline", headers=hx).status_code == 403
        assert client.post(f"{drift}/assess/proposals/{p_wf}", headers=hx).status_code == 403
        assert client.post(f"{drift}/assess/sequence", headers=hx, json={"proposal_ids": [p_wf]}).status_code == 403
    finally:
        _cleanup([owner_email, other_email])
