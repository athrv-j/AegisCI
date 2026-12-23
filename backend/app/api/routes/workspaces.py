"""Multi-tenant workspace management and RBAC membership endpoints."""

from __future__ import annotations

import re
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_principal
from app.core.security import (
    AuthenticatedPrincipal,
    require_workspace_membership,
    set_user_rls_context,
    set_workspace_rls_context,
)
from app.database.connection import get_db
from app.models.enums import ApprovalStatus, WorkspaceRole
from app.models.governance import Agent, IntentContract, Repository
from app.models.identity import User, Workspace, WorkspaceMember
from app.models.runtime import (
    ActionProposal,
    ApprovalRequest,
    AuditReceipt,
    ExecutionAttempt,
    IntentDriftAssessment,
    SecurityDecision,
    TwinSimulationRun,
)
from app.schemas.common import ApiMeta, ApiResponse
from app.schemas.resources import ActionProposalOut, SecurityDecisionOut
from app.services.audit_receipts import verify_audit_chain
from app.schemas.workspace import (
    WorkspaceCreateRequest,
    WorkspaceMemberAddRequest,
    WorkspaceMemberResponse,
    WorkspaceMemberUpdateRequest,
    WorkspaceResponse,
)

router = APIRouter(prefix="/api/v1/workspaces", tags=["workspaces"])

ADMIN_ROLES = (WorkspaceRole.OWNER, WorkspaceRole.ADMIN)


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    base = slug[:90] or "workspace"
    return f"{base}-{uuid.uuid4().hex[:6]}"


