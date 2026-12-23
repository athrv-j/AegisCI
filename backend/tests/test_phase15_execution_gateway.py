"""Phase 15 Controlled Execution Gateway tests against live Neon PostgreSQL."""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import get_settings
from app.core.security import auth_rate_limiter
from app.database.connection import dispose_engine, get_engine
from app.main import create_app
from app.services.execution_gateway import (
    ExecutorContext,
    ExecutorOutcome,
    ExecutorPartialFailureError,
    ExecutorTransientError,
    register_executor_for_testing,
    unregister_executor_for_testing,
)


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    dispose_engine()
    get_settings.cache_clear()
    auth_rate_limiter.reset()
    if not get_settings().is_database_configured:
        pytest.skip("Neon DATABASE_URL not configured")
    monkeypatch.setenv("AUTH_RATE_LIMIT_MAX", "200")
    monkeypatch.setenv("EXECUTION_ENABLED", "false")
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


class _SlowExecutor:
    name = "test_slow"
    is_dry_run_only = False

    def execute(self, ctx: ExecutorContext) -> ExecutorOutcome:
        time.sleep(2.5)
        return ExecutorOutcome(confirmed=True, summary="too late")


class _UnconfirmedExecutor:
    name = "test_unconfirmed"
    is_dry_run_only = False

    def execute(self, ctx: ExecutorContext) -> ExecutorOutcome:
        return ExecutorOutcome(confirmed=False, summary="ambiguous upstream response")


class _PartialFailExecutor:
    name = "test_partial"
    is_dry_run_only = False

    def execute(self, ctx: ExecutorContext) -> ExecutorOutcome:
        raise ExecutorPartialFailureError("wrote step 1, failed step 2", {"step1": "done"})


class _TransientExecutor:
    name = "test_transient"
    is_dry_run_only = False

    def __init__(self, fail_times: int) -> None:
        self.fail_times = fail_times
        self.calls = 0

    def execute(self, ctx: ExecutorContext) -> ExecutorOutcome:
        self.calls += 1
        if self.calls <= self.fail_times:
            raise ExecutorTransientError(f"transient failure #{self.calls}")
        return ExecutorOutcome(confirmed=True, summary="recovered on retry")


