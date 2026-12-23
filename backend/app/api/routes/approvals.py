"""Phase 16 workspace-scoped Human Approval System API routes."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_principal
from app.core.security import AuthenticatedPrincipal, require_workspace_membership, set_workspace_rls_context
from app.database.connection import get_db
from app.models.enums import ApprovalStatus, WorkspaceRole
from app.models.runtime import ApprovalEvent, ApprovalRequest, SecurityDecision
from app.repositories.workspace_repo import get_workspace_record, paginate_query
from app.schemas.common import ApiMeta, ApiResponse
from app.schemas.resources import PaginatedData
from app.services.approval_workflow import (
    APPROVAL_EVENT_TYPES,
    add_comment,
    approve_request,
    cancel_request,
    create_approval_request_from_decision,
    expire_if_overdue,
    expire_request,
    reject_request,
    verify_approval_binding_integrity,
)

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/approvals", tags=["approvals"])

REQUEST_ROLES = (WorkspaceRole.OWNER, WorkspaceRole.ADMIN, WorkspaceRole.DEVELOPER)
COMMENT_ROLES = (
    WorkspaceRole.OWNER,
    WorkspaceRole.ADMIN,
    WorkspaceRole.DEVELOPER,
    WorkspaceRole.REVIEWER,
)
ADMIN_ROLES = (WorkspaceRole.OWNER, WorkspaceRole.ADMIN)


class ApprovalCreatePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision_id: uuid.UUID
    expires_in_minutes: int = Field(default=60, ge=1, le=43200)
    note: str | None = Field(default=None, max_length=1000)
    idempotency_key: str | None = Field(default=None, min_length=4, max_length=128)
    require_separation_of_duties: bool = True


class ApprovePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str | None = Field(default=None, max_length=1000)


class RejectPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=3, max_length=1000)


class CancelPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, max_length=1000)


class CommentPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    comment: str = Field(min_length=2, max_length=2000)


class ApprovalEventOut(BaseModel):
    id: uuid.UUID
    actor_user_id: uuid.UUID | None = None
    event_type: str
    from_status: str | None = None
    to_status: str | None = None
    note: str
    details: dict[str, Any]
    created_at: str

    @classmethod
    def from_orm_item(cls, e: ApprovalEvent) -> "ApprovalEventOut":
        return cls(
            id=e.id,
            actor_user_id=e.actor_user_id,
            event_type=e.event_type,
            from_status=e.from_status,
            to_status=e.to_status,
            note=e.note,
            details=e.details_json or {},
            created_at=e.created_at.isoformat(),
        )


class ApprovalOut(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    decision_id: uuid.UUID
    proposal_id: uuid.UUID | None = None
    contract_version_id: uuid.UUID | None = None
    verification_id: uuid.UUID | None = None
    simulation_run_id: uuid.UUID | None = None
    requested_by_user_id: uuid.UUID | None = None
    resolved_by_user_id: uuid.UUID | None = None
    policy_version_snapshot: str | None = None
    action_type: str | None = None
    target_resource: str | None = None
    requested_parameters: dict[str, Any]
    evidence_summary: dict[str, Any]
    binding_sha256: str | None = None
    binding_verified: bool | None = None
    binding_message: str | None = None
    require_separation_of_duties: bool
    min_approvers: int
    approvals_count: int | None = None  # only set when events are loaded
    required_roles: list[str]
    idempotency_key: str | None = None
    status: str
    resolution_note: str | None = None
    expires_at: str | None = None
    resolved_at: str | None = None
    created_at: str
    replayed: bool = False
    executed: Literal[False] = False
    notification_delivery: Literal["in_app_only"] = "in_app_only"
    events: list[ApprovalEventOut] = Field(default_factory=list)

    @classmethod
    def from_orm_item(
        cls,
        a: ApprovalRequest,
        *,
        replayed: bool = False,
        binding_verified: bool | None = None,
        binding_message: str | None = None,
        events: list[ApprovalEvent] | None = None,
    ) -> "ApprovalOut":
        return cls(
            id=a.id,
            workspace_id=a.workspace_id,
            decision_id=a.decision_id,
            proposal_id=a.proposal_id,
            contract_version_id=a.contract_version_id,
            verification_id=a.verification_id,
            simulation_run_id=a.simulation_run_id,
            requested_by_user_id=a.requested_by_user_id,
            resolved_by_user_id=a.resolved_by_user_id,
            policy_version_snapshot=a.policy_version_snapshot,
            action_type=a.action_type,
            target_resource=a.target_resource,
            requested_parameters=a.requested_parameters_json or {},
            evidence_summary=a.evidence_summary_json or {},
            binding_sha256=a.binding_sha256,
            binding_verified=binding_verified,
            binding_message=binding_message,
            require_separation_of_duties=a.require_separation_of_duties,
            min_approvers=a.min_approvers,
            approvals_count=(
                len({e.actor_user_id for e in events if e.event_type in APPROVAL_EVENT_TYPES and e.actor_user_id})
                if events is not None
                else None
            ),
            required_roles=a.required_roles_json or [],
            idempotency_key=a.idempotency_key,
            status=a.status.value,
            resolution_note=a.resolution_note,
            expires_at=a.expires_at.isoformat() if a.expires_at else None,
            resolved_at=a.resolved_at.isoformat() if a.resolved_at else None,
            created_at=a.created_at.isoformat(),
            replayed=replayed,
            executed=False,
            notification_delivery="in_app_only",
            events=[ApprovalEventOut.from_orm_item(e) for e in (events or [])],
        )


def _meta(request: Request) -> ApiMeta:
    return ApiMeta(request_id=getattr(request.state, "request_id", None))


def _load_events(db: Session, workspace_id: uuid.UUID, approval_id: uuid.UUID) -> list[ApprovalEvent]:
    set_workspace_rls_context(db, workspace_id)
    return (
        db.query(ApprovalEvent)
        .filter(
            ApprovalEvent.workspace_id == workspace_id,
            ApprovalEvent.approval_request_id == approval_id,
        )
        .order_by(ApprovalEvent.created_at.asc(), ApprovalEvent.id.asc())
        .all()
    )


@router.post("", response_model=ApiResponse[ApprovalOut], status_code=status.HTTP_201_CREATED)
def create_approval(
    workspace_id: uuid.UUID,
    payload: ApprovalCreatePayload,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[ApprovalOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=REQUEST_ROLES)
    decision = get_workspace_record(db, SecurityDecision, workspace_id, payload.decision_id)
    if decision is None:
        raise HTTPException(status_code=404, detail="Policy decision not found in this workspace.")

    approval, replayed = create_approval_request_from_decision(
        db,
        workspace_id=workspace_id,
        decision=decision,
        requester_user_id=principal.user_id,
        expires_in_minutes=payload.expires_in_minutes,
        note=payload.note,
        idempotency_key=payload.idempotency_key,
        require_separation_of_duties=payload.require_separation_of_duties,
    )
    set_workspace_rls_context(db, workspace_id)
    ok_b, msg_b = verify_approval_binding_integrity(db, workspace_id=workspace_id, approval=approval)
    events = _load_events(db, workspace_id, approval.id)
    return ApiResponse(
        data=ApprovalOut.from_orm_item(
            approval, replayed=replayed, binding_verified=ok_b, binding_message=msg_b, events=events
        ),
        meta=_meta(request),
    )


@router.get("", response_model=ApiResponse[PaginatedData[ApprovalOut]])
def list_approvals(
    workspace_id: uuid.UUID,
    request: Request,
    approval_status: ApprovalStatus | None = Query(default=None, alias="status"),
    decision_id: uuid.UUID | None = Query(default=None),
    proposal_id: uuid.UUID | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[PaginatedData[ApprovalOut]]:
    require_workspace_membership(db, principal, workspace_id)
    q = db.query(ApprovalRequest).filter(ApprovalRequest.workspace_id == workspace_id)
    if approval_status is not None:
        q = q.filter(ApprovalRequest.status == approval_status)
    if decision_id is not None:
        q = q.filter(ApprovalRequest.decision_id == decision_id)
    if proposal_id is not None:
        q = q.filter(ApprovalRequest.proposal_id == proposal_id)

    items, total = paginate_query(
        q, page=page, page_size=page_size, order_by_col=ApprovalRequest.created_at
    )
    for i in items:
        set_workspace_rls_context(db, workspace_id)
        expire_if_overdue(db, i)
    return ApiResponse(
        data=PaginatedData(
            items=[ApprovalOut.from_orm_item(i) for i in items],
            total=total,
            page=page,
            page_size=page_size,
        ),
        meta=_meta(request),
    )


@router.get("/{approval_id}", response_model=ApiResponse[ApprovalOut])
def get_approval(
    workspace_id: uuid.UUID,
    approval_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[ApprovalOut]:
    require_workspace_membership(db, principal, workspace_id)
    approval = get_workspace_record(db, ApprovalRequest, workspace_id, approval_id)
    if approval is None:
        raise HTTPException(status_code=404, detail="Approval request not found.")
    expire_if_overdue(db, approval)
    set_workspace_rls_context(db, workspace_id)
    ok_b, msg_b = verify_approval_binding_integrity(db, workspace_id=workspace_id, approval=approval)
    events = _load_events(db, workspace_id, approval.id)
    return ApiResponse(
        data=ApprovalOut.from_orm_item(
            approval, binding_verified=ok_b, binding_message=msg_b, events=events
        ),
        meta=_meta(request),
    )


@router.post("/{approval_id}/approve", response_model=ApiResponse[ApprovalOut])
def approve(
    workspace_id: uuid.UUID,
    approval_id: uuid.UUID,
    payload: ApprovePayload,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[ApprovalOut]:
    member = require_workspace_membership(db, principal, workspace_id)
    approval = get_workspace_record(db, ApprovalRequest, workspace_id, approval_id)
    if approval is None:
        raise HTTPException(status_code=404, detail="Approval request not found.")
    updated = approve_request(
        db,
        workspace_id=workspace_id,
        approval=approval,
        actor_user_id=principal.user_id,
        actor_role=member.role.value,
        note=payload.note,
    )
    events = _load_events(db, workspace_id, updated.id)
    return ApiResponse(
        data=ApprovalOut.from_orm_item(
            updated, binding_verified=True, binding_message="Immutable binding verified.", events=events
        ),
        meta=_meta(request),
    )


@router.post("/{approval_id}/reject", response_model=ApiResponse[ApprovalOut])
def reject(
    workspace_id: uuid.UUID,
    approval_id: uuid.UUID,
    payload: RejectPayload,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[ApprovalOut]:
    member = require_workspace_membership(db, principal, workspace_id)
    approval = get_workspace_record(db, ApprovalRequest, workspace_id, approval_id)
    if approval is None:
        raise HTTPException(status_code=404, detail="Approval request not found.")
    updated = reject_request(
        db,
        approval=approval,
        actor_user_id=principal.user_id,
        actor_role=member.role.value,
        reason=payload.reason,
    )
    events = _load_events(db, workspace_id, updated.id)
    return ApiResponse(data=ApprovalOut.from_orm_item(updated, events=events), meta=_meta(request))


@router.post("/{approval_id}/cancel", response_model=ApiResponse[ApprovalOut])
def cancel(
    workspace_id: uuid.UUID,
    approval_id: uuid.UUID,
    payload: CancelPayload,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[ApprovalOut]:
    member = require_workspace_membership(db, principal, workspace_id)
    approval = get_workspace_record(db, ApprovalRequest, workspace_id, approval_id)
    if approval is None:
        raise HTTPException(status_code=404, detail="Approval request not found.")
    updated = cancel_request(
        db,
        approval=approval,
        actor_user_id=principal.user_id,
        actor_role=member.role.value,
        reason=payload.reason,
    )
    events = _load_events(db, workspace_id, updated.id)
    return ApiResponse(data=ApprovalOut.from_orm_item(updated, events=events), meta=_meta(request))


@router.post("/{approval_id}/expire", response_model=ApiResponse[ApprovalOut])
def expire(
    workspace_id: uuid.UUID,
    approval_id: uuid.UUID,
    payload: CancelPayload,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[ApprovalOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=ADMIN_ROLES)
    approval = get_workspace_record(db, ApprovalRequest, workspace_id, approval_id)
    if approval is None:
        raise HTTPException(status_code=404, detail="Approval request not found.")
    updated = expire_request(
        db,
        approval=approval,
        actor_user_id=principal.user_id,
        reason=payload.reason,
    )
    events = _load_events(db, workspace_id, updated.id)
    return ApiResponse(data=ApprovalOut.from_orm_item(updated, events=events), meta=_meta(request))


@router.post("/{approval_id}/comments", response_model=ApiResponse[ApprovalEventOut])
def comment(
    workspace_id: uuid.UUID,
    approval_id: uuid.UUID,
    payload: CommentPayload,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[ApprovalEventOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=COMMENT_ROLES)
    approval = get_workspace_record(db, ApprovalRequest, workspace_id, approval_id)
    if approval is None:
        raise HTTPException(status_code=404, detail="Approval request not found.")
    ev = add_comment(
        db,
        approval=approval,
        actor_user_id=principal.user_id,
        comment=payload.comment,
    )
    return ApiResponse(data=ApprovalEventOut.from_orm_item(ev), meta=_meta(request))


@router.get("/{approval_id}/history", response_model=ApiResponse[list[ApprovalEventOut]])
def get_history(
    workspace_id: uuid.UUID,
    approval_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[list[ApprovalEventOut]]:
    require_workspace_membership(db, principal, workspace_id)
    approval = get_workspace_record(db, ApprovalRequest, workspace_id, approval_id)
    if approval is None:
        raise HTTPException(status_code=404, detail="Approval request not found.")
    events = _load_events(db, workspace_id, approval.id)
    return ApiResponse(
        data=[ApprovalEventOut.from_orm_item(e) for e in events],
        meta=_meta(request),
    )