@router.get(
    "",
    response_model=ApiResponse[list[WorkspaceResponse]],
    summary="List workspaces accessible to the authenticated user",
)
def list_workspaces(
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[list[WorkspaceResponse]]:
    set_user_rls_context(db, principal.user_id)
    rows = (
        db.query(Workspace, WorkspaceMember.role)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .filter(
            WorkspaceMember.user_id == principal.user_id,
            WorkspaceMember.is_active.is_(True),
            Workspace.is_active.is_(True),
        )
        .order_by(Workspace.created_at.asc())
        .all()
    )
    items = [
        WorkspaceResponse(
            id=ws.id,
            name=ws.name,
            slug=ws.slug,
            description=ws.description,
            is_active=ws.is_active,
            role=role,
            created_at=ws.created_at,
        )
        for ws, role in rows
    ]
    return ApiResponse(
        data=items,
        meta=ApiMeta(request_id=getattr(request.state, "request_id", None)),
    )


@router.post(
    "",
    response_model=ApiResponse[WorkspaceResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Create a new workspace and assign creator as OWNER",
)
def create_workspace(
    payload: WorkspaceCreateRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[WorkspaceResponse]:
    workspace = Workspace(
        name=payload.name,
        slug=_slugify(payload.name),
        description=payload.description,
        is_active=True,
        created_by_user_id=principal.user_id,
    )
    db.add(workspace)
    db.flush()

    set_user_rls_context(db, principal.user_id)
    set_workspace_rls_context(db, workspace.id)
    membership = WorkspaceMember(
        workspace_id=workspace.id,
        user_id=principal.user_id,
        role=WorkspaceRole.OWNER,
        is_active=True,
    )
    db.add(membership)
    db.commit()
    db.refresh(workspace)

    return ApiResponse(
        data=WorkspaceResponse(
            id=workspace.id,
            name=workspace.name,
            slug=workspace.slug,
            description=workspace.description,
            is_active=workspace.is_active,
            role=WorkspaceRole.OWNER,
            created_at=workspace.created_at,
        ),
        meta=ApiMeta(request_id=getattr(request.state, "request_id", None)),
    )


@router.get(
    "/{workspace_id}",
    response_model=ApiResponse[WorkspaceResponse],
    summary="Get workspace details (membership required)",
)
def get_workspace(
    workspace_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[WorkspaceResponse]:
    member = require_workspace_membership(db, principal, workspace_id)
    workspace = db.query(Workspace).filter(Workspace.id == workspace_id, Workspace.is_active.is_(True)).first()
    if workspace is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found.")

    return ApiResponse(
        data=WorkspaceResponse(
            id=workspace.id,
            name=workspace.name,
            slug=workspace.slug,
            description=workspace.description,
            is_active=workspace.is_active,
            role=member.role,
            created_at=workspace.created_at,
        ),
        meta=ApiMeta(request_id=getattr(request.state, "request_id", None)),
    )


@router.get(
    "/{workspace_id}/overview",
    response_model=ApiResponse[dict[str, object]],
    summary="Single-session workspace overview summary (replaces 11 parallel requests)",
)
def get_workspace_overview(
    workspace_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, object]]:
    require_workspace_membership(db, principal, workspace_id)
    counts = {
        "agents": db.query(Agent.id).filter(Agent.workspace_id == workspace_id, Agent.deleted_at.is_(None)).count(),
        "repositories": db.query(Repository.id).filter(Repository.workspace_id == workspace_id, Repository.deleted_at.is_(None)).count(),
        "contracts": db.query(IntentContract.id).filter(IntentContract.workspace_id == workspace_id, IntentContract.deleted_at.is_(None)).count(),
        "decisions": db.query(SecurityDecision.id).filter(SecurityDecision.workspace_id == workspace_id).count(),
        "pendingApprovals": db.query(ApprovalRequest.id).filter(
            ApprovalRequest.workspace_id == workspace_id,
            ApprovalRequest.status == ApprovalStatus.PENDING,
        ).count(),
        "simulations": db.query(TwinSimulationRun.id).filter(TwinSimulationRun.workspace_id == workspace_id).count(),
        "driftSignals": db.query(IntentDriftAssessment.id).filter(
            IntentDriftAssessment.workspace_id == workspace_id,
            IntentDriftAssessment.drift_detected.is_(True),
        ).count(),
        "executions": db.query(ExecutionAttempt.id).filter(ExecutionAttempt.workspace_id == workspace_id).count(),
        "auditReceipts": db.query(AuditReceipt.id).filter(AuditReceipt.workspace_id == workspace_id).count(),
    }
    proposals = (
        db.query(ActionProposal)
        .filter(ActionProposal.workspace_id == workspace_id)
        .order_by(ActionProposal.created_at.desc())
        .limit(10)
        .all()
    )
    decisions = (
        db.query(SecurityDecision)
        .filter(SecurityDecision.workspace_id == workspace_id)
        .order_by(SecurityDecision.created_at.desc())
        .limit(10)
        .all()
    )
    chain = verify_audit_chain(db, workspace_id=workspace_id)
    return ApiResponse(
        data={
            "counts": counts,
            "audit_intact": bool(chain.get("intact", True)),
            "proposals": [ActionProposalOut.model_validate(p).model_dump(mode="json") for p in proposals],
            "decisions": [SecurityDecisionOut.model_validate(d).model_dump(mode="json") for d in decisions],
        },
        meta=ApiMeta(request_id=getattr(request.state, "request_id", None)),
    )


@router.get(
    "/{workspace_id}/members",
    response_model=ApiResponse[list[WorkspaceMemberResponse]],
    summary="List active members of a workspace",
)
def list_workspace_members(
    workspace_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[list[WorkspaceMemberResponse]]:
    require_workspace_membership(db, principal, workspace_id)
    rows = (
        db.query(WorkspaceMember, User)
        .join(User, User.id == WorkspaceMember.user_id)
        .filter(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.is_active.is_(True),
        )
        .order_by(WorkspaceMember.created_at.asc())
        .all()
    )
    items = [
        WorkspaceMemberResponse(
            id=m.id,
            workspace_id=m.workspace_id,
            user_id=m.user_id,
            email=u.email,
            full_name=u.full_name,
            role=m.role,
            is_active=m.is_active,
            created_at=m.created_at,
        )
        for m, u in rows
    ]
    return ApiResponse(
        data=items,
        meta=ApiMeta(request_id=getattr(request.state, "request_id", None)),
    )


@router.post(
    "/{workspace_id}/members",
    response_model=ApiResponse[WorkspaceMemberResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Add an existing user to a workspace (OWNER/ADMIN only)",
)
def add_workspace_member(
    workspace_id: uuid.UUID,
    payload: WorkspaceMemberAddRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[WorkspaceMemberResponse]:
    actor = require_workspace_membership(db, principal, workspace_id, allowed_roles=ADMIN_ROLES)

    if payload.role == WorkspaceRole.OWNER and actor.role != WorkspaceRole.OWNER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only a workspace OWNER can assign the OWNER role.",
        )

    target_user = db.query(User).filter(User.email == payload.email, User.is_active.is_(True)).first()
    if target_user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Target user could not be found.",
        )

    existing = (
        db.query(WorkspaceMember)
        .filter(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == target_user.id,
        )
        .first()
    )
    if existing is not None:
        if existing.is_active:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="User is already a member of this workspace.",
            )
        existing.is_active = True
        existing.role = payload.role
        member = existing
    else:
        member = WorkspaceMember(
            workspace_id=workspace_id,
            user_id=target_user.id,
            role=payload.role,
            is_active=True,
        )
        db.add(member)

    db.flush()
    db.refresh(member)
    db.commit()

    return ApiResponse(
        data=WorkspaceMemberResponse(
            id=member.id,
            workspace_id=member.workspace_id,
            user_id=target_user.id,
            email=target_user.email,
            full_name=target_user.full_name,
            role=member.role,
            is_active=member.is_active,
            created_at=member.created_at,
        ),
        meta=ApiMeta(request_id=getattr(request.state, "request_id", None)),
    )


@router.patch(
    "/{workspace_id}/members/{member_id}",
    response_model=ApiResponse[WorkspaceMemberResponse],
    summary="Update a workspace member's role (OWNER/ADMIN only)",
)
def update_workspace_member(
    workspace_id: uuid.UUID,
    member_id: uuid.UUID,
    payload: WorkspaceMemberUpdateRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[WorkspaceMemberResponse]:
    actor = require_workspace_membership(db, principal, workspace_id, allowed_roles=ADMIN_ROLES)

    member = (
        db.query(WorkspaceMember)
        .filter(
            WorkspaceMember.id == member_id,
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.is_active.is_(True),
        )
        .first()
    )
    if member is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace member not found.")

    if (member.role == WorkspaceRole.OWNER or payload.role == WorkspaceRole.OWNER) and actor.role != WorkspaceRole.OWNER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only a workspace OWNER can modify OWNER permissions.",
        )

    if member.role == WorkspaceRole.OWNER and payload.role != WorkspaceRole.OWNER:
        owner_count = (
            db.query(WorkspaceMember.id)
            .filter(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.role == WorkspaceRole.OWNER,
                WorkspaceMember.is_active.is_(True),
            )
            .count()
        )
        if owner_count <= 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot demote the last workspace OWNER.",
            )

    member.role = payload.role
    db.flush()
    db.refresh(member)
    db.commit()

    user = db.query(User).filter(User.id == member.user_id).first()
    return ApiResponse(
        data=WorkspaceMemberResponse(
            id=member.id,
            workspace_id=member.workspace_id,
            user_id=member.user_id,
            email=user.email if user else "",
            full_name=user.full_name if user else "",
            role=member.role,
            is_active=member.is_active,
            created_at=member.created_at,
        ),
        meta=ApiMeta(request_id=getattr(request.state, "request_id", None)),
    )


@router.delete(
    "/{workspace_id}/members/{member_id}",
    response_model=ApiResponse[dict[str, bool]],
    summary="Remove a member from a workspace (OWNER/ADMIN only)",
)
def remove_workspace_member(
    workspace_id: uuid.UUID,
    member_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, bool]]:
    actor = require_workspace_membership(db, principal, workspace_id, allowed_roles=ADMIN_ROLES)

    member = (
        db.query(WorkspaceMember)
        .filter(
            WorkspaceMember.id == member_id,
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.is_active.is_(True),
        )
        .first()
    )
    if member is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace member not found.")

    if member.role == WorkspaceRole.OWNER:
        if actor.role != WorkspaceRole.OWNER:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only a workspace OWNER can remove an OWNER.",
            )
        owner_count = (
            db.query(WorkspaceMember.id)
            .filter(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.role == WorkspaceRole.OWNER,
                WorkspaceMember.is_active.is_(True),
            )
            .count()
        )
        if owner_count <= 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot remove the last workspace OWNER.",
            )

    member.is_active = False
    db.commit()
    return ApiResponse(
        data={"removed": True},
        meta=ApiMeta(request_id=getattr(request.state, "request_id", None)),
    )
