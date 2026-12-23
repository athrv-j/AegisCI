"""Phase 15 Controlled Execution Gateway service.

Enforces the strict execution boundary between security verification and any
executor invocation.

Safety invariants:
- Real production execution is DISABLED by default (`EXECUTION_ENABLED=false`).
- Default mode is `dry_run`.
- No GitHub production writes exist in this phase.
- Agents NEVER call executors directly and CANNOT supply verdicts.
- Every live invocation requires an authenticated workspace member (OWNER/ADMIN),
  explicit config enablement, action/target allowlists, an approved registered
  executor, and a fresh re-check of ALL security gates immediately before running.
- Never reports `SUCCEEDED` without explicit executor confirmation (`confirmed=True`).
- Timeouts and unconfirmed returns resolve safely to `UNKNOWN` (never retried blindly).
- Partial failures resolve safely to `FAILED` with diagnostic details persisted.
"""

from __future__ import annotations

import copy
import uuid
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Protocol

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.security import set_workspace_rls_context
from app.models.enums import (
    ApprovalStatus,
    ContractStatus,
    IntentVerificationOutcome,
    VerdictType,
)
from app.models.governance import Agent, ContractVersion, IntentContract
from app.models.identity import Workspace
from app.models.runtime import (
    ActionProposal,
    ApprovalRequest,
    ExecutionAttempt,
    ExecutionEvent,
    IntentVerification,
    SecurityDecision,
    TwinSimulationRun,
)
from app.services.contract_engine import matches_resource_pattern, normalize_resource_path

EXECUTION_STATES: tuple[str, ...] = (
    "RECEIVED",
    "VALIDATING",
    "DENIED",
    "ESCALATED",
    "READY",
    "EXECUTING",
    "SUCCEEDED",
    "FAILED",
    "UNKNOWN",
)

ALLOWED_STATE_TRANSITIONS: dict[str, frozenset[str]] = {
    "RECEIVED": frozenset({"VALIDATING"}),
    "VALIDATING": frozenset({"DENIED", "ESCALATED", "READY"}),
    "READY": frozenset({"EXECUTING", "DENIED", "ESCALATED"}),
    "EXECUTING": frozenset({"SUCCEEDED", "FAILED", "UNKNOWN"}),
    "DENIED": frozenset(),
    "ESCALATED": frozenset(),
    "SUCCEEDED": frozenset(),
    "FAILED": frozenset(),
    "UNKNOWN": frozenset(),
}

TERMINAL_STATES: frozenset[str] = frozenset({"DENIED", "ESCALATED", "SUCCEEDED", "FAILED", "UNKNOWN"})

# Documented alternate execution path audit:
ALTERNATE_EXECUTION_PATH_NOTES: list[str] = [
    "Agents authenticate only via X-Agent-Key on /api/v1/adapter/proposals and have zero access to /executions routes.",
    "Digital Twin (Phase 13) operates strictly on deep-copied synthetic snapshots with zero external side effects.",
    "Intent Drift (Phase 14) is read-only/advisory and never mutates proposals or invokes tools.",
    "GitHub production write executors are intentionally absent in Phase 15.",
]


class ExecutorTransientError(RuntimeError):
    """Retryable transient error raised by a sandboxed executor."""


