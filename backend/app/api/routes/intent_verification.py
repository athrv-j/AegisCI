"""Phase 11 workspace-scoped Intent Verification API routes."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_principal
from app.core.security import AuthenticatedPrincipal, require_workspace_membership
from app.database.connection import get_db
from app.models.enums import IntentVerificationOutcome, WorkspaceRole
from app.models.runtime import ActionProposal, IntentVerification
from app.repositories.workspace_repo import get_workspace_record, paginate_query
from app.schemas.common import ApiMeta, ApiResponse
from app.schemas.resources import PaginatedData
from app.services.intent_verification import verify_proposal_intent

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/verifications", tags=["intent-verification"])

WRITE_ROLES = (WorkspaceRole.OWNER, WorkspaceRole.ADMIN, WorkspaceRole.DEVELOPER)


class IntentVerificationOut(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    proposal_id: uuid.UUID
    contract_version_id: uuid.UUID | None = None
    outcome: IntentVerificationOutcome
    contract_compatibility: str
    task_intent_compatibility: str
    provenance_completeness: str
    uncertainty: str
    explanation: str
    checks: list[dict]
    failed_checks: list[str]
    evidence_refs: list[str]
    advisory_semantic: dict
    executed: bool = False
    verified_at: str

    @classmethod
    def from_orm_item(cls, r: IntentVerification) -> "IntentVerificationOut":
        return cls(
            id=r.id,
            workspace_id=r.workspace_id,
            proposal_id=r.proposal_id,
            contract_version_id=r.contract_version_id,
            outcome=r.outcome,
            contract_compatibility=r.contract_compatibility,
            task_intent_compatibility=r.task_intent_compatibility,
            provenance_completeness=r.provenance_completeness,
            uncertainty=r.uncertainty,
            explanation=r.explanation,
            checks=r.checks_json or [],
            failed_checks=r.failed_checks_json or [],
            evidence_refs=r.evidence_refs_json or [],
            advisory_semantic=r.advisory_json or {},
            executed=False,
            verified_at=r.created_at.isoformat(),
        )


def _meta(request: Request) -> ApiMeta:
    return ApiMeta(request_id=getattr(request.state, "request_id", None))


@router.post(
    "/proposals/{proposal_id}",
    response_model=ApiResponse[IntentVerificationOut],
    status_code=status.HTTP_201_CREATED,
    summary="Run deterministic Intent Verification for a proposal (never executes)",
)
def run_verification(
    workspace_id: uuid.UUID,
    proposal_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[IntentVerificationOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=WRITE_ROLES)
    proposal = get_workspace_record(db, ActionProposal, workspace_id, proposal_id)
    if proposal is None:
        raise HTTPException(status_code=404, detail="Action proposal not found.")
    rec = verify_proposal_intent(db, workspace_id=workspace_id, proposal=proposal)
    return ApiResponse(data=IntentVerificationOut.from_orm_item(rec), meta=_meta(request))


@router.get("", response_model=ApiResponse[PaginatedData[IntentVerificationOut]])
def list_verifications(
    workspace_id: uuid.UUID,
    request: Request,
    outcome: IntentVerificationOutcome | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[PaginatedData[IntentVerificationOut]]:
    require_workspace_membership(db, principal, workspace_id)
    q = db.query(IntentVerification).filter(IntentVerification.workspace_id == workspace_id)
    if outcome is not None:
        q = q.filter(IntentVerification.outcome == outcome)
    items, total = paginate_query(
        q, page=page, page_size=page_size, order_by_col=IntentVerification.created_at
    )
    return ApiResponse(
        data=PaginatedData(
            items=[IntentVerificationOut.from_orm_item(i) for i in items],
            total=total,
            page=page,
            page_size=page_size,
        ),
        meta=_meta(request),
    )


@router.get("/proposals/{proposal_id}", response_model=ApiResponse[list[IntentVerificationOut]])
def get_proposal_verifications(
    workspace_id: uuid.UUID,
    proposal_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[list[IntentVerificationOut]]:
    require_workspace_membership(db, principal, workspace_id)
    rows = (
        db.query(IntentVerification)
        .filter(
            IntentVerification.workspace_id == workspace_id,
            IntentVerification.proposal_id == proposal_id,
        )
        .order_by(IntentVerification.created_at.desc())
        .all()
    )
    return ApiResponse(
        data=[IntentVerificationOut.from_orm_item(r) for r in rows],
        meta=_meta(request),
    )


@router.get("/{verification_id}", response_model=ApiResponse[IntentVerificationOut])
def get_verification(
    workspace_id: uuid.UUID,
    verification_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[IntentVerificationOut]:
    require_workspace_membership(db, principal, workspace_id)
    rec = get_workspace_record(db, IntentVerification, workspace_id, verification_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="Intent verification record not found.")
    return ApiResponse(data=IntentVerificationOut.from_orm_item(rec), meta=_meta(request))
