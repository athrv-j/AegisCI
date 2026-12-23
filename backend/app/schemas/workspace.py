"""Pydantic schemas for multi-tenant workspaces and RBAC membership."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.models.enums import WorkspaceRole

PHASE6_ASSIGNABLE_ROLES = {
    WorkspaceRole.OWNER,
    WorkspaceRole.ADMIN,
    WorkspaceRole.DEVELOPER,
    WorkspaceRole.VIEWER,
}


class WorkspaceCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    description: str | None = Field(default=None, max_length=500)

    @field_validator("name")
    @classmethod
    def clean_name(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("Workspace name must be at least 2 characters.")
        return cleaned


class WorkspaceResponse(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    description: str | None = None
    is_active: bool
    role: WorkspaceRole
    created_at: datetime


class WorkspaceMemberAddRequest(BaseModel):
    email: str
    role: WorkspaceRole = WorkspaceRole.DEVELOPER

    @field_validator("email")
    @classmethod
    def clean_email(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if "@" not in cleaned or "." not in cleaned.split("@", 1)[-1]:
            raise ValueError("Enter a valid email address.")
        return cleaned

    @field_validator("role")
    @classmethod
    def validate_role(cls, v: WorkspaceRole) -> WorkspaceRole:
        if v not in PHASE6_ASSIGNABLE_ROLES:
            raise ValueError("Role must be one of: owner, admin, developer, viewer.")
        return v


class WorkspaceMemberUpdateRequest(BaseModel):
    role: WorkspaceRole

    @field_validator("role")
    @classmethod
    def validate_role(cls, v: WorkspaceRole) -> WorkspaceRole:
        if v not in PHASE6_ASSIGNABLE_ROLES:
            raise ValueError("Role must be one of: owner, admin, developer, viewer.")
        return v


class WorkspaceMemberResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    user_id: uuid.UUID
    email: str
    full_name: str
    role: WorkspaceRole
    is_active: bool
    created_at: datetime