def test_phase15_execution_gateway_gates_idempotency_failures_and_isolation(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner_email = f"p15-o-{uuid.uuid4().hex[:8]}@phase15.test"
    other_email = f"p15-x-{uuid.uuid4().hex[:8]}@phase15.test"
    pw = "StrongTestPassword!123"
    register_executor_for_testing(_SlowExecutor())
    register_executor_for_testing(_UnconfirmedExecutor())
    register_executor_for_testing(_PartialFailExecutor())
    transient = _TransientExecutor(fail_times=1)
    register_executor_for_testing(transient)

    try:
        o = client.post(
            "/api/v1/auth/register",
            json={
                "email": owner_email,
                "password": pw,
                "full_name": "P15 Owner",
                "workspace_name": "P15 WS",
            },
        ).json()["data"]
        x = client.post(
            "/api/v1/auth/register",
            json={
                "email": other_email,
                "password": pw,
                "full_name": "P15 Other",
                "workspace_name": "P15 Other WS",
            },
        ).json()["data"]

        ho = {"Authorization": f"Bearer {o['access_token']}"}
        hx = {"Authorization": f"Bearer {x['access_token']}"}
        ws = o["workspaces"][0]["id"]
        ex = f"/api/v1/workspaces/{ws}/executions"

        # 1. Status confirms disabled by default & zero GitHub writes
        st = client.get(f"{ex}/status", headers=ho).json()["data"]
        assert st["execution_enabled"] is False
        assert st["github_writes_enabled"] is False
        assert st["default_mode"] == "dry_run"

        # Setup repo, agent, active contract, policy allow rule, snapshot
        repo = client.post(
            f"/api/v1/workspaces/{ws}/repositories",
            headers=ho,
            json={"full_name": "acme/p15-repo"},
        ).json()["data"]
        reg = client.post(
            f"/api/v1/workspaces/{ws}/agents/register",
            headers=ho,
            json={"name": "P15 Agent", "slug": "p15-agent", "capabilities": ["read_issue", "add_label", "modify_workflow"]},
        ).json()["data"]
        api_key = reg["api_key"]
        exp = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()

        contract = client.post(
            f"/api/v1/workspaces/{ws}/contracts",
            headers=ho,
            json={
                "code": "CTR-P15",
                "title": "P15 Contract",
                "task_statement": "Analyze issues and add labels. Do not modify workflows.",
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
        client.post(f"/api/v1/workspaces/{ws}/contracts/{contract['id']}/activate", headers=ho)
        client.post(
            f"/api/v1/workspaces/{ws}/policy-engine/rules",
            headers=ho,
            json={
                "code": "POL-P15-ALLOW",
                "name": "Allow read_issue",
                "action": "allow",
                "severity": "low",
                "priority": 10,
                "conditions": {"actions": ["read_issue"], "resources": ["issues/**"]},
            },
        )
        snap = client.post(
            f"/api/v1/workspaces/{ws}/digital-twin/snapshots",
            headers=ho,
            json={"name": "p15-snap", "repository_id": repo["id"], "completeness": "complete", "state_json": {"issues": {"issues/15": {"labels": []}}}},
        ).json()["data"]

        # Bypass attempt: Agent API key MUST be rejected on execution routes (401)
        assert (
            client.post(
                f"{ex}/dry-run/proposals/{uuid.uuid4()}",
                headers={"X-Agent-Key": api_key},
                json={"idempotency_key": "agent-bypass"},
            ).status_code
            == 401
        )

        # Submit allowed proposal (read_issue) & denied proposal (modify_workflow)
        p_ok = client.post(
            "/api/v1/adapter/proposals",
            headers={"X-Agent-Key": api_key},
            json={
                "repository_id": repo["id"],
                "task_ref": "t-15",
                "action_type": "read_issue",
                "target_resource": "issues/15",
                "explanation": "Read issue 15",
                "request_correlation_id": f"p15-ok-{uuid.uuid4().hex[:8]}",
            },
        ).json()["data"]["proposal_id"]

        p_deny = client.post(
            "/api/v1/adapter/proposals",
            headers={"X-Agent-Key": api_key},
            json={
                "repository_id": repo["id"],
                "task_ref": "t-15",
                "action_type": "modify_workflow",
                "target_resource": ".github/workflows/ci.yml",
                "explanation": "Modify workflow",
                "request_correlation_id": f"p15-deny-{uuid.uuid4().hex[:8]}",
            },
        ).json()["data"]["proposal_id"]

        # 2. Live execution MUST fail with 403 while EXECUTION_ENABLED=false
        live_disabled = client.post(
            f"{ex}/execute/proposals/{p_ok}",
            headers=ho,
            json={"idempotency_key": "live-disabled-1", "executor_name": "sandbox_echo"},
        )
        assert live_disabled.status_code == 403

        # 3. Missing Phase 11/12/13 gates -> dry-run ESCALATED
        dr_missing = client.post(
            f"{ex}/dry-run/proposals/{p_ok}",
            headers=ho,
            json={"idempotency_key": "dr-missing-1"},
        ).json()["data"]
        assert dr_missing["state"] == "ESCALATED"
        assert dr_missing["executor_confirmed"] is False

        # 4. Run Phase 11 + Phase 12 + Phase 13 on p_ok -> dry-run SUCCEEDED + idempotent replay
        client.post(f"/api/v1/workspaces/{ws}/verifications/proposals/{p_ok}", headers=ho)
        client.post(f"/api/v1/workspaces/{ws}/policy-engine/evaluate/proposals/{p_ok}", headers=ho)
        client.post(
            f"/api/v1/workspaces/{ws}/digital-twin/simulations/proposals/{p_ok}",
            headers=ho,
            json={"snapshot_id": snap["id"]},
        )

        dr_ok = client.post(
            f"{ex}/dry-run/proposals/{p_ok}",
            headers=ho,
            json={"idempotency_key": "dr-ok-idem-1"},
        ).json()["data"]
        assert dr_ok["state"] == "SUCCEEDED"
        assert dr_ok["executor_confirmed"] is True
        assert dr_ok["replayed"] is False
        assert [e["to_state"] for e in dr_ok["events"]] == ["RECEIVED", "VALIDATING", "READY", "EXECUTING", "SUCCEEDED"]

        # Duplicate idempotency key returns cached attempt without re-running
        dr_replay = client.post(
            f"{ex}/dry-run/proposals/{p_ok}",
            headers=ho,
            json={"idempotency_key": "dr-ok-idem-1"},
        ).json()["data"]
        assert dr_replay["id"] == dr_ok["id"]
        assert dr_replay["replayed"] is True

        # 5. Denied proposal -> DENIED
        client.post(f"/api/v1/workspaces/{ws}/verifications/proposals/{p_deny}", headers=ho)
        client.post(f"/api/v1/workspaces/{ws}/policy-engine/evaluate/proposals/{p_deny}", headers=ho)
        dr_deny = client.post(
            f"{ex}/dry-run/proposals/{p_deny}",
            headers=ho,
            json={"idempotency_key": "dr-deny-1"},
        ).json()["data"]
        assert dr_deny["state"] == "DENIED"

        # 6. Enable live sandbox explicitly with allowlist -> SUCCEEDED, timeout->UNKNOWN, unconfirmed->UNKNOWN, partial->FAILED, transient->retry SUCCEEDED
        monkeypatch.setenv("EXECUTION_ENABLED", "true")
        monkeypatch.setenv("EXECUTION_ALLOWED_ACTIONS", "read_issue")
        monkeypatch.setenv("EXECUTION_ALLOWED_TARGETS", "issues/**")
        monkeypatch.setenv("EXECUTION_MAX_TIMEOUT_SECONDS", "1")
        monkeypatch.setenv("EXECUTION_MAX_RETRIES", "1")
        get_settings.cache_clear()

        live_ok = client.post(
            f"{ex}/execute/proposals/{p_ok}",
            headers=ho,
            json={"idempotency_key": "live-ok-1", "executor_name": "sandbox_echo"},
        ).json()["data"]
        assert live_ok["state"] == "SUCCEEDED"
        assert live_ok["executor_confirmed"] is True

        # Timeout -> UNKNOWN (never SUCCEEDED)
        live_to = client.post(
            f"{ex}/execute/proposals/{p_ok}",
            headers=ho,
            json={"idempotency_key": "live-to-1", "executor_name": "test_slow", "timeout_seconds": 1},
        ).json()["data"]
        assert live_to["state"] == "UNKNOWN"
        assert live_to["error_code"] == "EXECUTOR_TIMEOUT"
        assert live_to["executor_confirmed"] is False

        # Unconfirmed return -> UNKNOWN
        live_unc = client.post(
            f"{ex}/execute/proposals/{p_ok}",
            headers=ho,
            json={"idempotency_key": "live-unc-1", "executor_name": "test_unconfirmed"},
        ).json()["data"]
        assert live_unc["state"] == "UNKNOWN"
        assert live_unc["executor_confirmed"] is False

        # Partial failure -> FAILED
        live_pf = client.post(
            f"{ex}/execute/proposals/{p_ok}",
            headers=ho,
            json={"idempotency_key": "live-pf-1", "executor_name": "test_partial"},
        ).json()["data"]
        assert live_pf["state"] == "FAILED"
        assert live_pf["error_code"] == "PARTIAL_FAILURE"

        # Bounded retry succeeds after 1 transient failure
        live_tr = client.post(
            f"{ex}/execute/proposals/{p_ok}",
            headers=ho,
            json={"idempotency_key": "live-tr-1", "executor_name": "test_transient", "max_retries": 1},
        ).json()["data"]
        assert live_tr["state"] == "SUCCEEDED"
        assert live_tr["attempts_count"] == 2

        # 7. Stale decision rejected (set max age low / age decision in DB)
        with get_engine().begin() as conn:
            conn.execute(text("SELECT set_config('app.current_workspace_id', :w, true)"), {"w": ws})
            conn.execute(
                text(
                    "UPDATE security_decisions SET created_at = now() - interval '1 hour' WHERE proposal_id = :p"
                ),
                {"p": p_ok},
            )
        dr_stale = client.post(
            f"{ex}/dry-run/proposals/{p_ok}",
            headers=ho,
            json={"idempotency_key": "dr-stale-1"},
        ).json()["data"]
        assert dr_stale["state"] == "ESCALATED"
        assert any("stale" in g["detail"].lower() for g in dr_stale["gate_checks"] if not g["passed"])

        # 8. Cross-workspace isolation -> 403
        assert client.get(f"{ex}/status", headers=hx).status_code == 403
        assert client.get(f"{ex}/attempts", headers=hx).status_code == 403
        assert client.get(f"{ex}/attempts/{dr_ok['id']}", headers=hx).status_code == 403
        assert client.get(f"{ex}/attempts/{dr_ok['id']}/timeline", headers=hx).status_code == 403
        assert (
            client.post(
                f"{ex}/dry-run/proposals/{p_ok}",
                headers=hx,
                json={"idempotency_key": "cross-ws-1"},
            ).status_code
            == 403
        )
    finally:
        unregister_executor_for_testing("test_slow")
        unregister_executor_for_testing("test_unconfirmed")
        unregister_executor_for_testing("test_partial")
        unregister_executor_for_testing("test_transient")
        _cleanup([owner_email, other_email])
