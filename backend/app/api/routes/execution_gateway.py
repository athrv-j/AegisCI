"""Phase 15 workspace-scoped Controlled Execution Gateway API routes."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_principal
from app.core.config import get_settings
from app.core.security import AuthenticatedPrincipal, require_workspace_membership, set_workspace_rls_context
from app.database.connection import get_db
from app.models.enums import WorkspaceRole
from app.models.runtime import ActionProposal, ExecutionAttempt, ExecutionEvent
from app.repositories.workspace_repo import get_workspace_record, paginate_query
from app.schemas.common import ApiMeta, ApiResponse
from app.schemas.resources import PaginatedData
from app.services.execution_gateway import (
    ALTERNATE_EXECUTION_PATH_NOTES,
    EXECUTOR_REGISTRY,
    EXECUTION_STATES,
    execute_proposal_through_gateway,
)

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/executions", tags=["execution-gateway"])

DRY_RUN_ROLES = (WorkspaceRole.OWNER, WorkspaceRole.ADMIN, WorkspaceRole.DEVELOPER)
LIVE_EXEC_ROLES = (WorkspaceRole.OWNER, WorkspaceRole.ADMIN)


class ExecutionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idempotency_key: str = Field(min_length=4, max_length=128)
    executor_name: str = Field(default="sandbox_echo", max_length=80)
    timeout_seconds: int | None = Field(default=None, ge=1, le=60)
    max_retries: int | None = Field(default=None, ge=0, le=3)


class ExecutionEventOut(BaseModel):
    id: uuid.UUID
    from_state: str | None = None
    to_state: str
    reason: str
    details: dict[str, Any]
    created_at: str

    @classmethod
    def from_orm_item(cls, e: ExecutionEvent) -> "ExecutionEventOut":
        return cls(
            id=e.id,
            from_state=e.from_state,
            to_state=e.to_state,
            reason=e.reason,
            details=e.details_json or {},
            created_at=e.created_at.isoformat(),
        )


class ExecutionAttemptOut(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    proposal_id: uuid.UUID
    agent_id: uuid.UUID | None = None
    repository_id: uuid.UUID | None = None
    contract_version_id: uuid.UUID | None = None
    verification_id: uuid.UUID | None = None
    decision_id: uuid.UUID | None = None
    simulation_run_id: uuid.UUID | None = None
    approval_request_id: uuid.UUID | None = None
    mode: str
    state: str
    idempotency_key: str
    executor_name: str
    action_type: str
    target_resource: str | None = None
    gate_checks: list[dict[str, Any]]
    timeout_seconds: int
    max_retries: int
    attempts_count: int
    executor_confirmed: bool
    outcome_summary: str | None = None
    error_code: str | None = None
    error_detail: str | None = None
    result: dict[str, Any]
    started_at: str | None = None
    completed_at: str | None = None
    created_at: str
    replayed: bool = False
    events: list[ExecutionEventOut] = Field(default_factory=list)

    @classmethod
    def from_orm_item(
        cls,
        a: ExecutionAttempt,
        *,
        replayed: bool = False,
        events: list[ExecutionEvent] | None = None,
    ) -> "ExecutionAttemptOut":
        return cls(
            id=a.id,
            workspace_id=a.workspace_id,
            proposal_id=a.proposal_id,
            agent_id=a.agent_id,
            repository_id=a.repository_id,
            contract_version_id=a.contract_version_id,
            verification_id=a.verification_id,
            decision_id=a.decision_id,
            simulation_run_id=a.simulation_run_id,
            approval_request_id=a.approval_request_id,
            mode=a.mode,
            state=a.state,
            idempotency_key=a.idempotency_key,
            executor_name=a.executor_name,
            action_type=a.action_type,
            target_resource=a.target_resource,
            gate_checks=a.gate_checks_json or [],
            timeout_seconds=a.timeout_seconds,
            max_retries=a.max_retries,
            attempts_count=a.attempts_count,
            executor_confirmed=a.executor_confirmed,
            outcome_summary=a.outcome_summary,
            error_code=a.error_code,
            error_detail=a.error_detail,
            result=a.result_json or {},
            started_at=a.started_at.isoformat() if a.started_at else None,
            completed_at=a.completed_at.isoformat() if a.completed_at else None,
            created_at=a.created_at.isoformat(),
            replayed=replayed,
            events=[ExecutionEventOut.from_orm_item(e) for e in (events or [])],
        )


def _meta(request: Request) -> ApiMeta:
    return ApiMeta(request_id=getattr(request.state, "request_id", None))


def _load_events(db: Session, workspace_id: uuid.UUID, attempt_id: uuid.UUID) -> list[ExecutionEvent]:
    set_workspace_rls_context(db, workspace_id)
    return (
        db.query(ExecutionEvent)
        .filter(
            ExecutionEvent.workspace_id == workspace_id,
            ExecutionEvent.attempt_id == attempt_id,
        )
        .order_by(ExecutionEvent.created_at.asc(), ExecutionEvent.id.asc())
        .all()
    )


@router.get("/status", response_model=ApiResponse[dict])
def get_gateway_status(
    workspace_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[dict]:
    require_workspace_membership(db, principal, workspace_id)
    cfg = get_settings()
    return ApiResponse(
        data={
            "execution_enabled": cfg.execution_enabled,
            "default_mode": "dry_run",
            "github_writes_enabled": False,
            "allowed_actions": sorted(cfg.execution_allowed_action_set),
            "allowed_targets": cfg.execution_allowed_target_list,
            "max_timeout_seconds": cfg.execution_max_timeout_seconds,
            "max_retries": cfg.execution_max_retries,
            "decision_max_age_seconds": cfg.execution_decision_max_age_seconds,
            "registered_executors": [
                {"name": ex.name, "dry_run_only": ex.is_dry_run_only}
                for ex in EXECUTOR_REGISTRY.values()
            ],
            "states": list(EXECUTION_STATES),
            "alternate_path_notes": ALTERNATE_EXECUTION_PATH_NOTES,
        },
        meta=_meta(request),
    )


@router.post(
    "/dry-run/proposals/{proposal_id}",
    response_model=ApiResponse[ExecutionAttemptOut],
    status_code=status.HTTP_201_CREATED,
)
def dry_run_proposal(
    workspace_id: uuid.UUID,
    proposal_id: uuid.UUID,
    payload: ExecutionRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[ExecutionAttemptOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=DRY_RUN_ROLES)
    proposal = get_workspace_record(db, ActionProposal, workspace_id, proposal_id)
    if proposal is None:
        raise HTTPException(status_code=404, detail="Action proposal not found.")

    attempt, replayed = execute_proposal_through_gateway(
        db,
        workspace_id=workspace_id,
        proposal=proposal,
        requested_by_user_id=principal.user_id,
        mode="dry_run",
        idempotency_key=payload.idempotency_key,
        executor_name="dry_run_noop",
        timeout_seconds=payload.timeout_seconds,
        max_retries=0,
    )
    events = _load_events(db, workspace_id, attempt.id)
    return ApiResponse(
        data=ExecutionAttemptOut.from_orm_item(attempt, replayed=replayed, events=events),
        meta=_meta(request),
    )


@router.post(
    "/execute/proposals/{proposal_id}",
    response_model=ApiResponse[ExecutionAttemptOut],
    status_code=status.HTTP_201_CREATED,
)
def execute_proposal_live(
    workspace_id: uuid.UUID,
    proposal_id: uuid.UUID,
    payload: ExecutionRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[ExecutionAttemptOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=LIVE_EXEC_ROLES)
    cfg = get_settings()
    if not cfg.execution_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Controlled live execution is disabled by default (EXECUTION_ENABLED=false).",
        )
    proposal = get_workspace_record(db, ActionProposal, workspace_id, proposal_id)
    if proposal is None:
        raise HTTPException(status_code=404, detail="Action proposal not found.")

    attempt, replayed = execute_proposal_through_gateway(
        db,
        workspace_id=workspace_id,
        proposal=proposal,
        requested_by_user_id=principal.user_id,
        mode="live",
        idempotency_key=payload.idempotency_key,
        executor_name=payload.executor_name,
        timeout_seconds=payload.timeout_seconds,
        max_retries=payload.max_retries,
        settings=cfg,
    )
    events = _load_events(db, workspace_id, attempt.id)
    return ApiResponse(
        data=ExecutionAttemptOut.from_orm_item(attempt, replayed=replayed, events=events),
        meta=_meta(request),
    )


@router.get("/attempts", response_model=ApiResponse[PaginatedData[ExecutionAttemptOut]])
def list_attempts(
    workspace_id: uuid.UUID,
    request: Request,
    state: str | None = Query(default=None),
    mode: Literal["dry_run", "live"] | None = Query(default=None),
    proposal_id: uuid.UUID | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[PaginatedData[ExecutionAttemptOut]]:
    require_workspace_membership(db, principal, workspace_id)
    q = db.query(ExecutionAttempt).filter(ExecutionAttempt.workspace_id == workspace_id)
    if state is not None:
        q = q.filter(ExecutionAttempt.state == state)
    if mode is not None:
        q = q.filter(ExecutionAttempt.mode == mode)
    if proposal_id is not None:
        q = q.filter(ExecutionAttempt.proposal_id == proposal_id)

    items, total = paginate_query(
        q, page=page, page_size=page_size, order_by_col=ExecutionAttempt.created_at
    )
    return ApiResponse(
        data=PaginatedData(
            items=[ExecutionAttemptOut.from_orm_item(i) for i in items],
            total=total,
            page=page,
            page_size=page_size,
        ),
        meta=_meta(request),
    )


@router.get("/attempts/{attempt_id}", response_model=ApiResponse[ExecutionAttemptOut])
def get_attempt(
    workspace_id: uuid.UUID,
    attempt_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[ExecutionAttemptOut]:
    require_workspace_membership(db, principal, workspace_id)
    attempt = get_workspace_record(db, ExecutionAttempt, workspace_id, attempt_id)
    if attempt is None:
        raise HTTPException(status_code=404, detail="Execution attempt not found.")
    events = _load_events(db, workspace_id, attempt.id)
    return ApiResponse(
        data=ExecutionAttemptOut.from_orm_item(attempt, events=events),
        meta=_meta(request),
    )


@router.get("/attempts/{attempt_id}/timeline", response_model=ApiResponse[list[ExecutionEventOut]])
def get_attempt_timeline(
    workspace_id: uuid.UUID,
    attempt_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[list[ExecutionEventOut]]:
    require_workspace_membership(db, principal, workspace_id)
    attempt = get_workspace_record(db, ExecutionAttempt, workspace_id, attempt_id)
    if attempt is None:
        raise HTTPException(status_code=404, detail="Execution attempt not found.")
    events = _load_events(db, workspace_id, attempt.id)
    return ApiResponse(
        data=[ExecutionEventOut.from_orm_item(e) for e in events],
        meta=_meta(request),
    )
