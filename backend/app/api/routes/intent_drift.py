"""Phase 14 workspace-scoped Intent Drift Detection API routes."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_principal
from app.core.security import AuthenticatedPrincipal, require_workspace_membership
from app.database.connection import get_db
from app.models.enums import WorkspaceRole
from app.models.governance import Agent, IntentContract, Repository
from app.models.runtime import ActionProposal, IntentDriftAssessment
from app.repositories.workspace_repo import (
    assert_belongs_to_workspace,
    get_workspace_record,
    paginate_query,
)
from app.schemas.common import ApiMeta, ApiResponse
from app.schemas.resources import PaginatedData
from app.services.intent_drift import SIGNAL_TAXONOMY, assess_intent_drift

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/intent-drift", tags=["intent-drift"])

WRITE_ROLES = (WorkspaceRole.OWNER, WorkspaceRole.ADMIN, WorkspaceRole.DEVELOPER)


class SequenceAssessRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_id: uuid.UUID | None = None
    repository_id: uuid.UUID | None = None
    contract_id: uuid.UUID | None = None
    proposal_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)
    limit: int = Field(default=25, ge=1, le=100)


class DriftAssessmentOut(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    scope: str
    agent_id: uuid.UUID | None = None
    proposal_id: uuid.UUID | None = None
    repository_id: uuid.UUID | None = None
    contract_id: uuid.UUID | None = None
    contract_version_id: uuid.UUID | None = None
    verification_id: uuid.UUID | None = None
    decision_id: uuid.UUID | None = None
    assessment_version: int
    drift_detected: bool
    severity: str
    baseline_status: str
    baseline_task_ref: str | None = None
    baseline_contract_version: int | None = None
    sequence_count: int
    proposal_ids: list[str]
    observed_facts: list[str]
    heuristic_indicators: list[str]
    signals: list[dict[str, Any]]
    evidence_refs: list[str]
    explanation: str
    assessment_hash: str
    assessed_at: str
    actions_modified: Literal[False] = False
    is_prompt_injection_verdict: Literal[False] = False

    @classmethod
    def from_orm_item(cls, r: IntentDriftAssessment) -> "DriftAssessmentOut":
        return cls(
            id=r.id,
            workspace_id=r.workspace_id,
            scope=r.scope,
            agent_id=r.agent_id,
            proposal_id=r.proposal_id,
            repository_id=r.repository_id,
            contract_id=r.contract_id,
            contract_version_id=r.contract_version_id,
            verification_id=r.verification_id,
            decision_id=r.decision_id,
            assessment_version=r.assessment_version,
            drift_detected=r.drift_detected,
            severity=r.severity,
            baseline_status=r.baseline_status,
            baseline_task_ref=r.baseline_task_ref,
            baseline_contract_version=r.baseline_contract_version,
            sequence_count=r.sequence_count,
            proposal_ids=r.proposal_ids_json or [],
            observed_facts=r.observed_facts_json or [],
            heuristic_indicators=r.heuristic_indicators_json or [],
            signals=r.signals_json or [],
            evidence_refs=r.evidence_refs_json or [],
            explanation=r.explanation,
            assessment_hash=r.assessment_hash,
            assessed_at=r.assessed_at.isoformat(),
            actions_modified=False,
            is_prompt_injection_verdict=False,
        )


def _meta(request: Request) -> ApiMeta:
    return ApiMeta(request_id=getattr(request.state, "request_id", None))


@router.get("/signal-types", response_model=ApiResponse[list[dict[str, str]]])
def list_signal_types(
    workspace_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[list[dict[str, str]]]:
    require_workspace_membership(db, principal, workspace_id)
    return ApiResponse(data=SIGNAL_TAXONOMY, meta=_meta(request))


@router.post(
    "/assess/proposals/{proposal_id}",
    response_model=ApiResponse[DriftAssessmentOut],
    status_code=status.HTTP_201_CREATED,
)
def assess_single_proposal(
    workspace_id: uuid.UUID,
    proposal_id: uuid.UUID,
    request: Request,
    contract_id: uuid.UUID | None = Query(default=None),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[DriftAssessmentOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=WRITE_ROLES)
    proposal = get_workspace_record(db, ActionProposal, workspace_id, proposal_id)
    if proposal is None:
        raise HTTPException(status_code=404, detail="Action proposal not found.")
    if contract_id is not None:
        assert_belongs_to_workspace(db, IntentContract, workspace_id, contract_id, label="contract")

    record = assess_intent_drift(
        db,
        workspace_id=workspace_id,
        scope="proposal",
        proposals=[proposal],
        explicit_contract_id=contract_id,
    )
    return ApiResponse(data=DriftAssessmentOut.from_orm_item(record), meta=_meta(request))


@router.post(
    "/assess/sequence",
    response_model=ApiResponse[DriftAssessmentOut],
    status_code=status.HTTP_201_CREATED,
)
def assess_proposal_sequence(
    workspace_id: uuid.UUID,
    payload: SequenceAssessRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[DriftAssessmentOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=WRITE_ROLES)
    assert_belongs_to_workspace(db, Agent, workspace_id, payload.agent_id, label="agent")
    assert_belongs_to_workspace(db, Repository, workspace_id, payload.repository_id, label="repository")
    assert_belongs_to_workspace(db, IntentContract, workspace_id, payload.contract_id, label="contract")

    q = db.query(ActionProposal).filter(ActionProposal.workspace_id == workspace_id)
    if payload.proposal_ids:
        proposals = q.filter(ActionProposal.id.in_(payload.proposal_ids)).all()
        if len(proposals) != len(set(payload.proposal_ids)):
            raise HTTPException(
                status_code=404,
                detail="One or more proposals were not found in this workspace.",
            )
    else:
        if payload.agent_id is not None:
            q = q.filter(ActionProposal.agent_id == payload.agent_id)
        if payload.repository_id is not None:
            q = q.filter(ActionProposal.repository_id == payload.repository_id)
        proposals = (
            q.order_by(ActionProposal.created_at.desc(), ActionProposal.id.desc())
            .limit(payload.limit)
            .all()
        )
        proposals.reverse()

    if not proposals:
        raise HTTPException(
            status_code=404,
            detail="No matching proposals found to assess in this workspace.",
        )

    record = assess_intent_drift(
        db,
        workspace_id=workspace_id,
        scope="sequence",
        proposals=proposals,
        explicit_contract_id=payload.contract_id,
    )
    return ApiResponse(data=DriftAssessmentOut.from_orm_item(record), meta=_meta(request))


@router.get("/assessments", response_model=ApiResponse[PaginatedData[DriftAssessmentOut]])
def list_assessments(
    workspace_id: uuid.UUID,
    request: Request,
    scope: Literal["proposal", "sequence"] | None = Query(default=None),
    severity: str | None = Query(default=None),
    drift_detected: bool | None = Query(default=None),
    baseline_status: Literal["present", "partial", "missing"] | None = Query(default=None),
    agent_id: uuid.UUID | None = Query(default=None),
    proposal_id: uuid.UUID | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[PaginatedData[DriftAssessmentOut]]:
    require_workspace_membership(db, principal, workspace_id)
    q = db.query(IntentDriftAssessment).filter(IntentDriftAssessment.workspace_id == workspace_id)
    if scope is not None:
        q = q.filter(IntentDriftAssessment.scope == scope)
    if severity is not None:
        q = q.filter(IntentDriftAssessment.severity == severity)
    if drift_detected is not None:
        q = q.filter(IntentDriftAssessment.drift_detected == drift_detected)
    if baseline_status is not None:
        q = q.filter(IntentDriftAssessment.baseline_status == baseline_status)
    if agent_id is not None:
        q = q.filter(IntentDriftAssessment.agent_id == agent_id)
    if proposal_id is not None:
        q = q.filter(IntentDriftAssessment.proposal_id == proposal_id)

    items, total = paginate_query(
        q, page=page, page_size=page_size, order_by_col=IntentDriftAssessment.assessed_at
    )
    return ApiResponse(
        data=PaginatedData(
            items=[DriftAssessmentOut.from_orm_item(i) for i in items],
            total=total,
            page=page,
            page_size=page_size,
        ),
        meta=_meta(request),
    )


@router.get("/assessments/{assessment_id}", response_model=ApiResponse[DriftAssessmentOut])
def get_assessment(
    workspace_id: uuid.UUID,
    assessment_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[DriftAssessmentOut]:
    require_workspace_membership(db, principal, workspace_id)
    record = get_workspace_record(db, IntentDriftAssessment, workspace_id, assessment_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Drift assessment not found.")
    return ApiResponse(data=DriftAssessmentOut.from_orm_item(record), meta=_meta(request))


@router.get("/timeline", response_model=ApiResponse[list[DriftAssessmentOut]])
def get_drift_timeline(
    workspace_id: uuid.UUID,
    request: Request,
    agent_id: uuid.UUID | None = Query(default=None),
    scope: Literal["proposal", "sequence"] | None = Query(default=None),
    severity: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[list[DriftAssessmentOut]]:
    require_workspace_membership(db, principal, workspace_id)
    q = db.query(IntentDriftAssessment).filter(IntentDriftAssessment.workspace_id == workspace_id)
    if agent_id is not None:
        q = q.filter(IntentDriftAssessment.agent_id == agent_id)
    if scope is not None:
        q = q.filter(IntentDriftAssessment.scope == scope)
    if severity is not None:
        q = q.filter(IntentDriftAssessment.severity == severity)
    rows = (
        q.order_by(IntentDriftAssessment.assessed_at.asc(), IntentDriftAssessment.id.asc())
        .limit(limit)
        .all()
    )
    return ApiResponse(
        data=[DriftAssessmentOut.from_orm_item(r) for r in rows],
        meta=_meta(request),
    )
