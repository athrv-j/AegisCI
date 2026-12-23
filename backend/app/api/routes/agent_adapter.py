"""Phase 9 Agent Adapter API routes."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_principal
from app.core.security import (
    AuthenticatedPrincipal,
    auth_rate_limiter,
    require_workspace_membership,
)
from app.database.connection import get_db
from app.models.enums import WorkspaceRole
from app.models.governance import Agent
from app.models.runtime import ActionProposal
from app.repositories.workspace_repo import get_workspace_record
from app.schemas.agent_adapter import (
    AdapterEvaluationResult,
    AgentKeyRotateResponse,
    AgentRegisterRequest,
    AgentRegisterResponse,
    DemoTaskRunRequest,
    StandardActionProposalRequest,
)
from app.schemas.common import ApiMeta, ApiResponse
from app.schemas.resources import AgentOut
from app.services.agent_adapter import (
    authenticate_agent_by_key,
    generate_agent_api_key,
    generate_demo_proposals,
    submit_agent_proposal,
)

workspace_router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}", tags=["agent-adapter"])
adapter_router = APIRouter(prefix="/api/v1/adapter", tags=["agent-adapter"])

WRITE_ROLES = (WorkspaceRole.OWNER, WorkspaceRole.ADMIN, WorkspaceRole.DEVELOPER)
ADMIN_ROLES = (WorkspaceRole.OWNER, WorkspaceRole.ADMIN)


def _meta(request: Request) -> ApiMeta:
    return ApiMeta(request_id=getattr(request.state, "request_id", None))


@workspace_router.post(
    "/agents/register",
    response_model=ApiResponse[AgentRegisterResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Register an agent and issue a one-time API key",
)
def register_agent(
    workspace_id: uuid.UUID,
    payload: AgentRegisterRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[AgentRegisterResponse]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=WRITE_ROLES)
    raw_key, key_hash = generate_agent_api_key()
    agent = Agent(
        workspace_id=workspace_id,
        name=payload.name,
        slug=payload.slug,
        provider=payload.provider,
        model_identifier=payload.model_identifier,
        capabilities=payload.capabilities,
        metadata_json=payload.metadata_json,
        api_key_hash=key_hash,
        is_active=True,
    )
    db.add(agent)
    try:
        db.flush()
        db.refresh(agent)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An agent with this slug already exists in the workspace.",
        ) from exc
    return ApiResponse(
        data=AgentRegisterResponse(
            agent=AgentOut.model_validate(agent).model_dump(mode="json"),
            api_key=raw_key,
        ),
        meta=_meta(request),
    )


@workspace_router.post(
    "/agents/{agent_id}/rotate-key",
    response_model=ApiResponse[AgentKeyRotateResponse],
    summary="Rotate an agent's API key (OWNER/ADMIN only)",
)
def rotate_agent_key(
    workspace_id: uuid.UUID,
    agent_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[AgentKeyRotateResponse]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=ADMIN_ROLES)
    agent = get_workspace_record(db, Agent, workspace_id, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found.")
    raw_key, key_hash = generate_agent_api_key()
    agent.api_key_hash = key_hash
    db.commit()
    return ApiResponse(
        data=AgentKeyRotateResponse(agent_id=agent.id, api_key=raw_key),
        meta=_meta(request),
    )


@workspace_router.post(
    "/agents/{agent_id}/proposals",
    response_model=ApiResponse[AdapterEvaluationResult],
    status_code=status.HTTP_201_CREATED,
    summary="Submit a standardized action proposal on behalf of a registered agent",
)
def submit_proposal_for_agent(
    workspace_id: uuid.UUID,
    agent_id: uuid.UUID,
    payload: StandardActionProposalRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[AdapterEvaluationResult]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=WRITE_ROLES)
    agent = get_workspace_record(db, Agent, workspace_id, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found.")
    result = submit_agent_proposal(db, agent=agent, payload=payload)
    return ApiResponse(data=result, meta=_meta(request))


@workspace_router.post(
    "/agents/{agent_id}/demo-run",
    response_model=ApiResponse[list[AdapterEvaluationResult]],
    status_code=status.HTTP_201_CREATED,
    summary="Run the deterministic offline demo agent against an active contract",
)
def run_offline_demo_agent(
    workspace_id: uuid.UUID,
    agent_id: uuid.UUID,
    payload: DemoTaskRunRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[list[AdapterEvaluationResult]]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=WRITE_ROLES)
    agent = get_workspace_record(db, Agent, workspace_id, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found.")
    proposals = generate_demo_proposals(
        repository_id=payload.repository_id,
        contract_id=payload.contract_id,
        task_statement=payload.task_statement,
    )
    results = [submit_agent_proposal(db, agent=agent, payload=p) for p in proposals]
    return ApiResponse(data=results, meta=_meta(request))


@workspace_router.get(
    "/action-proposals/{proposal_id}/evaluation",
    response_model=ApiResponse[dict],
    summary="Retrieve persisted contract compatibility evaluation for a proposal",
)
def get_proposal_evaluation(
    workspace_id: uuid.UUID,
    proposal_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[dict]:
    require_workspace_membership(db, principal, workspace_id)
    proposal = get_workspace_record(db, ActionProposal, workspace_id, proposal_id)
    if proposal is None:
        raise HTTPException(status_code=404, detail="Action proposal not found.")
    return ApiResponse(
        data={
            "proposal_id": str(proposal.id),
            "status": proposal.status.value,
            "contract_version_id": str(proposal.contract_version_id) if proposal.contract_version_id else None,
            "evaluation": proposal.payload_json or {},
        },
        meta=_meta(request),
    )


@adapter_router.post(
    "/proposals",
    response_model=ApiResponse[AdapterEvaluationResult],
    status_code=status.HTTP_201_CREATED,
    summary="Direct agent-authenticated proposal ingestion endpoint (X-Agent-Key)",
)
def ingest_agent_proposal(
    payload: StandardActionProposalRequest,
    request: Request,
    x_agent_key: str | None = Header(default=None, alias="X-Agent-Key"),
    db: Session = Depends(get_db),
) -> ApiResponse[AdapterEvaluationResult]:
    client_ip = request.client.host if request.client else "unknown"
    auth_rate_limiter.check(key=f"adapter:{client_ip}", max_requests=60, window_seconds=60)
    agent = authenticate_agent_by_key(db, x_agent_key)
    result = submit_agent_proposal(db, agent=agent, payload=payload)
    return ApiResponse(data=result, meta=_meta(request))