class ExecutorPartialFailureError(RuntimeError):
    """Non-retryable partial execution failure with partial state details."""

    def __init__(self, message: str, partial_result: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.partial_result = partial_result or {}


@dataclass(frozen=True)
class ExecutorContext:
    workspace_id: uuid.UUID
    proposal_id: uuid.UUID
    attempt_id: uuid.UUID
    idempotency_key: str
    action_type: str
    target_resource: str | None
    parameters: dict[str, Any]
    timeout_seconds: int
    sandbox_state: dict[str, Any] | None = None


@dataclass(frozen=True)
class ExecutorOutcome:
    confirmed: bool
    summary: str
    result: dict[str, Any] = field(default_factory=dict)


class ApprovedExecutor(Protocol):
    name: str
    is_dry_run_only: bool

    def execute(self, ctx: ExecutorContext) -> ExecutorOutcome:
        ...


class DryRunNoopExecutor:
    """Default zero-side-effect dry-run executor."""

    name = "dry_run_noop"
    is_dry_run_only = True

    def execute(self, ctx: ExecutorContext) -> ExecutorOutcome:
        return ExecutorOutcome(
            confirmed=True,
            summary=f"Dry-run preview complete for '{ctx.action_type}' (zero side effects).",
            result={
                "dry_run": True,
                "action_type": ctx.action_type,
                "target_resource": ctx.target_resource,
                "external_systems_modified": False,
            },
        )


class SandboxEchoExecutor:
    """Approved zero-GitHub-write sandbox executor for controlled live-mode verification."""

    name = "sandbox_echo"
    is_dry_run_only = False

    def execute(self, ctx: ExecutorContext) -> ExecutorOutcome:
        return ExecutorOutcome(
            confirmed=True,
            summary=f"Sandbox executor confirmed '{ctx.action_type}' (no external/GitHub writes).",
            result={
                "sandbox": True,
                "external_systems_modified": False,
                "github_writes": False,
                "idempotency_key": ctx.idempotency_key,
                "action_type": ctx.action_type,
                "target_resource": ctx.target_resource,
            },
        )


class SandboxStateExecutor:
    """Applies allowed issue actions to an in-memory copy of the sandbox repository state."""

    name = "sandbox_state"
    is_dry_run_only = True  # Never selectable for live execution.

    def execute(self, ctx: ExecutorContext) -> ExecutorOutcome:
        if ctx.sandbox_state is None:
            raise ValueError("Sandbox state is required.")
        state = copy.deepcopy(ctx.sandbox_state)
        if ctx.action_type == "add_label":
            labels = state["issues"][ctx.target_resource]["labels"]
            label = ctx.parameters["label"]
            if label not in labels:
                labels.append(label)
        elif ctx.action_type != "read_issue":
            raise ValueError(f"No sandbox tool exists for '{ctx.action_type}'.")
        return ExecutorOutcome(
            confirmed=True,
            summary=f"Sandbox applied '{ctx.action_type}' (no GitHub writes).",
            result={"sandbox": True, "external_systems_modified": False, "state": state},
        )


EXECUTOR_REGISTRY: dict[str, ApprovedExecutor] = {
    "dry_run_noop": DryRunNoopExecutor(),
    "sandbox_echo": SandboxEchoExecutor(),
    "sandbox_state": SandboxStateExecutor(),
}


def register_executor_for_testing(executor: ApprovedExecutor) -> None:
    """Test helper to inject controlled failure/timeout/unconfirmed executors."""
    EXECUTOR_REGISTRY[executor.name] = executor


def unregister_executor_for_testing(name: str) -> None:
    if name not in {"dry_run_noop", "sandbox_echo", "sandbox_state"}:
        EXECUTOR_REGISTRY.pop(name, None)


def _utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _transition(
    db: Session,
    attempt: ExecutionAttempt,
    to_state: str,
    reason: str,
    *,
    details: dict[str, Any] | None = None,
    event_ts: datetime | None = None,
) -> None:
    from_state = attempt.state
    allowed = ALLOWED_STATE_TRANSITIONS.get(from_state, frozenset())
    if to_state not in allowed:
        raise RuntimeError(f"Illegal execution state transition: {from_state} -> {to_state}")
    attempt.state = to_state
    db.add(
        ExecutionEvent(
            workspace_id=attempt.workspace_id,
            attempt_id=attempt.id,
            from_state=from_state,
            to_state=to_state,
            reason=reason,
            details_json=details or {},
            created_at=event_ts or datetime.now(timezone.utc),
        )
    )
    db.flush()


@dataclass
class GateEvaluation:
    gates: list[dict[str, Any]]
    disposition: str  # "READY" | "DENIED" | "ESCALATED"
    reason: str
    contract_version_id: uuid.UUID | None
    verification_id: uuid.UUID | None
    decision_id: uuid.UUID | None
    simulation_run_id: uuid.UUID | None
    approval_request_id: uuid.UUID | None
    normalized_target: str | None


def evaluate_execution_gates(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    proposal: ActionProposal,
    mode: str,
    executor_name: str,
    settings: Settings | None = None,
    now: datetime | None = None,
) -> GateEvaluation:
    """Re-verify every prerequisite immediately prior to execution (fail-closed)."""
    cfg = settings or get_settings()
    ts = now or datetime.now(timezone.utc)
    gates: list[dict[str, Any]] = []
    deny_reasons: list[str] = []
    escalate_reasons: list[str] = []

    def add_gate(gate: str, passed: bool, detail: str, failure_disposition: str = "DENIED") -> None:
        gates.append(
            {
                "gate": gate,
                "passed": passed,
                "detail": detail,
                "checked_at": ts.isoformat(),
            }
        )
        if not passed:
            if failure_disposition == "ESCALATED":
                escalate_reasons.append(f"{gate}: {detail}")
            else:
                deny_reasons.append(f"{gate}: {detail}")

    # 1. Workspace active
    ws = db.query(Workspace).filter(Workspace.id == workspace_id).first()
    if ws is None or not ws.is_active:
        add_gate("workspace_active", False, "Workspace does not exist or is inactive.", "DENIED")
    else:
        add_gate("workspace_active", True, f"Workspace '{ws.slug}' is active.")

    # 2. Agent active
    if proposal.agent_id is None:
        add_gate("agent_active", False, "Proposal has no authenticated agent reference.", "DENIED")
    else:
        agent = (
            db.query(Agent)
            .filter(
                Agent.id == proposal.agent_id,
                Agent.workspace_id == workspace_id,
                Agent.deleted_at.is_(None),
            )
            .first()
        )
        if agent is None or not agent.is_active:
            add_gate("agent_active", False, "Agent is missing, deleted, or disabled.", "DENIED")
        else:
            add_gate("agent_active", True, f"Agent '{agent.slug}' is active.")
            if agent.capabilities and proposal.tool_name not in agent.capabilities:
                add_gate(
                    "agent_capability",
                    False,
                    f"Action '{proposal.tool_name}' is outside the agent's declared capabilities.",
                    "DENIED",
                )

    # 3. Parameters & target normalization
    params = (proposal.payload_json or {}).get("parameters") or {}
    normalized_target: str | None = None
    if not isinstance(params, dict):
        add_gate("parameters_valid", False, "Proposal parameters must be a JSON object.", "DENIED")
    elif proposal.target_path:
        ok_p, norm_p, err_p = normalize_resource_path(proposal.target_path)
        if not ok_p:
            add_gate("parameters_valid", False, f"Invalid target path: {err_p}", "DENIED")
        else:
            normalized_target = norm_p
            add_gate("parameters_valid", True, f"Target normalized to '{norm_p}'.")
    else:
        add_gate("parameters_valid", True, "Parameters are a valid object (no target path).")

    # 4. Active immutable contract version
    contract: IntentContract | None = None
    cv: ContractVersion | None = None
    requires_approval = False
    if proposal.contract_version_id is None:
        add_gate(
            "contract_active_immutable",
            False,
            "No pinned contract_version_id on proposal.",
            "DENIED",
        )
    else:
        cv = (
            db.query(ContractVersion)
            .filter(
                ContractVersion.id == proposal.contract_version_id,
                ContractVersion.workspace_id == workspace_id,
            )
            .first()
        )
        if cv is not None:
            contract = (
                db.query(IntentContract)
                .filter(
                    IntentContract.id == cv.contract_id,
                    IntentContract.workspace_id == workspace_id,
                    IntentContract.deleted_at.is_(None),
                )
                .first()
            )
        if cv is None or contract is None:
            add_gate(
                "contract_active_immutable",
                False,
                "Pinned contract version or parent contract not found.",
                "DENIED",
            )
        else:
            exp = _utc(cv.expires_at or contract.expires_at)
            if not cv.is_immutable:
                add_gate(
                    "contract_active_immutable",
                    False,
                    "Contract version is not immutable/activated.",
                    "DENIED",
                )
            elif contract.status != ContractStatus.ACTIVE or cv.status != ContractStatus.ACTIVE:
                add_gate(
                    "contract_active_immutable",
                    False,
                    f"Contract/version not active (contract={contract.status.value}, version={cv.status.value}).",
                    "DENIED",
                )
            elif exp is not None and exp <= ts:
                add_gate(
                    "contract_active_immutable",
                    False,
                    f"Contract expired at {exp.isoformat()}.",
                    "DENIED",
                )
            else:
                add_gate(
                    "contract_active_immutable",
                    True,
                    f"Immutable active contract {contract.code} v{cv.version_number} verified.",
                )
                appr_req = cv.approval_requirements or {}
                req_actions = set(appr_req.get("actions") or [])
                req_resources = list(appr_req.get("resources") or [])
                if proposal.tool_name in req_actions:
                    requires_approval = True
                if normalized_target and any(
                    matches_resource_pattern(normalized_target, pat) for pat in req_resources
                ):
                    requires_approval = True

    # 5. Fresh Phase 11 Intent Verification
    latest_ver = (
        db.query(IntentVerification)
        .filter(
            IntentVerification.workspace_id == workspace_id,
            IntentVerification.proposal_id == proposal.id,
        )
        .order_by(IntentVerification.created_at.desc())
        .first()
    )
    if latest_ver is None:
        add_gate(
            "intent_verification_fresh",
            False,
            "No Phase 11 intent verification found for this proposal.",
            "ESCALATED",
        )
    else:
        ver_age = (ts - _utc(latest_ver.created_at)).total_seconds()
        if cv is not None and latest_ver.contract_version_id != cv.id:
            add_gate(
                "intent_verification_fresh",
                False,
                "Intent verification contract_version_id does not match pinned proposal contract version.",
                "DENIED",
            )
        elif ver_age > cfg.execution_decision_max_age_seconds:
            add_gate(
                "intent_verification_fresh",
                False,
                f"Intent verification is stale ({int(ver_age)}s > max {cfg.execution_decision_max_age_seconds}s).",
                "ESCALATED",
            )
        elif latest_ver.outcome == IntentVerificationOutcome.VERIFIED:
            add_gate(
                "intent_verification_fresh",
                True,
                f"Fresh VERIFIED intent check ({int(ver_age)}s old).",
            )
        elif latest_ver.outcome == IntentVerificationOutcome.CONTRADICTED:
            add_gate(
                "intent_verification_fresh",
                False,
                f"Intent verification outcome is {latest_ver.outcome.value}.",
                "DENIED",
            )
        else:
            add_gate(
                "intent_verification_fresh",
                False,
                f"Intent verification outcome is {latest_ver.outcome.value} (requires review).",
                "ESCALATED",
            )

    # 6. Fresh Phase 12 Policy Decision
    latest_dec = (
        db.query(SecurityDecision)
        .filter(
            SecurityDecision.workspace_id == workspace_id,
            SecurityDecision.proposal_id == proposal.id,
        )
        .order_by(SecurityDecision.created_at.desc())
        .first()
    )
    if latest_dec is None:
        add_gate(
            "policy_decision_fresh",
            False,
            "No Phase 12 policy decision found for this proposal.",
            "ESCALATED",
        )
    else:
        dec_age = (ts - _utc(latest_dec.created_at)).total_seconds()
        if cv is not None and latest_dec.contract_version_id != cv.id:
            add_gate(
                "policy_decision_fresh",
                False,
                "Policy decision contract_version_id does not match pinned proposal contract version.",
                "DENIED",
            )
        elif dec_age > cfg.execution_decision_max_age_seconds:
            add_gate(
                "policy_decision_fresh",
                False,
                f"Policy decision is stale ({int(dec_age)}s > max {cfg.execution_decision_max_age_seconds}s).",
                "ESCALATED",
            )
        elif latest_dec.verdict == VerdictType.ALLOW:
            add_gate(
                "policy_decision_fresh",
                True,
                f"Fresh ALLOW policy decision ({int(dec_age)}s old).",
            )
        elif latest_dec.verdict == VerdictType.DENY:
            add_gate(
                "policy_decision_fresh",
                False,
                "Policy decision verdict is DENY.",
                "DENIED",
            )
        else:
            requires_approval = True
            add_gate(
                "policy_decision_fresh",
                False,
                "Policy decision verdict is ESCALATE — human approval required.",
                "ESCALATED",
            )

    # 7. Phase 13 Security Digital Twin Simulation
    latest_sim = (
        db.query(TwinSimulationRun)
        .filter(
            TwinSimulationRun.workspace_id == workspace_id,
            TwinSimulationRun.proposal_id == proposal.id,
        )
        .order_by(TwinSimulationRun.created_at.desc())
        .first()
    )
    if latest_sim is None:
        add_gate(
            "simulation_present",
            False,
            "No Phase 13 Digital Twin simulation run found for this proposal.",
            "ESCALATED",
        )
    elif latest_sim.status != "SIMULATED":
        add_gate(
            "simulation_present",
            False,
            f"Latest simulation status is '{latest_sim.status}' (requires SIMULATED).",
            "ESCALATED",
        )
    else:
        add_gate(
            "simulation_present",
            True,
            f"Digital Twin simulation completed ({latest_sim.simulation_hash[:12]}…).",
        )

    # 8. Human Approval check (when required by contract or escalated policy decision)
    latest_approval: ApprovalRequest | None = None
    if latest_dec is not None:
        latest_approval = (
            db.query(ApprovalRequest)
            .filter(
                ApprovalRequest.workspace_id == workspace_id,
                ApprovalRequest.decision_id == latest_dec.id,
            )
            .order_by(ApprovalRequest.created_at.desc())
            .first()
        )
    if requires_approval:
        if latest_approval is None:
            add_gate(
                "approval_satisfied",
                False,
                "Required human approval request is missing.",
                "ESCALATED",
            )
        else:
            from app.services.approval_workflow import (
                approver_ids,
                verify_approval_binding_integrity,
            )

            appr_exp = _utc(latest_approval.expires_at)
            if latest_approval.status == ApprovalStatus.REJECTED:
                add_gate("approval_satisfied", False, "Approval request was REJECTED.", "DENIED")
            elif latest_approval.status != ApprovalStatus.APPROVED:
                add_gate(
                    "approval_satisfied",
                    False,
                    f"Approval request status is '{latest_approval.status.value}'.",
                    "ESCALATED",
                )
            elif appr_exp is not None and appr_exp <= ts:
                add_gate("approval_satisfied", False, "Approval request has expired.", "ESCALATED")
            elif (
                latest_approval.min_approvers > 1
                and (got := len(approver_ids(db, latest_approval))) < latest_approval.min_approvers
            ):
                add_gate(
                    "approval_satisfied",
                    False,
                    f"Only {got} of {latest_approval.min_approvers} required people approved.",
                    "ESCALATED",
                )
            elif latest_approval.binding_sha256:
                ok_bind, bind_msg = verify_approval_binding_integrity(
                    db, workspace_id=workspace_id, approval=latest_approval
                )
                if not ok_bind:
                    add_gate(
                        "approval_satisfied",
                        False,
                        f"Approval binding mismatch: {bind_msg}",
                        "DENIED",
                    )
                else:
                    add_gate(
                        "approval_satisfied",
                        True,
                        "Approved, unexpired, and binding-verified human approval present.",
                    )
            else:
                add_gate("approval_satisfied", True, "Approved and unexpired human approval present.")
    else:
        add_gate("approval_satisfied", True, "No additional approval required by contract or policy.")

    # 9. Live execution config, allowlists, and approved executor
    if mode == "live":
        executor = EXECUTOR_REGISTRY.get(executor_name)
        if not cfg.execution_enabled:
            add_gate(
                "live_execution_config",
                False,
                "Real execution is disabled by configuration (EXECUTION_ENABLED=false).",
                "DENIED",
            )
        elif executor is None or executor.is_dry_run_only:
            add_gate(
                "live_execution_config",
                False,
                f"Executor '{executor_name}' is not an approved live executor.",
                "DENIED",
            )
        elif proposal.tool_name not in cfg.execution_allowed_action_set:
            add_gate(
                "live_execution_config",
                False,
                f"Action '{proposal.tool_name}' is not in EXECUTION_ALLOWED_ACTIONS allowlist.",
                "DENIED",
            )
        elif not cfg.execution_allowed_target_list:
            add_gate(
                "live_execution_config",
                False,
                "EXECUTION_ALLOWED_TARGETS allowlist is empty (fail-closed).",
                "DENIED",
            )
        elif normalized_target and not any(
            matches_resource_pattern(normalized_target, pat) for pat in cfg.execution_allowed_target_list
        ):
            add_gate(
                "live_execution_config",
                False,
                f"Target '{normalized_target}' does not match EXECUTION_ALLOWED_TARGETS allowlist.",
                "DENIED",
            )
        else:
            add_gate(
                "live_execution_config",
                True,
                f"Allowlisted live executor '{executor_name}' and target approved.",
            )
    elif mode == "sandbox":
        add_gate(
            "live_execution_config",
            executor_name == "sandbox_state",
            "Sandbox mode only permits the 'sandbox_state' executor (no external writes).",
        )
    else:
        add_gate(
            "live_execution_config",
            True,
            "Dry-run mode active — real execution gates evaluated in preview mode.",
        )

    if deny_reasons:
        disposition = "DENIED"
        reason = "; ".join(deny_reasons)
    elif escalate_reasons:
        disposition = "ESCALATED"
        reason = "; ".join(escalate_reasons)
    else:
        disposition = "READY"
        reason = "All pre-execution security gates passed."

    return GateEvaluation(
        gates=gates,
        disposition=disposition,
        reason=reason,
        contract_version_id=cv.id if cv else None,
        verification_id=latest_ver.id if latest_ver else None,
        decision_id=latest_dec.id if latest_dec else None,
        simulation_run_id=latest_sim.id if latest_sim else None,
        approval_request_id=latest_approval.id if latest_approval else None,
        normalized_target=normalized_target,
    )


def execute_proposal_through_gateway(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    proposal: ActionProposal,
    requested_by_user_id: uuid.UUID | None,
    mode: str,
    idempotency_key: str,
    executor_name: str = "dry_run_noop",
    timeout_seconds: int | None = None,
    max_retries: int | None = None,
    settings: Settings | None = None,
    sandbox_state: dict[str, Any] | None = None,
) -> tuple[ExecutionAttempt, bool]:
    """Run controlled dry-run or live execution through the gateway.

    Returns `(attempt, replayed_from_idempotency_cache)`.
    """
    cfg = settings or get_settings()

    # Idempotency check (workspace-scoped)
    existing = (
        db.query(ExecutionAttempt)
        .filter(
            ExecutionAttempt.workspace_id == workspace_id,
            ExecutionAttempt.idempotency_key == idempotency_key,
        )
        .first()
    )
    if existing is not None:
        return existing, True

    bounded_timeout = min(max(timeout_seconds or cfg.execution_max_timeout_seconds, 1), cfg.execution_max_timeout_seconds)
    bounded_retries = min(max(0 if max_retries is None else max_retries, 0), cfg.execution_max_retries)
    chosen_executor = "dry_run_noop" if mode == "dry_run" else executor_name

    params = (proposal.payload_json or {}).get("parameters") or {}
    if not isinstance(params, dict):
        params = {}

    attempt = ExecutionAttempt(
        workspace_id=workspace_id,
        proposal_id=proposal.id,
        agent_id=proposal.agent_id,
        repository_id=proposal.repository_id,
        requested_by_user_id=requested_by_user_id,
        mode=mode,
        state="RECEIVED",
        idempotency_key=idempotency_key,
        executor_name=chosen_executor,
        action_type=proposal.tool_name,
        target_resource=proposal.target_path,
        parameters_json=params,
        timeout_seconds=bounded_timeout,
        max_retries=bounded_retries,
        attempts_count=0,
        executor_confirmed=False,
    )
    db.add(attempt)
    db.flush()
    base_ts = datetime.now(timezone.utc)
    step = 0

    def next_ts() -> datetime:
        nonlocal step
        ts = base_ts + timedelta(milliseconds=step)
        step += 1
        return ts

    db.add(
        ExecutionEvent(
            workspace_id=workspace_id,
            attempt_id=attempt.id,
            from_state=None,
            to_state="RECEIVED",
            reason=f"Execution request received (mode={mode}, executor={chosen_executor}).",
            details_json={"idempotency_key": idempotency_key},
            created_at=next_ts(),
        )
    )
    db.flush()

    _transition(db, attempt, "VALIDATING", "Evaluating pre-execution security gates.", event_ts=next_ts())

    # Gate evaluation
    eval_res = evaluate_execution_gates(
        db,
        workspace_id=workspace_id,
        proposal=proposal,
        mode=mode,
        executor_name=chosen_executor,
        settings=cfg,
    )
    attempt.contract_version_id = eval_res.contract_version_id
    attempt.verification_id = eval_res.verification_id
    attempt.decision_id = eval_res.decision_id
    attempt.simulation_run_id = eval_res.simulation_run_id
    attempt.approval_request_id = eval_res.approval_request_id
    attempt.gate_checks_json = eval_res.gates

    if eval_res.disposition != "READY":
        _transition(
            db,
            attempt,
            eval_res.disposition,
            eval_res.reason,
            details={"gate_count": len(eval_res.gates)},
            event_ts=next_ts(),
        )
        attempt.outcome_summary = eval_res.reason
        attempt.error_code = f"GATE_{eval_res.disposition}"
        attempt.completed_at = datetime.now(timezone.utc)
        from app.services.audit_receipts import append_audit_receipt

        append_audit_receipt(
            db,
            workspace_id=workspace_id,
            event_type="execution_completed",
            event_ref_type="execution_attempt",
            event_ref_id=str(attempt.id),
            decision_id=attempt.decision_id,
            proposal_id=attempt.proposal_id,
            contract_version_id=attempt.contract_version_id,
            verification_id=attempt.verification_id,
            simulation_run_id=attempt.simulation_run_id,
            approval_request_id=attempt.approval_request_id,
            execution_attempt_id=attempt.id,
            actor_user_id=requested_by_user_id,
            envelope={
                "mode": attempt.mode,
                "state": attempt.state,
                "executor_name": attempt.executor_name,
                "executor_confirmed": attempt.executor_confirmed,
                "idempotency_key": attempt.idempotency_key,
                "action_type": attempt.action_type,
                "target_resource": attempt.target_resource,
                "error_code": attempt.error_code,
                "summary": attempt.outcome_summary,
            },
        )
        db.flush()
        db.refresh(attempt)
        db.commit()
        return attempt, False

    _transition(db, attempt, "READY", "All pre-execution security gates passed.", event_ts=next_ts())

    # Immediately before execution, re-check gates for live mode to reject TOCTOU/stale shifts
    if mode == "live":
        recheck = evaluate_execution_gates(
            db,
            workspace_id=workspace_id,
            proposal=proposal,
            mode=mode,
            executor_name=chosen_executor,
            settings=cfg,
        )
        attempt.gate_checks_json = recheck.gates
        if recheck.disposition != "READY":
            _transition(
                db,
                attempt,
                recheck.disposition,
                f"Just-in-time re-check rejected execution: {recheck.reason}",
                event_ts=next_ts(),
            )
            attempt.outcome_summary = recheck.reason
            attempt.error_code = f"RECHECK_{recheck.disposition}"
            attempt.completed_at = datetime.now(timezone.utc)
            from app.services.audit_receipts import append_audit_receipt

            append_audit_receipt(
                db,
                workspace_id=workspace_id,
                event_type="execution_completed",
                event_ref_type="execution_attempt",
                event_ref_id=str(attempt.id),
                decision_id=attempt.decision_id,
                proposal_id=attempt.proposal_id,
                contract_version_id=attempt.contract_version_id,
                verification_id=attempt.verification_id,
                simulation_run_id=attempt.simulation_run_id,
                approval_request_id=attempt.approval_request_id,
                execution_attempt_id=attempt.id,
                actor_user_id=requested_by_user_id,
                envelope={
                    "mode": attempt.mode,
                    "state": attempt.state,
                    "executor_name": attempt.executor_name,
                    "executor_confirmed": attempt.executor_confirmed,
                    "idempotency_key": attempt.idempotency_key,
                    "action_type": attempt.action_type,
                    "target_resource": attempt.target_resource,
                    "error_code": attempt.error_code,
                    "summary": attempt.outcome_summary,
                },
            )
            db.flush()
            db.refresh(attempt)
            db.commit()
            return attempt, False

    executor = EXECUTOR_REGISTRY[chosen_executor]
    attempt.started_at = datetime.now(timezone.utc)
    _transition(db, attempt, "EXECUTING", f"Dispatching to executor '{chosen_executor}'.", event_ts=next_ts())
    db.commit()
    # The RLS context ends with the transaction, so bind it again for the result writes.
    set_workspace_rls_context(db, workspace_id)

    ctx = ExecutorContext(
        workspace_id=workspace_id,
        proposal_id=proposal.id,
        attempt_id=attempt.id,
        idempotency_key=idempotency_key,
        action_type=proposal.tool_name,
        target_resource=eval_res.normalized_target,
        parameters=params,
        timeout_seconds=bounded_timeout,
        sandbox_state=sandbox_state,
    )

    last_exc: Exception | None = None
    max_total_calls = 1 + (0 if mode == "dry_run" else bounded_retries)
    for call_num in range(1, max_total_calls + 1):
        attempt.attempts_count = call_num
        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(executor.execute, ctx)
                outcome = future.result(timeout=bounded_timeout)

            if not outcome.confirmed:
                attempt.executor_confirmed = False
                attempt.outcome_summary = outcome.summary or "Executor did not confirm outcome."
                attempt.error_code = "EXECUTOR_UNCONFIRMED"
                attempt.result_json = outcome.result
                _transition(
                    db,
                    attempt,
                    "UNKNOWN",
                    "Executor returned without explicit confirmation; outcome marked UNKNOWN.",
                    event_ts=next_ts(),
                )
                break

            attempt.executor_confirmed = True
            attempt.outcome_summary = outcome.summary
            attempt.result_json = outcome.result
            _transition(db, attempt, "SUCCEEDED", outcome.summary, event_ts=next_ts())
            break

        except FutureTimeoutError:
            attempt.executor_confirmed = False
            attempt.error_code = "EXECUTOR_TIMEOUT"
            attempt.error_detail = f"Executor timed out after {bounded_timeout}s."
            attempt.outcome_summary = (
                f"Execution timed out after {bounded_timeout}s; side-effect status is UNKNOWN."
            )
            _transition(
                db,
                attempt,
                "UNKNOWN",
                attempt.outcome_summary,
                event_ts=next_ts(),
            )
            break

        except ExecutorPartialFailureError as exc:
            attempt.executor_confirmed = False
            attempt.error_code = "PARTIAL_FAILURE"
            attempt.error_detail = str(exc)
            attempt.result_json = exc.partial_result
            attempt.outcome_summary = f"Partial failure encountered: {exc}"
            _transition(
                db,
                attempt,
                "FAILED",
                attempt.outcome_summary,
                details={"partial_result": exc.partial_result},
                event_ts=next_ts(),
            )
            break

        except ExecutorTransientError as exc:
            last_exc = exc
            if call_num < max_total_calls:
                continue
            attempt.executor_confirmed = False
            attempt.error_code = "RETRIES_EXHAUSTED"
            attempt.error_detail = str(last_exc)
            attempt.outcome_summary = f"Executor failed after {call_num} attempt(s): {last_exc}"
            _transition(db, attempt, "FAILED", attempt.outcome_summary, event_ts=next_ts())
            break

        except Exception as exc:
            attempt.executor_confirmed = False
            attempt.error_code = "EXECUTOR_ERROR"
            attempt.error_detail = f"{type(exc).__name__}: {exc}"
            attempt.outcome_summary = f"Executor raised an error: {type(exc).__name__}"
            _transition(db, attempt, "FAILED", attempt.outcome_summary, event_ts=next_ts())
            break

    attempt.completed_at = datetime.now(timezone.utc)
    from app.services.audit_receipts import append_audit_receipt

    append_audit_receipt(
        db,
        workspace_id=workspace_id,
        event_type="execution_completed",
        event_ref_type="execution_attempt",
        event_ref_id=str(attempt.id),
        decision_id=attempt.decision_id,
        proposal_id=attempt.proposal_id,
        contract_version_id=attempt.contract_version_id,
        verification_id=attempt.verification_id,
        simulation_run_id=attempt.simulation_run_id,
        approval_request_id=attempt.approval_request_id,
        execution_attempt_id=attempt.id,
        actor_user_id=requested_by_user_id,
        envelope={
            "mode": attempt.mode,
            "state": attempt.state,
            "executor_name": attempt.executor_name,
            "executor_confirmed": attempt.executor_confirmed,
            "idempotency_key": attempt.idempotency_key,
            "action_type": attempt.action_type,
            "target_resource": attempt.target_resource,
            "attempts_count": attempt.attempts_count,
            "error_code": attempt.error_code,
            "summary": attempt.outcome_summary,
        },
    )
    db.flush()
    db.refresh(attempt)
    db.commit()
    return attempt, False
