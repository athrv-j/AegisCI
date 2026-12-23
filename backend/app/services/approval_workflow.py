"""Phase 16 Human Approval System workflow service.

Manages PENDING -> APPROVED | REJECTED | EXPIRED | CANCELLED transitions with:
- Immutable SHA-256 binding to proposal, exact contract/policy versions,
  verification result, action, target, and requested parameters.
- Separation-of-duties (blocks self-approval when required by policy/sensitivity).
- Strict role-based authorization.
- Quorum: `min_approvers` different people must approve; one rejection is final.
- Required rejection reason.
- Auto-expiry enforcement, replay/duplicate prevention, and append-only event log.
- In-app status ONLY — never claims email/Slack delivery.
- Approval is NOT execution; Phase 15 must still re-check every gate.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.enums import ApprovalStatus, WorkspaceRole
from app.models.governance import ContractVersion
from app.models.runtime import (
    ActionProposal,
    ApprovalEvent,
    ApprovalRequest,
    IntentVerification,
    SecurityDecision,
    TwinSimulationRun,
)

ALLOWED_APPROVAL_TRANSITIONS: dict[ApprovalStatus, frozenset[ApprovalStatus]] = {
    ApprovalStatus.PENDING: frozenset(
        {
            ApprovalStatus.APPROVED,
            ApprovalStatus.REJECTED,
            ApprovalStatus.EXPIRED,
            ApprovalStatus.CANCELLED,
        }
    ),
    ApprovalStatus.APPROVED: frozenset(),
    ApprovalStatus.REJECTED: frozenset(),
    ApprovalStatus.EXPIRED: frozenset(),
    ApprovalStatus.CANCELLED: frozenset(),
}

SENSITIVE_ACTION_TYPES: frozenset[str] = frozenset(
    {
        "modify_workflow",
        "publish_release",
        "run_shell",
        "db_migrate",
        "merge_pull_request",
        "modify_secret",
    }
)

# "approval_recorded" counts towards the quorum; "approved" is the one that completes it.
APPROVAL_EVENT_TYPES = ("approval_recorded", "approved")

DEFAULT_REQUIRED_ROLES: list[str] = [
    WorkspaceRole.OWNER.value,
    WorkspaceRole.ADMIN.value,
    WorkspaceRole.REVIEWER.value,
]


def _utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def compute_approval_binding_sha256(
    *,
    proposal_id: uuid.UUID,
    decision_id: uuid.UUID,
    contract_version_id: uuid.UUID | None,
    verification_id: uuid.UUID | None,
    policy_version_snapshot: str | None,
    action_type: str,
    target_resource: str | None,
    requested_parameters: dict[str, Any],
) -> str:
    """Compute canonical SHA-256 binding to detect payload changes or stale versions."""
    canonical = {
        "proposal_id": str(proposal_id),
        "decision_id": str(decision_id),
        "contract_version_id": str(contract_version_id) if contract_version_id else None,
        "verification_id": str(verification_id) if verification_id else None,
        "policy_version_snapshot": policy_version_snapshot,
        "action_type": action_type,
        "target_resource": target_resource,
        "requested_parameters": requested_parameters or {},
    }
    raw = json.dumps(canonical, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def verify_approval_binding_integrity(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    approval: ApprovalRequest,
) -> tuple[bool, str]:
    """Recompute live binding hash against current DB records to detect mutation or staleness."""
    if not approval.binding_sha256 or approval.proposal_id is None:
        return False, "Approval request lacks an immutable binding hash."

    proposal = (
        db.query(ActionProposal)
        .filter(
            ActionProposal.id == approval.proposal_id,
            ActionProposal.workspace_id == workspace_id,
        )
        .first()
    )
    decision = (
        db.query(SecurityDecision)
        .filter(
            SecurityDecision.id == approval.decision_id,
            SecurityDecision.workspace_id == workspace_id,
        )
        .first()
    )
    if proposal is None or decision is None:
        return False, "Bound proposal or policy decision no longer exists."

    params = (proposal.payload_json or {}).get("parameters") or {}
    if not isinstance(params, dict):
        params = {}

    live_hash = compute_approval_binding_sha256(
        proposal_id=proposal.id,
        decision_id=decision.id,
        contract_version_id=decision.contract_version_id,
        verification_id=decision.verification_id,
        policy_version_snapshot=decision.policy_version_snapshot,
        action_type=proposal.tool_name,
        target_resource=proposal.target_path,
        requested_parameters=params,
    )
    if live_hash != approval.binding_sha256:
        return False, "Proposal payload, target, action, or contract/policy version changed since approval request creation."
    if proposal.contract_version_id != approval.contract_version_id:
        return False, "Proposal contract_version_id no longer matches the approved contract version."
    return True, "Immutable binding verified."


def _append_event(
    db: Session,
    *,
    approval: ApprovalRequest,
    actor_user_id: uuid.UUID | None,
    event_type: str,
    from_status: str | None,
    to_status: str | None,
    note: str,
    details: dict[str, Any] | None = None,
) -> ApprovalEvent:
    last_ev = (
        db.query(ApprovalEvent.created_at)
        .filter(ApprovalEvent.approval_request_id == approval.id)
        .order_by(ApprovalEvent.created_at.desc())
        .first()
    )
    now = datetime.now(timezone.utc)
    if last_ev and last_ev[0]:
        last_ts = _utc(last_ev[0])
        if last_ts is not None and now <= last_ts:
            now = last_ts + timedelta(milliseconds=1)

    ev = ApprovalEvent(
        workspace_id=approval.workspace_id,
        approval_request_id=approval.id,
        actor_user_id=actor_user_id,
        event_type=event_type,
        from_status=from_status,
        to_status=to_status,
        note=note,
        details_json=details or {},
        created_at=now,
    )
    db.add(ev)
    return ev


def expire_if_overdue(db: Session, approval: ApprovalRequest) -> bool:
    """Transition PENDING -> EXPIRED when expires_at has elapsed. Returns True if expired."""
    if approval.status != ApprovalStatus.PENDING:
        return approval.status == ApprovalStatus.EXPIRED
    exp = _utc(approval.expires_at)
    if exp is not None and exp <= datetime.now(timezone.utc):
        approval.status = ApprovalStatus.EXPIRED
        approval.resolved_at = datetime.now(timezone.utc)
        approval.resolution_note = approval.resolution_note or f"Expired automatically at {exp.isoformat()}."
        _append_event(
            db,
            approval=approval,
            actor_user_id=None,
            event_type="expired",
            from_status=ApprovalStatus.PENDING.value,
            to_status=ApprovalStatus.EXPIRED.value,
            note=approval.resolution_note,
        )
        db.flush()
        db.refresh(approval)
        db.commit()
        return True
    return False


def create_approval_request_from_decision(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    decision: SecurityDecision,
    requester_user_id: uuid.UUID,
    expires_in_minutes: int = 60,
    note: str | None = None,
    idempotency_key: str | None = None,
    require_separation_of_duties: bool = True,
) -> tuple[ApprovalRequest, bool]:
    """Create a bound approval request for a policy decision (idempotent)."""
    if idempotency_key:
        existing = (
            db.query(ApprovalRequest)
            .filter(
                ApprovalRequest.workspace_id == workspace_id,
                ApprovalRequest.idempotency_key == idempotency_key,
            )
            .first()
        )
        if existing is not None:
            return existing, True

    # Prevent duplicate active PENDING request for the same decision
    pending_dup = (
        db.query(ApprovalRequest)
        .filter(
            ApprovalRequest.workspace_id == workspace_id,
            ApprovalRequest.decision_id == decision.id,
            ApprovalRequest.status == ApprovalStatus.PENDING,
        )
        .first()
    )
    if pending_dup is not None:
        if not expire_if_overdue(db, pending_dup):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A pending approval request already exists for this policy decision.",
            )

    proposal = (
        db.query(ActionProposal)
        .filter(
            ActionProposal.id == decision.proposal_id,
            ActionProposal.workspace_id == workspace_id,
        )
        .first()
    )
    if proposal is None:
        raise HTTPException(status_code=404, detail="Associated action proposal not found.")

    params = (proposal.payload_json or {}).get("parameters") or {}
    if not isinstance(params, dict):
        params = {}

    cv: ContractVersion | None = None
    if decision.contract_version_id is not None:
        cv = (
            db.query(ContractVersion)
            .filter(
                ContractVersion.id == decision.contract_version_id,
                ContractVersion.workspace_id == workspace_id,
            )
            .first()
        )

    ver: IntentVerification | None = None
    if decision.verification_id is not None:
        ver = (
            db.query(IntentVerification)
            .filter(
                IntentVerification.id == decision.verification_id,
                IntentVerification.workspace_id == workspace_id,
            )
            .first()
        )

    latest_sim = (
        db.query(TwinSimulationRun)
        .filter(
            TwinSimulationRun.workspace_id == workspace_id,
            TwinSimulationRun.proposal_id == proposal.id,
        )
        .order_by(TwinSimulationRun.created_at.desc())
        .first()
    )

    appr_req = (cv.approval_requirements or {}) if cv else {}
    min_approvers = int(appr_req.get("min_approvers") or 1)
    required_roles = list(appr_req.get("required_roles") or DEFAULT_REQUIRED_ROLES)
    if not required_roles:
        required_roles = list(DEFAULT_REQUIRED_ROLES)

    # Sensitive actions ALWAYS enforce separation of duties (cannot opt out)
    enforce_sod = True if proposal.tool_name in SENSITIVE_ACTION_TYPES else require_separation_of_duties

    binding_hash = compute_approval_binding_sha256(
        proposal_id=proposal.id,
        decision_id=decision.id,
        contract_version_id=decision.contract_version_id,
        verification_id=decision.verification_id,
        policy_version_snapshot=decision.policy_version_snapshot,
        action_type=proposal.tool_name,
        target_resource=proposal.target_path,
        requested_parameters=params,
    )

    evidence_summary: dict[str, Any] = {
        "policy_verdict": decision.verdict.value,
        "risk_score": decision.drift_score,
        "contract_compatibility": decision.contract_compatibility,
        "intent_outcome": decision.intent_outcome,
        "verification_explanation": ver.explanation if ver else None,
        "simulation_status": latest_sim.status if latest_sim else None,
        "simulation_hash": latest_sim.simulation_hash if latest_sim else None,
        "notification_delivery": "in_app_only",
    }

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=max(1, min(expires_in_minutes, 60 * 24 * 30)))

    approval = ApprovalRequest(
        workspace_id=workspace_id,
        decision_id=decision.id,
        proposal_id=proposal.id,
        contract_version_id=decision.contract_version_id,
        verification_id=decision.verification_id,
        simulation_run_id=latest_sim.id if latest_sim else None,
        requested_by_user_id=requester_user_id,
        policy_version_snapshot=decision.policy_version_snapshot,
        action_type=proposal.tool_name,
        target_resource=proposal.target_path,
        requested_parameters_json=params,
        evidence_summary_json=evidence_summary,
        binding_sha256=binding_hash,
        require_separation_of_duties=enforce_sod,
        min_approvers=min_approvers,
        required_roles_json=required_roles,
        idempotency_key=idempotency_key,
        status=ApprovalStatus.PENDING,
        expires_at=expires_at,
    )
    db.add(approval)
    db.flush()
    _append_event(
        db,
        approval=approval,
        actor_user_id=requester_user_id,
        event_type="created",
        from_status=None,
        to_status=ApprovalStatus.PENDING.value,
        note=note or f"Approval request created for action '{proposal.tool_name}' (in-app status only).",
        details={
            "binding_sha256": binding_hash,
            "require_separation_of_duties": enforce_sod,
            "expires_at": expires_at.isoformat(),
            "notification_delivery": "in_app_only",
        },
    )
    from app.services.audit_receipts import append_audit_receipt

    append_audit_receipt(
        db,
        workspace_id=workspace_id,
        event_type="approval_created",
        event_ref_type="approval_request",
        event_ref_id=str(approval.id),
        decision_id=decision.id,
        proposal_id=proposal.id,
        contract_version_id=decision.contract_version_id,
        verification_id=decision.verification_id,
        simulation_run_id=latest_sim.id if latest_sim else None,
        approval_request_id=approval.id,
        policy_version_snapshot=decision.policy_version_snapshot,
        actor_user_id=requester_user_id,
        envelope={
            "status": approval.status.value,
            "action_type": proposal.tool_name,
            "target_resource": proposal.target_path,
            "binding_sha256": binding_hash,
            "require_separation_of_duties": enforce_sod,
            "notification_delivery": "in_app_only",
        },
    )
    db.flush()
    db.refresh(approval)
    db.commit()
    return approval, False


def _lock(db: Session, approval: ApprovalRequest) -> None:
    """Re-read the request under a row lock so simultaneous reviews cannot overwrite each other."""
    db.refresh(approval, with_for_update=True)


def approver_ids(db: Session, approval: ApprovalRequest) -> set[uuid.UUID]:
    """Different people who approved this request, from the append-only event log."""
    rows = db.query(ApprovalEvent.actor_user_id).filter(
        ApprovalEvent.workspace_id == approval.workspace_id,
        ApprovalEvent.approval_request_id == approval.id,
        ApprovalEvent.event_type.in_(APPROVAL_EVENT_TYPES),
        ApprovalEvent.actor_user_id.is_not(None),
    )
    return {row[0] for row in rows}


def _assert_transition(approval: ApprovalRequest, target: ApprovalStatus) -> None:
    allowed = ALLOWED_APPROVAL_TRANSITIONS.get(approval.status, frozenset())
    if target not in allowed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Illegal approval transition from '{approval.status.value}' to '{target.value}'.",
        )


def approve_request(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    approval: ApprovalRequest,
    actor_user_id: uuid.UUID,
    actor_role: str,
    note: str | None = None,
) -> ApprovalRequest:
    _lock(db, approval)
    if expire_if_overdue(db, approval):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Approval request has expired and cannot be approved.",
        )
    _assert_transition(approval, ApprovalStatus.APPROVED)

    required_roles = set(approval.required_roles_json or DEFAULT_REQUIRED_ROLES)
    if actor_role not in required_roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role '{actor_role}' is not authorized to approve this request (required: {sorted(required_roles)}).",
        )

    if approval.require_separation_of_duties and approval.requested_by_user_id == actor_user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Self-approval is forbidden by separation-of-duties policy.",
        )

    ok_binding, binding_reason = verify_approval_binding_integrity(
        db, workspace_id=workspace_id, approval=approval
    )
    if not ok_binding:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot approve stale or modified request: {binding_reason}",
        )

    earlier = approver_ids(db, approval)
    if actor_user_id in earlier:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You already approved this request. Another person must approve it.",
        )
    count = len(earlier) + 1
    complete = count >= approval.min_approvers
    if complete:
        approval.status = ApprovalStatus.APPROVED
        approval.resolved_by_user_id = actor_user_id
        approval.resolved_at = datetime.now(timezone.utc)
        approval.resolution_note = (
            note or "Approved by reviewer (execution still requires Phase 15 gate checks)."
        )
    event_note = note or (
        approval.resolution_note if complete else f"Approval {count} of {approval.min_approvers}."
    )
    progress = {"approvals": count, "min_approvers": approval.min_approvers}
    _append_event(
        db,
        approval=approval,
        actor_user_id=actor_user_id,
        event_type="approved" if complete else "approval_recorded",
        from_status=ApprovalStatus.PENDING.value,
        to_status=approval.status.value,
        note=event_note,
        details={"actor_role": actor_role, "executed": False, **progress},
    )
    from app.services.audit_receipts import append_audit_receipt

    append_audit_receipt(
        db,
        workspace_id=workspace_id,
        event_type="approval_approved" if complete else "approval_recorded",
        event_ref_type="approval_request",
        event_ref_id=str(approval.id),
        decision_id=approval.decision_id,
        proposal_id=approval.proposal_id,
        contract_version_id=approval.contract_version_id,
        verification_id=approval.verification_id,
        simulation_run_id=approval.simulation_run_id,
        approval_request_id=approval.id,
        policy_version_snapshot=approval.policy_version_snapshot,
        actor_user_id=actor_user_id,
        envelope={
            "status": approval.status.value,
            "actor_role": actor_role,
            "binding_sha256": approval.binding_sha256,
            "note": event_note,
            **progress,
            "executed": False,
        },
    )
    db.flush()
    db.refresh(approval)
    db.commit()
    return approval


def reject_request(
    db: Session,
    *,
    approval: ApprovalRequest,
    actor_user_id: uuid.UUID,
    actor_role: str,
    reason: str,
) -> ApprovalRequest:
    cleaned = reason.strip()
    if len(cleaned) < 3:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A rejection reason (at least 3 characters) is required.",
        )
    _lock(db, approval)
    if expire_if_overdue(db, approval):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Approval request has already expired.",
        )
    _assert_transition(approval, ApprovalStatus.REJECTED)

    required_roles = set(approval.required_roles_json or DEFAULT_REQUIRED_ROLES)
    if actor_role not in required_roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role '{actor_role}' is not authorized to reject this request.",
        )

    approval.status = ApprovalStatus.REJECTED
    approval.resolved_by_user_id = actor_user_id
    approval.resolved_at = datetime.now(timezone.utc)
    approval.resolution_note = cleaned
    _append_event(
        db,
        approval=approval,
        actor_user_id=actor_user_id,
        event_type="rejected",
        from_status=ApprovalStatus.PENDING.value,
        to_status=ApprovalStatus.REJECTED.value,
        note=cleaned,
        details={"actor_role": actor_role},
    )
    from app.services.audit_receipts import append_audit_receipt

    append_audit_receipt(
        db,
        workspace_id=approval.workspace_id,
        event_type="approval_rejected",
        event_ref_type="approval_request",
        event_ref_id=str(approval.id),
        decision_id=approval.decision_id,
        proposal_id=approval.proposal_id,
        contract_version_id=approval.contract_version_id,
        verification_id=approval.verification_id,
        simulation_run_id=approval.simulation_run_id,
        approval_request_id=approval.id,
        policy_version_snapshot=approval.policy_version_snapshot,
        actor_user_id=actor_user_id,
        envelope={"status": "rejected", "actor_role": actor_role, "reason": cleaned},
    )
    db.flush()
    db.refresh(approval)
    db.commit()
    return approval


def cancel_request(
    db: Session,
    *,
    approval: ApprovalRequest,
    actor_user_id: uuid.UUID,
    actor_role: str,
    reason: str | None = None,
) -> ApprovalRequest:
    _lock(db, approval)
    if expire_if_overdue(db, approval):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Approval request has already expired.",
        )
    _assert_transition(approval, ApprovalStatus.CANCELLED)

    is_requester = approval.requested_by_user_id == actor_user_id
    is_admin = actor_role in {WorkspaceRole.OWNER.value, WorkspaceRole.ADMIN.value}
    if not (is_requester or is_admin):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the requester or a workspace OWNER/ADMIN can cancel this request.",
        )

    note = (reason or "").strip() or "Cancelled by authorized user."
    approval.status = ApprovalStatus.CANCELLED
    approval.resolved_by_user_id = actor_user_id
    approval.resolved_at = datetime.now(timezone.utc)
    approval.resolution_note = note
    _append_event(
        db,
        approval=approval,
        actor_user_id=actor_user_id,
        event_type="cancelled",
        from_status=ApprovalStatus.PENDING.value,
        to_status=ApprovalStatus.CANCELLED.value,
        note=note,
        details={"actor_role": actor_role},
    )
    from app.services.audit_receipts import append_audit_receipt

    append_audit_receipt(
        db,
        workspace_id=approval.workspace_id,
        event_type="approval_cancelled",
        event_ref_type="approval_request",
        event_ref_id=str(approval.id),
        decision_id=approval.decision_id,
        proposal_id=approval.proposal_id,
        contract_version_id=approval.contract_version_id,
        verification_id=approval.verification_id,
        simulation_run_id=approval.simulation_run_id,
        approval_request_id=approval.id,
        policy_version_snapshot=approval.policy_version_snapshot,
        actor_user_id=actor_user_id,
        envelope={"status": "cancelled", "actor_role": actor_role, "note": note},
    )
    db.flush()
    db.refresh(approval)
    db.commit()
    return approval


def expire_request(
    db: Session,
    *,
    approval: ApprovalRequest,
    actor_user_id: uuid.UUID,
    reason: str | None = None,
) -> ApprovalRequest:
    _lock(db, approval)
    _assert_transition(approval, ApprovalStatus.EXPIRED)
    note = (reason or "").strip() or "Marked expired by workspace administrator."
    approval.status = ApprovalStatus.EXPIRED
    approval.resolved_by_user_id = actor_user_id
    approval.resolved_at = datetime.now(timezone.utc)
    approval.resolution_note = note
    _append_event(
        db,
        approval=approval,
        actor_user_id=actor_user_id,
        event_type="expired",
        from_status=ApprovalStatus.PENDING.value,
        to_status=ApprovalStatus.EXPIRED.value,
        note=note,
    )
    from app.services.audit_receipts import append_audit_receipt

    append_audit_receipt(
        db,
        workspace_id=approval.workspace_id,
        event_type="approval_expired",
        event_ref_type="approval_request",
        event_ref_id=str(approval.id),
        decision_id=approval.decision_id,
        proposal_id=approval.proposal_id,
        contract_version_id=approval.contract_version_id,
        verification_id=approval.verification_id,
        simulation_run_id=approval.simulation_run_id,
        approval_request_id=approval.id,
        policy_version_snapshot=approval.policy_version_snapshot,
        actor_user_id=actor_user_id,
        envelope={"status": "expired", "note": note},
    )
    db.flush()
    db.refresh(approval)
    db.commit()
    return approval


def add_comment(
    db: Session,
    *,
    approval: ApprovalRequest,
    actor_user_id: uuid.UUID,
    comment: str,
) -> ApprovalEvent:
    cleaned = comment.strip()
    if len(cleaned) < 2:
        raise HTTPException(status_code=400, detail="Comment cannot be empty.")
    ev = _append_event(
        db,
        approval=approval,
        actor_user_id=actor_user_id,
        event_type="commented",
        from_status=approval.status.value,
        to_status=approval.status.value,
        note=cleaned,
    )
    db.flush()
    db.refresh(ev)
    db.commit()
    return ev
