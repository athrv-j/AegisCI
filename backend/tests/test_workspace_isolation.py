"""Multi-tenant workspace isolation and authorization guard tests."""

from __future__ import annotations

import uuid
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

from app.api.deps import get_current_principal
from app.core.security import AuthenticatedPrincipal, require_workspace_membership
from app.models.enums import WorkspaceRole
from app.models.identity import WorkspaceMember


def _mock_db_with_membership(member: WorkspaceMember | None) -> MagicMock:
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = member
    return db


def test_unauthenticated_principal_fails_closed() -> None:
    with pytest.raises(HTTPException) as exc:
        get_current_principal(authorization=None, db=MagicMock())
    assert exc.value.status_code == 401


def test_cross_workspace_access_denied() -> None:
    principal = AuthenticatedPrincipal(user_id=uuid.uuid4(), email="user@example.com")
    other_workspace_id = uuid.uuid4()
    db = _mock_db_with_membership(None)

    with pytest.raises(HTTPException) as exc:
        require_workspace_membership(db, principal, other_workspace_id)
    assert exc.value.status_code == 403


def test_insufficient_role_denied() -> None:
    workspace_id = uuid.uuid4()
    user_id = uuid.uuid4()
    member = WorkspaceMember(
        id=uuid.uuid4(),
        workspace_id=workspace_id,
        user_id=user_id,
        role=WorkspaceRole.VIEWER,
        is_active=True,
    )
    principal = AuthenticatedPrincipal(user_id=user_id, email="viewer@example.com")
    db = _mock_db_with_membership(member)

    with pytest.raises(HTTPException) as exc:
        require_workspace_membership(
            db,
            principal,
            workspace_id,
            allowed_roles=(WorkspaceRole.OWNER, WorkspaceRole.ADMIN),
        )
    assert exc.value.status_code == 403


def test_valid_member_binds_rls_workspace_context() -> None:
    workspace_id = uuid.uuid4()
    user_id = uuid.uuid4()
    member = WorkspaceMember(
        id=uuid.uuid4(),
        workspace_id=workspace_id,
        user_id=user_id,
        role=WorkspaceRole.OWNER,
        is_active=True,
    )
    principal = AuthenticatedPrincipal(user_id=user_id, email="owner@example.com")
    db = _mock_db_with_membership(member)

    result = require_workspace_membership(
        db,
        principal,
        workspace_id,
        allowed_roles=(WorkspaceRole.OWNER, WorkspaceRole.ADMIN),
    )
    assert result is member
    assert db.execute.call_count == 2  # user RLS context + workspace RLS context
