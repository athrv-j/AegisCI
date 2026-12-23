"""Protected issue-triage run API."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import get_current_principal
from app.core.config import get_settings
from app.core.security import (
    AuthenticatedPrincipal,
    auth_rate_limiter,
    require_workspace_membership,
)
from app.database.connection import get_db
from app.models.enums import WorkspaceRole
from app.models.governance import Agent, Repository
from app.repositories.workspace_repo import get_workspace_record
from app.schemas.common import ApiMeta, ApiResponse
from app.services.agent_adapter import authenticate_agent_by_key
from app.services.triage_agent import AgentProviderError
from app.services.triage_pipeline import IssueInput, run_issue_triage

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/triage-runs", tags=["triage"])
adapter_router = APIRouter(prefix="/api/v1/adapter", tags=["triage"])

WRITE_ROLES = (WorkspaceRole.OWNER, WorkspaceRole.ADMIN, WorkspaceRole.DEVELOPER)


class TriageRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_id: uuid.UUID
    repository_id: uuid.UUID
    contract_id: uuid.UUID | None = None
    issue_number: int = Field(default=1, ge=1, le=2_000_000_000)
    title: str = Field(min_length=1, max_length=300)
    body: str = Field(default="", max_length=16_000)
    use_live_model: bool = False


class AgentTriageRunRequest(BaseModel):
    """Issue sent by the GitHub Action. Always uses the free offline agent."""

    model_config = ConfigDict(extra="forbid")

    repository: str = Field(min_length=3, max_length=255, pattern=r"^[^/\s]+/[^/\s]+$")
    issue_number: int = Field(ge=1, le=2_000_000_000)
    title: str = Field(min_length=1, max_length=300)
    body: str = Field(default="", max_length=16_000)
    issue_url: str | None = Field(default=None, max_length=500)


def _meta(request: Request) -> ApiMeta:
    return ApiMeta(request_id=getattr(request.state, "request_id", None))


@router.get("/config", response_model=ApiResponse[dict[str, bool]])
def get_triage_config(
    workspace_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, bool]]:
    require_workspace_membership(db, principal, workspace_id)
    return ApiResponse(
        data={"live_model_configured": get_settings().is_llm_configured}, meta=_meta(request)
    )


@router.post("", response_model=ApiResponse[dict[str, Any]], status_code=status.HTTP_201_CREATED)
def create_triage_run(
    workspace_id: uuid.UUID,
    payload: TriageRunRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=WRITE_ROLES)
    agent = get_workspace_record(db, Agent, workspace_id, payload.agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found.")
    repository = get_workspace_record(db, Repository, workspace_id, payload.repository_id)
    if repository is None:
        raise HTTPException(status_code=404, detail="Repository not found.")
    try:
        result = run_issue_triage(
            db,
            workspace_id=workspace_id,
            agent=agent,
            repository=repository,
            issue=IssueInput(number=payload.issue_number, title=payload.title, body=payload.body),
            contract_id=payload.contract_id,
            requested_by_user_id=principal.user_id,
            use_live_model=payload.use_live_model,
        )
    except AgentProviderError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    return ApiResponse(data=result, meta=_meta(request))


@adapter_router.post(
    "/triage-runs",
    response_model=ApiResponse[dict[str, Any]],
    status_code=status.HTTP_201_CREATED,
    summary="Agent-authenticated issue triage for the GitHub Action (X-Agent-Key)",
)
def create_agent_triage_run(
    payload: AgentTriageRunRequest,
    request: Request,
    x_agent_key: str | None = Header(default=None, alias="X-Agent-Key"),
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    client_ip = request.client.host if request.client else "unknown"
    auth_rate_limiter.check(key=f"adapter-triage:{client_ip}", max_requests=20, window_seconds=60)
    agent = authenticate_agent_by_key(db, x_agent_key)
    repository = (
        db.query(Repository)
        .filter(
            Repository.workspace_id == agent.workspace_id,
            func.lower(Repository.full_name) == payload.repository.lower(),
            Repository.is_active.is_(True),
            Repository.deleted_at.is_(None),
        )
        .order_by(Repository.created_at)
        .first()
    )
    if repository is None:
        raise HTTPException(
            status_code=404, detail="Repository is not connected to this agent's workspace."
        )
    result = run_issue_triage(
        db,
        workspace_id=agent.workspace_id,
        agent=agent,
        repository=repository,
        issue=IssueInput(
            number=payload.issue_number,
            title=payload.title,
            body=payload.body,
            url=payload.issue_url,
        ),
    )
    return ApiResponse(data=result, meta=_meta(request))
