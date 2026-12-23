"""Shared FastAPI dependencies for DB sessions, JWT auth, and workspace authorization."""

from __future__ import annotations

import uuid

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.core.security import (
    AuthenticatedPrincipal,
    decode_access_token,
    require_workspace_membership,
    set_user_rls_context,
)
from app.database.connection import get_db
from app.models.enums import WorkspaceRole
from app.models.identity import User, WorkspaceMember


def get_current_principal(
    authorization: str | None = Header(default=None, alias="Authorization"),
    db: Session = Depends(get_db),
) -> AuthenticatedPrincipal:
    """Validate Bearer JWT access token, confirm active user in Neon, and bind RLS user context."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = authorization.split(" ", 1)[1].strip()
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    principal = decode_access_token(token)
    user = db.query(User).filter(User.id == principal.user_id, User.is_active.is_(True)).first()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials are no longer valid.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    set_user_rls_context(db, user.id)
    return AuthenticatedPrincipal(user_id=user.id, email=user.email)


def get_authorized_workspace_member(
    x_workspace_id: uuid.UUID = Header(..., alias="X-Workspace-Id"),
    db: Session = Depends(get_db),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    allowed_roles: tuple[WorkspaceRole, ...] | None = None,
) -> WorkspaceMember:
    """Authorize caller membership against the requested workspace."""
    return require_workspace_membership(
        db=db,
        principal=principal,
        workspace_id=x_workspace_id,
        allowed_roles=allowed_roles,
    )
