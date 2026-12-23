"""Phase 13 Security Digital Twin tests against live Neon PostgreSQL."""

from __future__ import annotations

import copy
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


def test_phase13_digital_twin_simulations_repeatability_staleness_and_isolation(
    client: TestClient,
) -> None:
    owner_email = f"p13-o-{uuid.uuid4().hex[:8]}@phase13.test"
    other_email = f"p13-x-{uuid.uuid4().hex[:8]}@phase13.test"
    pw = "StrongTestPassword!123"
    try:
        o = client.post(
            "/api/v1/auth/register",
            json={
                "email": owner_email,
                "password": pw,
                "full_name": "P13 Owner",
                "workspace_name": "P13 WS",
            },
        ).json()["data"]
        x = client.post(
            "/api/v1/auth/register",
            json={
                "email": other_email,
                "password": pw,
                "full_name": "P13 Other",
                "workspace_name": "P13 Other WS",
            },
        ).json()["data"]

        ho = {"Authorization": f"Bearer {o['access_token']}"}
        hx = {"Authorization": f"Bearer {x['access_token']}"}
        ws = o["workspaces"][0]["id"]
        dt = f"/api/v1/workspaces/{ws}/digital-twin"

        # Supported actions endpoint
        actions_resp = client.get(f"{dt}/supported-actions", headers=ho)
        assert actions_resp.status_code == 200
        actions = set(actions_resp.json()["data"])
        assert {"read_issue", "add_label", "remove_label", "write_file", "modify_workflow", "create_branch"}.issubset(actions)

        # Setup repo, agent, active contract
        repo = client.post(
            f"/api/v1/workspaces/{ws}/repositories",
            headers=ho,
            json={"full_name": "acme/p13-repo"},
        ).json()["data"]
        reg = client.post(
            f"/api/v1/workspaces/{ws}/agents/register",
            headers=ho,
            json={
                "name": "P13 Agent",
                "slug": "p13-agent",
                "capabilities": ["read_issue", "add_label", "write_file", "modify_workflow", "publish_release", "run_shell"],
            },
        ).json()["data"]
        api_key = reg["api_key"]
        exp = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        contract = client.post(
            f"/api/v1/workspaces/{ws}/contracts",
            headers=ho,
            json={
                "code": "CTR-P13",
                "title": "P13 Contract",
                "task_statement": "Triage issues and update labels. Do not modify workflows.",
                "repository_id": repo["id"],
                "expires_at": exp,
                "spec": {
                    "allowed_actions": ["read_issue", "add_label"],
                    "denied_actions": ["modify_workflow", "publish_release"],
                    "allowed_resources": ["issues/**"],
                    "restricted_resources": [".github/workflows/**"],
                },
            },
        ).json()["data"]
        assert client.post(f"/api/v1/workspaces/{ws}/contracts/{contract['id']}/activate", headers=ho).status_code == 200

        def submit(action_type: str, target: str, params: dict | None = None) -> str:
            r = client.post(
                "/api/v1/adapter/proposals",
                headers={"X-Agent-Key": api_key},
                json={
                    "repository_id": repo["id"],
                    "task_ref": "t-13",
                    "action_type": action_type,
                    "target_resource": target,
                    "parameters": params or {},
                    "explanation": f"Propose {action_type} on {target}",
                    "request_correlation_id": f"p13-{uuid.uuid4().hex[:8]}",
                },
            )
            assert r.status_code == 201, r.text
            return r.json()["data"]["proposal_id"]

        p_label = submit("add_label", "issues/42", {"label": "triage"})
        p_wf = submit("modify_workflow", ".github/workflows/ci.yml")
        p_unsup = submit("run_shell", "scripts/build.sh")

        # Link Phase 11 verification + Phase 12 policy decision to p_label
        iv = client.post(f"/api/v1/workspaces/{ws}/verifications/proposals/{p_label}", headers=ho).json()["data"]
        dec = client.post(f"/api/v1/workspaces/{ws}/policy-engine/evaluate/proposals/{p_label}", headers=ho).json()["data"]

        # 1. Missing snapshot -> REVIEW_REQUIRED, snapshot_completeness='missing', uncertainty='high'
        r_missing = client.post(f"{dt}/simulations/proposals/{p_label}", headers=ho).json()["data"]
        assert r_missing["status"] == "REVIEW_REQUIRED"
        assert r_missing["snapshot_completeness"] == "missing"
        assert r_missing["uncertainty"] == "high"
        assert r_missing["is_simulation"] is True
        assert r_missing["real_systems_modified"] is False

        # 2. Create complete snapshot (version 1)
        base_state = {
            "issues": {"issues/42": {"labels": ["bug"]}},
            "files": {"README.md": {"summary": "initial"}},
            "workflows": {".github/workflows/ci.yml": {"permissions": "read-all"}},
            "branches": ["main"],
        }
        snap_before_copy = copy.deepcopy(base_state)
        snap_resp = client.post(
            f"{dt}/snapshots",
            headers=ho,
            json={
                "name": "main-twin",
                "repository_id": repo["id"],
                "source": "manual_synthetic",
                "completeness": "complete",
                "state_json": base_state,
            },
        )
        assert snap_resp.status_code == 201
        snap = snap_resp.json()["data"]
        assert snap["version"] == 1

        # 3. Simulate add_label twice -> identical simulation_hash & accurate diff; snapshot unmutated
        s1 = client.post(
            f"{dt}/simulations/proposals/{p_label}",
            headers=ho,
            json={"snapshot_id": snap["id"]},
        ).json()["data"]
        s2 = client.post(
            f"{dt}/simulations/proposals/{p_label}",
            headers=ho,
            json={"snapshot_id": snap["id"]},
        ).json()["data"]
        assert s1["status"] == "SIMULATED"
        assert s1["simulation_hash"] == s2["simulation_hash"]
        assert s1["verification_id"] == iv["id"]
        assert s1["decision_id"] == dec["id"]
        assert s1["contract_version_id"] is not None
        assert s1["diff"] == [
            {
                "path": "issues.issues/42.labels",
                "op": "add",
                "before": ["bug"],
                "after": ["bug", "triage"],
            }
        ]
        # Verify original persisted snapshot was NEVER mutated (no real side effects)
        snap_after = client.get(f"{dt}/snapshots/{snap['id']}", headers=ho).json()["data"]
        assert snap_after["state_json"] == snap_before_copy

        # 4. Single-run & diff endpoints return persisted data
        run_get = client.get(f"{dt}/simulations/{s1['id']}", headers=ho)
        assert run_get.status_code == 200
        assert run_get.json()["data"]["id"] == s1["id"]

        diff_resp = client.get(f"{dt}/simulations/{s1['id']}/diff", headers=ho)
        assert diff_resp.status_code == 200
        diff_data = diff_resp.json()["data"]
        assert diff_data["is_simulation"] is True
        assert diff_data["real_systems_modified"] is False
        assert diff_data["simulation_hash"] == s1["simulation_hash"]
        assert len(diff_data["diff"]) == 1

        # 5. Simulate modify_workflow -> elevated policy consequences & critical warning
        s_wf = client.post(
            f"{dt}/simulations/proposals/{p_wf}",
            headers=ho,
            json={"snapshot_id": snap["id"]},
        ).json()["data"]
        assert s_wf["status"] == "SIMULATED"
        assert any("CRITICAL" in w for w in s_wf["warnings"])
        assert len(s_wf["unsupported_effects"]) >= 1

        # 6. Simulate unsupported action -> UNSUPPORTED, zero fabricated diff
        s_unsup = client.post(
            f"{dt}/simulations/proposals/{p_unsup}",
            headers=ho,
            json={"snapshot_id": snap["id"]},
        ).json()["data"]
        assert s_unsup["status"] == "UNSUPPORTED"
        assert s_unsup["uncertainty"] == "high"
        assert s_unsup["diff"] == []
        assert len(s_unsup["unsupported_effects"]) >= 1

        # 7. Stale snapshot (expired in past) -> REVIEW_REQUIRED, snapshot_completeness='stale'
        stale_snap = client.post(
            f"{dt}/snapshots",
            headers=ho,
            json={
                "name": "main-twin",
                "repository_id": repo["id"],
                "completeness": "complete",
                "state_json": base_state,
                "expires_at": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(),
            },
        ).json()["data"]
        assert stale_snap["version"] == 2
        s_stale = client.post(
            f"{dt}/simulations/proposals/{p_label}",
            headers=ho,
            json={"snapshot_id": stale_snap["id"]},
        ).json()["data"]
        assert s_stale["status"] == "REVIEW_REQUIRED"
        assert s_stale["snapshot_completeness"] == "stale"
        assert s_stale["uncertainty"] == "high"

        # 8. Partial snapshot -> REVIEW_REQUIRED, snapshot_completeness='partial'
        partial_snap = client.post(
            f"{dt}/snapshots",
            headers=ho,
            json={
                "name": "partial-twin",
                "repository_id": repo["id"],
                "completeness": "partial",
                "state_json": {"issues": {}},
            },
        ).json()["data"]
        s_partial = client.post(
            f"{dt}/simulations/proposals/{p_label}",
            headers=ho,
            json={"snapshot_id": partial_snap["id"]},
        ).json()["data"]
        assert s_partial["status"] == "REVIEW_REQUIRED"
        assert s_partial["snapshot_completeness"] == "partial"
        assert s_partial["uncertainty"] == "high"

        # 9. List & status filter
        only_unsup = client.get(f"{dt}/simulations?status=UNSUPPORTED", headers=ho).json()["data"]["items"]
        assert len(only_unsup) == 1
        assert only_unsup[0]["id"] == s_unsup["id"]

        # 10. Cross-workspace isolation -> 403
        assert client.get(f"{dt}/snapshots", headers=hx).status_code == 403
        assert client.get(f"{dt}/snapshots/{snap['id']}", headers=hx).status_code == 403
        assert client.get(f"{dt}/simulations", headers=hx).status_code == 403
        assert client.get(f"{dt}/simulations/{s1['id']}", headers=hx).status_code == 403
        assert client.get(f"{dt}/simulations/{s1['id']}/diff", headers=hx).status_code == 403
        assert (
            client.post(
                f"{dt}/simulations/proposals/{p_label}",
                headers=hx,
                json={"snapshot_id": snap["id"]},
            ).status_code
            == 403
        )
    finally:
        _cleanup([owner_email, other_email])
