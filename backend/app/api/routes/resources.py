"""Phase 7 workspace-scoped CRUD routes for all core domain entities.

Security decisions and audit receipts are intentionally read-only.
Every endpoint enforces workspace membership, RBAC roles, and PostgreSQL RLS.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_principal
from app.core.security import AuthenticatedPrincipal, require_workspace_membership
from app.database.connection import get_db
from app.models.enums import ApprovalStatus, PolicyAction, ProposalStatus, VerdictType, WorkspaceRole
from app.models.governance import Agent, ContractVersion, PolicyRule, Repository
from app.models.runtime import (
    ActionProposal,
    ApprovalRequest,
    AuditReceipt,
    IntegrationConnection,
    ProvenanceRecord,
    SecurityDecision,
)
from app.repositories.workspace_repo import (
    assert_belongs_to_workspace,
    get_workspace_record,
    paginate_query,
)
from app.schemas.common import ApiMeta, ApiResponse
from app.schemas.resources import (
    ActionProposalCreate,
    ActionProposalOut,
    AgentCreate,
    AgentOut,
    AgentUpdate,
    ApprovalRequestCreate,
    ApprovalRequestOut,
    ApprovalRequestUpdate,
    AuditReceiptOut,
    IntegrationCreate,
    IntegrationOut,
    IntegrationUpdate,
    PaginatedData,
    PolicyRuleCreate,
    PolicyRuleOut,
    PolicyRuleUpdate,
    ProvenanceRecordCreate,
    ProvenanceRecordOut,
    RepositoryCreate,
    RepositoryOut,
    RepositoryUpdate,
    SecurityDecisionOut,
)

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}", tags=["resources"])

WRITE_ROLES = (WorkspaceRole.OWNER, WorkspaceRole.ADMIN, WorkspaceRole.DEVELOPER)
ADMIN_ROLES = (WorkspaceRole.OWNER, WorkspaceRole.ADMIN)


def _meta(request: Request) -> ApiMeta:
    return ApiMeta(request_id=getattr(request.state, "request_id", None))


def _commit_and_refresh_or_409(
    db: Session,
    obj: object,
    message: str = "Resource conflicts with an existing record.",
) -> None:
    try:
        db.flush()
        db.refresh(obj)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=message) from exc


# ═══════════════════════════════════════════════════════════════════════════
# Agents
# ═══════════════════════════════════════════════════════════════════════════
@router.get("/agents", response_model=ApiResponse[PaginatedData[AgentOut]])
def list_agents(
    workspace_id: uuid.UUID,
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    is_active: bool | None = None,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[PaginatedData[AgentOut]]:
    require_workspace_membership(db, principal, workspace_id)
    q = db.query(Agent).filter(Agent.workspace_id == workspace_id, Agent.deleted_at.is_(None))
    if is_active is not None:
        q = q.filter(Agent.is_active.is_(is_active))
    items, total = paginate_query(q, page=page, page_size=page_size, order_by_col=Agent.created_at)
    return ApiResponse(
        data=PaginatedData(
            items=[AgentOut.model_validate(i) for i in items],
            total=total,
            page=page,
            page_size=page_size,
        ),
        meta=_meta(request),
    )


@router.post("/agents", response_model=ApiResponse[AgentOut], status_code=status.HTTP_201_CREATED)
def create_agent(
    workspace_id: uuid.UUID,
    payload: AgentCreate,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[AgentOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=WRITE_ROLES)
    agent = Agent(workspace_id=workspace_id, **payload.model_dump())
    db.add(agent)
    _commit_and_refresh_or_409(db, agent, "An agent with this slug already exists in the workspace.")
    return ApiResponse(data=AgentOut.model_validate(agent), meta=_meta(request))


@router.get("/agents/{agent_id}", response_model=ApiResponse[AgentOut])
def get_agent(
    workspace_id: uuid.UUID,
    agent_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[AgentOut]:
    require_workspace_membership(db, principal, workspace_id)
    agent = get_workspace_record(db, Agent, workspace_id, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found.")
    return ApiResponse(data=AgentOut.model_validate(agent), meta=_meta(request))


@router.patch("/agents/{agent_id}", response_model=ApiResponse[AgentOut])
def update_agent(
    workspace_id: uuid.UUID,
    agent_id: uuid.UUID,
    payload: AgentUpdate,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[AgentOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=WRITE_ROLES)
    agent = get_workspace_record(db, Agent, workspace_id, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(agent, k, v)
    _commit_and_refresh_or_409(db, agent)
    return ApiResponse(data=AgentOut.model_validate(agent), meta=_meta(request))


@router.delete("/agents/{agent_id}", response_model=ApiResponse[dict[str, bool]])
def delete_agent(
    workspace_id: uuid.UUID,
    agent_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, bool]]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=ADMIN_ROLES)
    agent = get_workspace_record(db, Agent, workspace_id, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found.")
    agent.deleted_at = datetime.now(timezone.utc)
    agent.is_active = False
    db.commit()
    return ApiResponse(data={"deleted": True}, meta=_meta(request))


# ═══════════════════════════════════════════════════════════════════════════
# Repositories
# ═══════════════════════════════════════════════════════════════════════════
@router.get("/repositories", response_model=ApiResponse[PaginatedData[RepositoryOut]])
def list_repositories(
    workspace_id: uuid.UUID,
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[PaginatedData[RepositoryOut]]:
    require_workspace_membership(db, principal, workspace_id)
    q = db.query(Repository).filter(
        Repository.workspace_id == workspace_id, Repository.deleted_at.is_(None)
    )
    items, total = paginate_query(q, page=page, page_size=page_size, order_by_col=Repository.created_at)
    return ApiResponse(
        data=PaginatedData(
            items=[RepositoryOut.model_validate(i) for i in items],
            total=total,
            page=page,
            page_size=page_size,
        ),
        meta=_meta(request),
    )


@router.post("/repositories", response_model=ApiResponse[RepositoryOut], status_code=status.HTTP_201_CREATED)
def create_repository(
    workspace_id: uuid.UUID,
    payload: RepositoryCreate,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[RepositoryOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=WRITE_ROLES)
    repo = Repository(workspace_id=workspace_id, **payload.model_dump())
    db.add(repo)
    _commit_and_refresh_or_409(db, repo, "This repository already exists in the workspace.")
    return ApiResponse(data=RepositoryOut.model_validate(repo), meta=_meta(request))


@router.patch("/repositories/{repository_id}", response_model=ApiResponse[RepositoryOut])
def update_repository(
    workspace_id: uuid.UUID,
    repository_id: uuid.UUID,
    payload: RepositoryUpdate,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[RepositoryOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=WRITE_ROLES)
    repo = get_workspace_record(db, Repository, workspace_id, repository_id)
    if repo is None:
        raise HTTPException(status_code=404, detail="Repository not found.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(repo, k, v)
    _commit_and_refresh_or_409(db, repo)
    return ApiResponse(data=RepositoryOut.model_validate(repo), meta=_meta(request))


@router.delete("/repositories/{repository_id}", response_model=ApiResponse[dict[str, bool]])
def delete_repository(
    workspace_id: uuid.UUID,
    repository_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, bool]]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=ADMIN_ROLES)
    repo = get_workspace_record(db, Repository, workspace_id, repository_id)
    if repo is None:
        raise HTTPException(status_code=404, detail="Repository not found.")
    repo.deleted_at = datetime.now(timezone.utc)
    repo.is_active = False
    db.commit()
    return ApiResponse(data={"deleted": True}, meta=_meta(request))


# ═══════════════════════════════════════════════════════════════════════════
# Policy Rules
# ═══════════════════════════════════════════════════════════════════════════
@router.get("/policy-rules", response_model=ApiResponse[PaginatedData[PolicyRuleOut]])
def list_policy_rules(
    workspace_id: uuid.UUID,
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    action: PolicyAction | None = None,
    is_enabled: bool | None = None,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[PaginatedData[PolicyRuleOut]]:
    require_workspace_membership(db, principal, workspace_id)
    q = db.query(PolicyRule).filter(
        PolicyRule.workspace_id == workspace_id, PolicyRule.deleted_at.is_(None)
    )
    if action is not None:
        q = q.filter(PolicyRule.action == action)
    if is_enabled is not None:
        q = q.filter(PolicyRule.is_enabled.is_(is_enabled))
    items, total = paginate_query(
        q, page=page, page_size=page_size, order_by_col=PolicyRule.priority, sort_dir="asc"
    )
    return ApiResponse(
        data=PaginatedData(
            items=[PolicyRuleOut.model_validate(i) for i in items],
            total=total,
            page=page,
            page_size=page_size,
        ),
        meta=_meta(request),
    )


@router.post("/policy-rules", response_model=ApiResponse[PolicyRuleOut], status_code=status.HTTP_201_CREATED)
def create_policy_rule(
    workspace_id: uuid.UUID,
    payload: PolicyRuleCreate,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[PolicyRuleOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=ADMIN_ROLES)
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail=(
            "Direct legacy POST /policy-rules is disabled because it bypasses validation and audit logging. "
            "Use POST /api/v1/workspaces/{workspace_id}/policy-engine/rules."
        ),
    )


@router.patch("/policy-rules/{rule_id}", response_model=ApiResponse[PolicyRuleOut])
def update_policy_rule(
    workspace_id: uuid.UUID,
    rule_id: uuid.UUID,
    payload: PolicyRuleUpdate,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[PolicyRuleOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=ADMIN_ROLES)
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail=(
            "Direct legacy PATCH /policy-rules/{rule_id} is disabled because it bypasses version bumps and audit logging. "
            "Use PATCH /api/v1/workspaces/{workspace_id}/policy-engine/rules/{rule_id}."
        ),
    )


@router.delete("/policy-rules/{rule_id}", response_model=ApiResponse[dict[str, bool]])
def delete_policy_rule(
    workspace_id: uuid.UUID,
    rule_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, bool]]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=ADMIN_ROLES)
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail=(
            "Direct legacy DELETE /policy-rules/{rule_id} is disabled because it bypasses audit logging. "
            "Use DELETE /api/v1/workspaces/{workspace_id}/policy-engine/rules/{rule_id}."
        ),
    )


# ═══════════════════════════════════════════════════════════════════════════
# Action Proposals
# ═══════════════════════════════════════════════════════════════════════════
@router.get("/action-proposals", response_model=ApiResponse[PaginatedData[ActionProposalOut]])
def list_action_proposals(
    workspace_id: uuid.UUID,
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    proposal_status: ProposalStatus | None = Query(default=None, alias="status"),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[PaginatedData[ActionProposalOut]]:
    require_workspace_membership(db, principal, workspace_id)
    q = db.query(ActionProposal).filter(ActionProposal.workspace_id == workspace_id)
    if proposal_status is not None:
        q = q.filter(ActionProposal.status == proposal_status)
    items, total = paginate_query(
        q, page=page, page_size=page_size, order_by_col=ActionProposal.created_at
    )
    return ApiResponse(
        data=PaginatedData(
            items=[ActionProposalOut.model_validate(i) for i in items],
            total=total,
            page=page,
            page_size=page_size,
        ),
        meta=_meta(request),
    )


@router.post(
    "/action-proposals",
    response_model=ApiResponse[ActionProposalOut],
    status_code=status.HTTP_201_CREATED,
)
def create_action_proposal(
    workspace_id: uuid.UUID,
    payload: ActionProposalCreate,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[ActionProposalOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=WRITE_ROLES)
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail=(
            "Direct legacy POST /action-proposals is disabled because it bypasses contract evaluation and provenance capture. "
            "Use POST /api/v1/workspaces/{workspace_id}/agents/{agent_id}/proposals or POST /api/v1/adapter/proposals."
        ),
    )


@router.get("/action-proposals/{proposal_id}", response_model=ApiResponse[ActionProposalOut])
def get_action_proposal(
    workspace_id: uuid.UUID,
    proposal_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[ActionProposalOut]:
    require_workspace_membership(db, principal, workspace_id)
    proposal = get_workspace_record(db, ActionProposal, workspace_id, proposal_id)
    if proposal is None:
        raise HTTPException(status_code=404, detail="Action proposal not found.")
    return ApiResponse(data=ActionProposalOut.model_validate(proposal), meta=_meta(request))


# ═══════════════════════════════════════════════════════════════════════════
# Provenance Records
# ═══════════════════════════════════════════════════════════════════════════
@router.get("/provenance-records", response_model=ApiResponse[PaginatedData[ProvenanceRecordOut]])
def list_provenance_records(
    workspace_id: uuid.UUID,
    request: Request,
    proposal_id: uuid.UUID | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[PaginatedData[ProvenanceRecordOut]]:
    require_workspace_membership(db, principal, workspace_id)
    q = db.query(ProvenanceRecord).filter(ProvenanceRecord.workspace_id == workspace_id)
    if proposal_id is not None:
        q = q.filter(ProvenanceRecord.proposal_id == proposal_id)
    items, total = paginate_query(
        q, page=page, page_size=page_size, order_by_col=ProvenanceRecord.created_at
    )
    return ApiResponse(
        data=PaginatedData(
            items=[ProvenanceRecordOut.model_validate(i) for i in items],
            total=total,
            page=page,
            page_size=page_size,
        ),
        meta=_meta(request),
    )


@router.post(
    "/provenance-records",
    response_model=ApiResponse[ProvenanceRecordOut],
    status_code=status.HTTP_201_CREATED,
)
def create_provenance_record(
    workspace_id: uuid.UUID,
    payload: ProvenanceRecordCreate,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[ProvenanceRecordOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=WRITE_ROLES)
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail=(
            "Direct legacy POST /provenance-records is disabled because it allows client-supplied is_trusted flags "
            "and bypasses canonical SHA-256 lineage tracking. Provenance is captured automatically by the Agent Adapter."
        ),
    )


# ═══════════════════════════════════════════════════════════════════════════
# Security Decisions (Strictly Read-Only via API)
# ═══════════════════════════════════════════════════════════════════════════
@router.get("/security-decisions", response_model=ApiResponse[PaginatedData[SecurityDecisionOut]])
def list_security_decisions(
    workspace_id: uuid.UUID,
    request: Request,
    verdict: VerdictType | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[PaginatedData[SecurityDecisionOut]]:
    require_workspace_membership(db, principal, workspace_id)
    q = db.query(SecurityDecision).filter(SecurityDecision.workspace_id == workspace_id)
    if verdict is not None:
        q = q.filter(SecurityDecision.verdict == verdict)
    items, total = paginate_query(
        q, page=page, page_size=page_size, order_by_col=SecurityDecision.created_at
    )
    return ApiResponse(
        data=PaginatedData(
            items=[SecurityDecisionOut.model_validate(i) for i in items],
            total=total,
            page=page,
            page_size=page_size,
        ),
        meta=_meta(request),
    )


@router.get("/security-decisions/{decision_id}", response_model=ApiResponse[SecurityDecisionOut])
def get_security_decision(
    workspace_id: uuid.UUID,
    decision_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[SecurityDecisionOut]:
    require_workspace_membership(db, principal, workspace_id)
    rec = get_workspace_record(db, SecurityDecision, workspace_id, decision_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="Security decision not found.")
    return ApiResponse(data=SecurityDecisionOut.model_validate(rec), meta=_meta(request))


# ═══════════════════════════════════════════════════════════════════════════
# Approval Requests
# ═══════════════════════════════════════════════════════════════════════════
@router.get("/approval-requests", response_model=ApiResponse[PaginatedData[ApprovalRequestOut]])
def list_approval_requests(
    workspace_id: uuid.UUID,
    request: Request,
    approval_status: ApprovalStatus | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[PaginatedData[ApprovalRequestOut]]:
    require_workspace_membership(db, principal, workspace_id)
    q = db.query(ApprovalRequest).filter(ApprovalRequest.workspace_id == workspace_id)
    if approval_status is not None:
        q = q.filter(ApprovalRequest.status == approval_status)
    items, total = paginate_query(
        q, page=page, page_size=page_size, order_by_col=ApprovalRequest.created_at
    )
    return ApiResponse(
        data=PaginatedData(
            items=[ApprovalRequestOut.model_validate(i) for i in items],
            total=total,
            page=page,
            page_size=page_size,
        ),
        meta=_meta(request),
    )


@router.post(
    "/approval-requests",
    response_model=ApiResponse[ApprovalRequestOut],
    status_code=status.HTTP_201_CREATED,
)
def create_approval_request(
    workspace_id: uuid.UUID,
    payload: ApprovalRequestCreate,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[ApprovalRequestOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=WRITE_ROLES)
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail=(
            "Direct legacy POST /approval-requests is disabled because it bypasses SHA-256 binding, "
            "separation-of-duties metadata, and approval audit events. Use POST /api/v1/workspaces/{workspace_id}/approvals."
        ),
    )


@router.patch("/approval-requests/{approval_id}", response_model=ApiResponse[ApprovalRequestOut])
def update_approval_request(
    workspace_id: uuid.UUID,
    approval_id: uuid.UUID,
    payload: ApprovalRequestUpdate,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[ApprovalRequestOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=ADMIN_ROLES)
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail=(
            "Direct PATCH updates on approval requests are disabled. "
            "Use Phase 16 audited endpoints (/api/v1/workspaces/{workspace_id}/approvals/{id}/approve|reject|cancel|expire)."
        ),
    )


# ═══════════════════════════════════════════════════════════════════════════
# Audit Receipts (Immutable Read-Only)
# ═══════════════════════════════════════════════════════════════════════════
@router.get("/audit-receipts", response_model=ApiResponse[PaginatedData[AuditReceiptOut]])
def list_audit_receipts(
    workspace_id: uuid.UUID,
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[PaginatedData[AuditReceiptOut]]:
    require_workspace_membership(db, principal, workspace_id)
    q = db.query(AuditReceipt).filter(AuditReceipt.workspace_id == workspace_id)
    items, total = paginate_query(
        q, page=page, page_size=page_size, order_by_col=AuditReceipt.created_at
    )
    return ApiResponse(
        data=PaginatedData(
            items=[AuditReceiptOut.model_validate(i) for i in items],
            total=total,
            page=page,
            page_size=page_size,
        ),
        meta=_meta(request),
    )


@router.get("/audit-receipts/{receipt_id}", response_model=ApiResponse[AuditReceiptOut])
def get_audit_receipt(
    workspace_id: uuid.UUID,
    receipt_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[AuditReceiptOut]:
    require_workspace_membership(db, principal, workspace_id)
    rec = get_workspace_record(db, AuditReceipt, workspace_id, receipt_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="Audit receipt not found.")
    return ApiResponse(data=AuditReceiptOut.model_validate(rec), meta=_meta(request))


# ═══════════════════════════════════════════════════════════════════════════
# Integration Connections (secrets never returned)
# ═══════════════════════════════════════════════════════════════════════════
@router.get("/integrations", response_model=ApiResponse[PaginatedData[IntegrationOut]])
def list_integrations(
    workspace_id: uuid.UUID,
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[PaginatedData[IntegrationOut]]:
    require_workspace_membership(db, principal, workspace_id)
    q = db.query(IntegrationConnection).filter(
        IntegrationConnection.workspace_id == workspace_id,
        IntegrationConnection.deleted_at.is_(None),
    )
    items, total = paginate_query(
        q, page=page, page_size=page_size, order_by_col=IntegrationConnection.created_at
    )
    return ApiResponse(
        data=PaginatedData(
            items=[IntegrationOut.model_validate(i) for i in items],
            total=total,
            page=page,
            page_size=page_size,
        ),
        meta=_meta(request),
    )


@router.post("/integrations", response_model=ApiResponse[IntegrationOut], status_code=status.HTTP_201_CREATED)
def create_integration(
    workspace_id: uuid.UUID,
    payload: IntegrationCreate,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[IntegrationOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=ADMIN_ROLES)
    rec = IntegrationConnection(workspace_id=workspace_id, **payload.model_dump())
    db.add(rec)
    _commit_and_refresh_or_409(db, rec, "This integration account is already connected to the workspace.")
    return ApiResponse(data=IntegrationOut.model_validate(rec), meta=_meta(request))


@router.patch("/integrations/{integration_id}", response_model=ApiResponse[IntegrationOut])
def update_integration(
    workspace_id: uuid.UUID,
    integration_id: uuid.UUID,
    payload: IntegrationUpdate,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[IntegrationOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=ADMIN_ROLES)
    rec = get_workspace_record(db, IntegrationConnection, workspace_id, integration_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="Integration connection not found.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(rec, k, v)
    _commit_and_refresh_or_409(db, rec)
    return ApiResponse(data=IntegrationOut.model_validate(rec), meta=_meta(request))


@router.delete("/integrations/{integration_id}", response_model=ApiResponse[dict[str, bool]])
def delete_integration(
    workspace_id: uuid.UUID,
    integration_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, bool]]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=ADMIN_ROLES)
    rec = get_workspace_record(db, IntegrationConnection, workspace_id, integration_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="Integration connection not found.")
    rec.deleted_at = datetime.now(timezone.utc)
    rec.is_active = False
    db.commit()
    return ApiResponse(data={"deleted": True}, meta=_meta(request))
