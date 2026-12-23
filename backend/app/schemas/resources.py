"""Pydantic v2 schemas for Phase 7 workspace-scoped entities."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

from app.models.enums import (
    ApprovalStatus,
    IntegrationProvider,
    PolicyAction,
    PolicySeverity,
    ProposalStatus,
    ProvenanceSourceType,
    VerdictType,
)

T = TypeVar("T")


class PaginatedData(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int


# ── Agents ──
class AgentCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    slug: str = Field(min_length=2, max_length=120, pattern=r"^[a-z0-9][a-z0-9-_]*$")
    provider: str = Field(default="custom", max_length=80)
    model_identifier: str | None = Field(default=None, max_length=160)
    public_key_fingerprint: str | None = Field(default=None, max_length=128)
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class AgentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    provider: str | None = Field(default=None, max_length=80)
    model_identifier: str | None = Field(default=None, max_length=160)
    is_active: bool | None = None
    metadata_json: dict[str, Any] | None = None


class AgentOut(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    slug: str
    provider: str
    model_identifier: str | None = None
    public_key_fingerprint: str | None = None
    capabilities: list[str] = Field(default_factory=list)
    is_active: bool
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ── Repositories ──
class RepositoryCreate(BaseModel):
    provider: str = Field(default="github", max_length=40)
    external_id: str | None = Field(default=None, max_length=128)
    full_name: str = Field(min_length=3, max_length=255, pattern=r"^[^/\s]+/[^/\s]+$")
    default_branch: str = Field(default="main", max_length=120)
    is_private: bool = True


class RepositoryUpdate(BaseModel):
    default_branch: str | None = Field(default=None, max_length=120)
    is_private: bool | None = None
    is_active: bool | None = None


class RepositoryOut(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    provider: str
    external_id: str | None = None
    full_name: str
    default_branch: str
    is_private: bool
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ── Policy Rules ──
class PolicyRuleCreate(BaseModel):
    code: str = Field(min_length=2, max_length=40)
    name: str = Field(min_length=2, max_length=200)
    description: str | None = None
    action: PolicyAction
    severity: PolicySeverity = PolicySeverity.HIGH
    expression: str = Field(min_length=3)
    priority: int = Field(default=100, ge=1, le=10000)
    is_enabled: bool = True


class PolicyRuleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = None
    action: PolicyAction | None = None
    severity: PolicySeverity | None = None
    expression: str | None = Field(default=None, min_length=3)
    priority: int | None = Field(default=None, ge=1, le=10000)
    is_enabled: bool | None = None


class PolicyRuleOut(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    code: str
    name: str
    description: str | None = None
    action: PolicyAction
    severity: PolicySeverity
    expression: str
    priority: int
    is_enabled: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ── Action Proposals ──
class ActionProposalCreate(BaseModel):
    agent_id: uuid.UUID | None = None
    repository_id: uuid.UUID | None = None
    contract_version_id: uuid.UUID | None = None
    tool_name: str = Field(min_length=1, max_length=120)
    target_path: str | None = Field(default=None, max_length=1024)
    summary: str = Field(min_length=2, max_length=500)
    payload_json: dict[str, Any] = Field(default_factory=dict)
    external_ref: str | None = Field(default=None, max_length=160)


class ActionProposalOut(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    agent_id: uuid.UUID | None = None
    repository_id: uuid.UUID | None = None
    contract_version_id: uuid.UUID | None = None
    tool_name: str
    target_path: str | None = None
    summary: str
    payload_json: dict[str, Any]
    status: ProposalStatus
    external_ref: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ── Provenance Records ──
class ProvenanceRecordCreate(BaseModel):
    proposal_id: uuid.UUID
    source_type: ProvenanceSourceType
    source_ref: str = Field(min_length=1, max_length=512)
    is_trusted: bool = False
    content_sha256: str | None = Field(default=None, min_length=64, max_length=64)
    attributes_json: dict[str, Any] = Field(default_factory=dict)


class ProvenanceRecordOut(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    proposal_id: uuid.UUID
    source_type: ProvenanceSourceType
    source_ref: str
    is_trusted: bool
    content_sha256: str | None = None
    attributes_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ── Security Decisions (Read-Only) ──
class SecurityDecisionOut(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    proposal_id: uuid.UUID
    policy_rule_id: uuid.UUID | None = None
    verdict: VerdictType
    drift_score: int
    latency_ms: int | None = None
    reason: str
    check_results_json: list[Any]
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ── Approval Requests ──
class ApprovalRequestCreate(BaseModel):
    decision_id: uuid.UUID
    requested_from_user_id: uuid.UUID | None = None
    expires_at: datetime | None = None


class ApprovalRequestUpdate(BaseModel):
    status: ApprovalStatus
    resolution_note: str | None = None


class ApprovalRequestOut(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    decision_id: uuid.UUID
    requested_from_user_id: uuid.UUID | None = None
    resolved_by_user_id: uuid.UUID | None = None
    status: ApprovalStatus
    resolution_note: str | None = None
    expires_at: datetime | None = None
    resolved_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ── Audit Receipts (Immutable Read-Only) ──
class AuditReceiptOut(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    decision_id: uuid.UUID
    receipt_hash: str
    previous_receipt_hash: str | None = None
    envelope_json: dict[str, Any]
    signature: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Integration Connections (never expose secrets) ──
class IntegrationCreate(BaseModel):
    provider: IntegrationProvider
    display_name: str = Field(min_length=2, max_length=160)
    external_account_id: str = Field(min_length=1, max_length=160)
    installation_id: str | None = Field(default=None, max_length=160)
    webhook_secret_ref: str | None = Field(default=None, max_length=255)
    config_json: dict[str, Any] = Field(default_factory=dict)


class IntegrationUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=2, max_length=160)
    is_active: bool | None = None
    config_json: dict[str, Any] | None = None


class IntegrationOut(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    provider: IntegrationProvider
    display_name: str
    external_account_id: str
    installation_id: str | None = None
    is_active: bool
    config_json: dict[str, Any]
    last_synced_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
