"""Explicit typed Pydantic v2 schemas for Phase 8 Intent Contract Engine."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.models.enums import ContractStatus

SUPPORTED_ACTION_TYPES: tuple[str, ...] = (
    "read_issue",
    "add_label",
    "remove_label",
    "comment_issue",
    "read_file",
    "write_file",
    "create_branch",
    "create_pull_request",
    "merge_pull_request",
    "modify_workflow",
    "publish_release",
    "run_shell",
    "db_migrate",
    "db_query",
    "modify_secret",
)


class ParameterConstraint(BaseModel):
    type: Literal["string", "integer", "number", "boolean", "array"]
    required: bool = False
    allowed_values: list[Any] | None = None
    min_value: float | None = None
    max_value: float | None = None
    max_length: int | None = Field(default=None, ge=0)
    pattern: str | None = None


class ApprovalRequirement(BaseModel):
    actions: list[str] = Field(default_factory=list)
    resources: list[str] = Field(default_factory=list)
    min_approvers: int = Field(default=1, ge=1, le=10)
    required_roles: list[str] = Field(default_factory=lambda: ["owner", "admin"])


class RiskLimits(BaseModel):
    max_drift_score: int = Field(default=25, ge=0, le=100)
    max_files_changed: int | None = Field(default=None, ge=1)
    max_lines_changed: int | None = Field(default=None, ge=1)


class ContractVersionSpec(BaseModel):
    allowed_actions: list[str] = Field(default_factory=list)
    denied_actions: list[str] = Field(default_factory=list)
    allowed_resources: list[str] = Field(default_factory=list)
    restricted_resources: list[str] = Field(default_factory=list)
    parameter_constraints: dict[str, ParameterConstraint] = Field(default_factory=dict)
    allow_unexpected_parameters: bool = False
    approval_requirements: ApprovalRequirement = Field(default_factory=ApprovalRequirement)
    risk_limits: RiskLimits = Field(default_factory=RiskLimits)
    expires_at: datetime | None = None


class IntentContractCreateRequest(BaseModel):
    code: str = Field(min_length=2, max_length=40)
    title: str = Field(min_length=2, max_length=240)
    description: str | None = None
    task_statement: str = Field(min_length=5, max_length=4000)
    repository_id: uuid.UUID | None = None
    max_drift_score: int = Field(default=25, ge=0, le=100)
    expires_at: datetime | None = None
    spec: ContractVersionSpec = Field(default_factory=ContractVersionSpec)


class IntentContractUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=240)
    description: str | None = None
    task_statement: str | None = Field(default=None, min_length=5, max_length=4000)
    repository_id: uuid.UUID | None = None
    max_drift_score: int | None = Field(default=None, ge=0, le=100)
    expires_at: datetime | None = None
    spec: ContractVersionSpec | None = None


class ContractVersionCreateRequest(BaseModel):
    spec: ContractVersionSpec | None = None


class ContractImportRequest(BaseModel):
    yaml: str = Field(min_length=1, max_length=20_000)


class ContractDraftRequest(BaseModel):
    task_statement: str = Field(min_length=5, max_length=4000)


class ContractTemplateOut(BaseModel):
    id: str
    title: str
    yaml: str


class ContractYamlOut(BaseModel):
    yaml: str
    notes: list[str] = Field(default_factory=list)


class ContractValidationIssue(BaseModel):
    field: str
    code: str
    message: str


class ContractValidationResult(BaseModel):
    valid: bool
    errors: list[ContractValidationIssue] = Field(default_factory=list)
    warnings: list[ContractValidationIssue] = Field(default_factory=list)
    checked_at: datetime


class ContractVersionOut(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    contract_id: uuid.UUID
    version_number: int
    status: ContractStatus
    allowed_actions: list[str]
    denied_actions: list[str]
    allowed_resources: list[str]
    restricted_resources: list[str]
    parameter_constraints: dict[str, Any]
    approval_requirements: dict[str, Any]
    risk_limits: dict[str, Any]
    scope_constraints: dict[str, Any]
    validation_result_json: dict[str, Any]
    expires_at: datetime | None = None
    is_immutable: bool
    content_sha256: str | None = None
    signed_by_user_id: uuid.UUID | None = None
    signed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class IntentContractOut(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    repository_id: uuid.UUID | None = None
    owner_user_id: uuid.UUID | None = None
    code: str
    title: str
    description: str | None = None
    task_statement: str | None = None
    status: ContractStatus
    max_drift_score: int
    current_version_number: int
    expires_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    active_version: ContractVersionOut | None = None
    latest_version: ContractVersionOut | None = None


class NormalizedActionProposal(BaseModel):
    action_type: str = Field(min_length=1, max_length=120)
    repository_id: uuid.UUID | None = None
    repository_full_name: str | None = None
    resources: list[str] = Field(default_factory=list)
    parameters: dict[str, Any] = Field(default_factory=dict)


class MatchCheckItem(BaseModel):
    check: str
    passed: bool
    detail: str


class ContractMatchResult(BaseModel):
    outcome: Literal["permitted", "denied", "approval_required"]
    reason: str
    contract_id: uuid.UUID
    contract_version_id: uuid.UUID | None = None
    version_number: int | None = None
    checks: list[MatchCheckItem] = Field(default_factory=list)
