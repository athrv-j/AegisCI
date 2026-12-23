"""Phase 18 GitHub App Integration & signed webhook API routes."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_principal
from app.core.config import get_settings
from app.core.security import AuthenticatedPrincipal, require_workspace_membership
from app.database.connection import get_db
from app.models.enums import WorkspaceRole
from app.models.governance import Repository
from app.models.runtime import (
    GitHubInstallation,
    GitHubRepositoryConnection,
    GitHubWebhookDelivery,
)
from app.repositories.workspace_repo import get_workspace_record, paginate_query
from app.schemas.common import ApiMeta, ApiResponse
from app.schemas.resources import PaginatedData
from app.services.audit_receipts import append_audit_receipt
from app.services.github_integration import (
    encrypt_secret,
    fetch_installation_details,
    fetch_installation_repositories,
    process_github_webhook,
)
from app.services.triage_pipeline import AUTO_TRIAGE_EVENTS, run_webhook_triage

webhook_router = APIRouter(prefix="/api/v1/github", tags=["github"])
workspace_router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/github", tags=["github"])

ADMIN_ROLES = (WorkspaceRole.OWNER, WorkspaceRole.ADMIN)


class InstallationConnectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    installation_id: str = Field(min_length=1, max_length=64)
    account_id: str = Field(min_length=1, max_length=64)
    account_login: str = Field(min_length=1, max_length=160)
    account_type: Literal["Organization", "User"] = "Organization"
    permissions: dict[str, str] = Field(default_factory=dict)


class InstallationOut(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    installation_id: str
    account_id: str
    account_login: str
    account_type: str
    status: str
    permissions: dict[str, Any]
    has_encrypted_token: bool
    disconnected_at: str | None = None
    created_at: str

    @classmethod
    def from_orm_item(cls, inst: GitHubInstallation) -> "InstallationOut":
        return cls(
            id=inst.id,
            workspace_id=inst.workspace_id,
            installation_id=inst.installation_id,
            account_id=inst.account_id,
            account_login=inst.account_login,
            account_type=inst.account_type,
            status=inst.status,
            permissions=inst.permissions_json or {},
            has_encrypted_token=bool(inst.encrypted_access_token),
            disconnected_at=inst.disconnected_at.isoformat() if inst.disconnected_at else None,
            created_at=inst.created_at.isoformat(),
        )


class RepoConnectionOut(BaseModel):
    id: uuid.UUID
    installation_pk_id: uuid.UUID
    repository_id: uuid.UUID | None = None
    github_repo_id: str
    full_name: str
    default_branch: str
    is_private: bool
    is_selected: bool
    status: str

    @classmethod
    def from_orm_item(cls, c: GitHubRepositoryConnection) -> "RepoConnectionOut":
        return cls(
            id=c.id,
            installation_pk_id=c.installation_pk_id,
            repository_id=c.repository_id,
            github_repo_id=c.github_repo_id,
            full_name=c.full_name,
            default_branch=c.default_branch,
            is_private=c.is_private,
            is_selected=c.is_selected,
            status=c.status,
        )


class WebhookDeliveryOut(BaseModel):
    id: uuid.UUID
    delivery_id: str
    installation_id: str | None = None
    github_repo_id: str | None = None
    repository_full_name: str | None = None
    event_type: str
    actor_login: str | None = None
    subject_ref: str | None = None
    source_url: str | None = None
    payload_sha256: str
    content_excerpt: str | None = None
    signature_verified: bool
    is_untrusted_input: bool
    processing_status: str
    diagnostic_message: str | None = None
    event_timestamp: str | None = None
    created_at: str

    @classmethod
    def from_orm_item(cls, d: GitHubWebhookDelivery) -> "WebhookDeliveryOut":
        return cls(
            id=d.id,
            delivery_id=d.delivery_id,
            installation_id=d.installation_id,
            github_repo_id=d.github_repo_id,
            repository_full_name=d.repository_full_name,
            event_type=d.event_type,
            actor_login=d.actor_login,
            subject_ref=d.subject_ref,
            source_url=d.source_url,
            payload_sha256=d.payload_sha256,
            content_excerpt=d.content_excerpt,
            signature_verified=d.signature_verified,
            is_untrusted_input=d.is_untrusted_input,
            processing_status=d.processing_status,
            diagnostic_message=d.diagnostic_message,
            event_timestamp=d.event_timestamp.isoformat() if d.event_timestamp else None,
            created_at=d.created_at.isoformat(),
        )


def _meta(request: Request) -> ApiMeta:
    return ApiMeta(request_id=getattr(request.state, "request_id", None))


@webhook_router.post("/webhooks", response_model=ApiResponse[dict])
async def receive_github_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    x_github_event: str | None = Header(default=None, alias="X-GitHub-Event"),
    x_github_delivery: str | None = Header(default=None, alias="X-GitHub-Delivery"),
    x_hub_signature_256: str | None = Header(default=None, alias="X-Hub-Signature-256"),
    db: Session = Depends(get_db),
) -> ApiResponse[dict]:
    raw_body = await request.body()
    result = process_github_webhook(
        db,
        raw_body=raw_body,
        event_name=x_github_event,
        delivery_id=x_github_delivery,
        signature_header=x_hub_signature_256,
    )
    # Internal routing fields: used here, never returned to the webhook caller.
    workspace_id = result.pop("workspace_id", None)
    github_repo_id = result.pop("github_repo_id", None)
    if result["processing_status"] == "processed" and result["event_type"] in AUTO_TRIAGE_EVENTS:
        background_tasks.add_task(
            run_webhook_triage,
            workspace_id=workspace_id,
            github_repo_id=github_repo_id,
            issue_payload=json.loads(raw_body)["issue"],
        )
    return ApiResponse(data=result, meta=_meta(request))


@workspace_router.get("/status", response_model=ApiResponse[dict])
def get_github_status(
    workspace_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[dict]:
    require_workspace_membership(db, principal, workspace_id)
    cfg = get_settings()
    install_url = (
        f"https://github.com/apps/{cfg.github_app_slug}/installations/new"
        if cfg.github_app_slug
        else None
    )
    return ApiResponse(
        data={
            "github_app_configured": cfg.is_github_app_configured,
            "app_slug": cfg.github_app_slug or None,
            "webhook_secret_configured": bool(cfg.github_webhook_secret),
            "encryption_key_configured": bool(cfg.credentials_encryption_key),
            "install_url": install_url,
            "direct_execution_enabled": False,
            "untrusted_content_policy": (
                "All GitHub issue, pull request, and comment content is treated strictly as "
                "untrusted external input and cannot directly trigger privileged actions."
            ),
        },
        meta=_meta(request),
    )


@workspace_router.post(
    "/installations/connect",
    response_model=ApiResponse[InstallationOut],
    status_code=status.HTTP_201_CREATED,
)
def connect_installation(
    workspace_id: uuid.UUID,
    payload: InstallationConnectRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[InstallationOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=ADMIN_ROLES)
    cfg = get_settings()
    clean_inst_id = payload.installation_id.strip()
    clean_account_id = payload.account_id.strip()
    clean_account_login = payload.account_login.strip()
    verified_permissions = dict(payload.permissions)

    # H-1: Verify installation actually exists and matches claimed account metadata when App creds are set.
    if cfg.is_github_app_configured:
        remote = fetch_installation_details(installation_id=clean_inst_id, settings=cfg)
        remote_account = remote.get("account") or {}
        remote_acc_id = str(remote_account.get("id") or "")
        remote_acc_login = str(remote_account.get("login") or "")
        if remote_acc_id and remote_acc_id != clean_account_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Provided account_id does not match the GitHub App installation owner.",
            )
        if remote_acc_login and remote_acc_login.lower() != clean_account_login.lower():
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Provided account_login does not match the GitHub App installation owner.",
            )
        if isinstance(remote.get("permissions"), dict):
            verified_permissions = {str(k): str(v) for k, v in remote["permissions"].items()}

    inst = GitHubInstallation(
        workspace_id=workspace_id,
        installation_id=clean_inst_id,
        account_id=clean_account_id,
        account_login=clean_account_login,
        account_type=payload.account_type,
        status="active",
        permissions_json=verified_permissions,
        connected_by_user_id=principal.user_id,
    )
    db.add(inst)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This GitHub installation_id is already bound to a workspace.",
        ) from exc

    append_audit_receipt(
        db,
        workspace_id=workspace_id,
        event_type="github_installation_connected",
        event_ref_type="github_installation",
        event_ref_id=str(inst.id),
        actor_user_id=principal.user_id,
        envelope={
            "installation_id": inst.installation_id,
            "account_login": inst.account_login,
            "account_type": inst.account_type,
        },
    )
    db.flush()
    db.refresh(inst)
    db.commit()
    return ApiResponse(data=InstallationOut.from_orm_item(inst), meta=_meta(request))


@workspace_router.get("/installations", response_model=ApiResponse[list[InstallationOut]])
def list_installations(
    workspace_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[list[InstallationOut]]:
    require_workspace_membership(db, principal, workspace_id)
    rows = (
        db.query(GitHubInstallation)
        .filter(GitHubInstallation.workspace_id == workspace_id)
        .order_by(GitHubInstallation.created_at.desc())
        .all()
    )
    return ApiResponse(data=[InstallationOut.from_orm_item(r) for r in rows], meta=_meta(request))


@workspace_router.post(
    "/installations/{installation_pk_id}/discover-repos",
    response_model=ApiResponse[list[RepoConnectionOut]],
)
def discover_installation_repos(
    workspace_id: uuid.UUID,
    installation_pk_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[list[RepoConnectionOut]]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=ADMIN_ROLES)
    inst = get_workspace_record(db, GitHubInstallation, workspace_id, installation_pk_id)
    if inst is None:
        raise HTTPException(status_code=404, detail="GitHub installation not found.")
    if inst.status != "active":
        raise HTTPException(status_code=409, detail=f"Installation is '{inst.status}'.")

    cfg = get_settings()
    repos, access_token, exp = fetch_installation_repositories(
        installation_id=inst.installation_id,
        settings=cfg,
    )
    if cfg.credentials_encryption_key:
        inst.encrypted_access_token = encrypt_secret(access_token, cfg.credentials_encryption_key)
        inst.token_expires_at = exp

    synced: list[GitHubRepositoryConnection] = []
    for r in repos:
        gh_repo_id = str(r.get("id"))
        full_name = str(r.get("full_name") or "")
        if not gh_repo_id or not full_name:
            continue
        conn = (
            db.query(GitHubRepositoryConnection)
            .filter(
                GitHubRepositoryConnection.workspace_id == workspace_id,
                GitHubRepositoryConnection.github_repo_id == gh_repo_id,
            )
            .first()
        )
        if conn is None:
            conn = GitHubRepositoryConnection(
                workspace_id=workspace_id,
                installation_pk_id=inst.id,
                github_repo_id=gh_repo_id,
                full_name=full_name,
                default_branch=str(r.get("default_branch") or "main"),
                is_private=bool(r.get("private", True)),
                is_selected=False,
                status="connected",
            )
            db.add(conn)
        else:
            conn.full_name = full_name
            conn.default_branch = str(r.get("default_branch") or "main")
            conn.is_private = bool(r.get("private", True))
            conn.status = "connected"
        synced.append(conn)
    db.flush()
    for c in synced:
        db.refresh(c)
    db.commit()
    return ApiResponse(data=[RepoConnectionOut.from_orm_item(c) for c in synced], meta=_meta(request))


@workspace_router.post(
    "/installations/{installation_pk_id}/disconnect",
    response_model=ApiResponse[InstallationOut],
)
def disconnect_installation(
    workspace_id: uuid.UUID,
    installation_pk_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[InstallationOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=ADMIN_ROLES)
    inst = get_workspace_record(db, GitHubInstallation, workspace_id, installation_pk_id)
    if inst is None:
        raise HTTPException(status_code=404, detail="GitHub installation not found.")
    inst.status = "disconnected"
    inst.encrypted_access_token = None
    inst.disconnected_at = datetime.now(timezone.utc)
    conns = (
        db.query(GitHubRepositoryConnection)
        .filter(
            GitHubRepositoryConnection.workspace_id == workspace_id,
            GitHubRepositoryConnection.installation_pk_id == inst.id,
        )
        .all()
    )
    for c in conns:
        c.status = "disconnected"
        c.is_selected = False

    append_audit_receipt(
        db,
        workspace_id=workspace_id,
        event_type="github_installation_disconnected",
        event_ref_type="github_installation",
        event_ref_id=str(inst.id),
        actor_user_id=principal.user_id,
        envelope={"installation_id": inst.installation_id, "account_login": inst.account_login},
    )
    db.flush()
    db.refresh(inst)
    db.commit()
    return ApiResponse(data=InstallationOut.from_orm_item(inst), meta=_meta(request))


@workspace_router.get("/repositories", response_model=ApiResponse[list[RepoConnectionOut]])
def list_repo_connections(
    workspace_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[list[RepoConnectionOut]]:
    require_workspace_membership(db, principal, workspace_id)
    rows = (
        db.query(GitHubRepositoryConnection)
        .filter(GitHubRepositoryConnection.workspace_id == workspace_id)
        .order_by(GitHubRepositoryConnection.full_name.asc())
        .all()
    )
    return ApiResponse(data=[RepoConnectionOut.from_orm_item(r) for r in rows], meta=_meta(request))


@workspace_router.post(
    "/repositories/{conn_id}/toggle",
    response_model=ApiResponse[RepoConnectionOut],
)
def toggle_repo_selection(
    workspace_id: uuid.UUID,
    conn_id: uuid.UUID,
    request: Request,
    selected: bool = Query(...),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[RepoConnectionOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=ADMIN_ROLES)
    conn = get_workspace_record(db, GitHubRepositoryConnection, workspace_id, conn_id)
    if conn is None:
        raise HTTPException(status_code=404, detail="Repository connection not found.")
    inst = get_workspace_record(db, GitHubInstallation, workspace_id, conn.installation_pk_id)
    if inst is None or inst.status != "active":
        raise HTTPException(status_code=409, detail="Parent GitHub installation is not active.")

    conn.is_selected = selected
    conn.status = "connected" if selected else "disconnected"
    if selected and conn.repository_id is None:
        existing_repo = (
            db.query(Repository)
            .filter(
                Repository.workspace_id == workspace_id,
                Repository.full_name == conn.full_name,
            )
            .first()
        )
        if existing_repo is None:
            existing_repo = Repository(
                workspace_id=workspace_id,
                provider="github",
                external_id=conn.github_repo_id,
                full_name=conn.full_name,
                default_branch=conn.default_branch,
                is_private=conn.is_private,
                is_active=True,
            )
            db.add(existing_repo)
            db.flush()
        conn.repository_id = existing_repo.id

    db.flush()
    db.refresh(conn)
    db.commit()
    return ApiResponse(data=RepoConnectionOut.from_orm_item(conn), meta=_meta(request))


@workspace_router.get("/deliveries", response_model=ApiResponse[PaginatedData[WebhookDeliveryOut]])
def list_webhook_deliveries(
    workspace_id: uuid.UUID,
    request: Request,
    event_type: str | None = Query(default=None),
    processing_status: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[PaginatedData[WebhookDeliveryOut]]:
    require_workspace_membership(db, principal, workspace_id)
    q = db.query(GitHubWebhookDelivery).filter(GitHubWebhookDelivery.workspace_id == workspace_id)
    if event_type:
        q = q.filter(GitHubWebhookDelivery.event_type == event_type)
    if processing_status:
        q = q.filter(GitHubWebhookDelivery.processing_status == processing_status)

    items, total = paginate_query(
        q, page=page, page_size=page_size, order_by_col=GitHubWebhookDelivery.created_at
    )
    return ApiResponse(
        data=PaginatedData(
            items=[WebhookDeliveryOut.from_orm_item(i) for i in items],
            total=total,
            page=page,
            page_size=page_size,
        ),
        meta=_meta(request),
    )
