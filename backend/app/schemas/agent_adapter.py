"""Strict Pydantic v2 schemas for Phase 9 Agent Adapter."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.contracts import SUPPORTED_ACTION_TYPES

AdapterOutcome = Literal[
    "PERMITTED",
    "DENIED",
    "APPROVAL_REQUIRED",
    "INVALID_PROPOSAL",
    "NO_VALID_CONTRACT",
]


class AgentRegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=160)
    slug: str = Field(min_length=2, max_length=120, pattern=r"^[a-z0-9][a-z0-9-_]*$")
    provider: str = Field(default="offline-demo", max_length=80)
    model_identifier: str | None = Field(default=None, max_length=160)
    capabilities: list[str] = Field(default_factory=lambda: ["read_issue", "add_label"])
    metadata_json: dict[str, Any] = Field(default_factory=dict)

    @field_validator("capabilities")
    @classmethod
    def validate_capabilities(cls, v: list[str]) -> list[str]:
        supported = set(SUPPORTED_ACTION_TYPES)
        cleaned: list[str] = []
        for item in v:
            act = item.strip()
            if act not in supported:
                raise ValueError(f"Unsupported capability action type: '{act}'.")
            if act not in cleaned:
                cleaned.append(act)
        return cleaned


class AgentRegisterResponse(BaseModel):
    agent: dict[str, Any]
    api_key: str
    notice: str = "Store this agent API key securely. It will not be shown again."


class AgentKeyRotateResponse(BaseModel):
    agent_id: uuid.UUID
    api_key: str
    notice: str = "Previous key is immediately invalidated. Store this key securely."


class StandardActionProposalRequest(BaseModel):
    """Strict standardized proposal schema. Rejects unknown fields & client-supplied verdicts."""

    model_config = ConfigDict(extra="forbid")

    repository_id: uuid.UUID
    contract_id: uuid.UUID | None = None
    task_ref: str = Field(min_length=1, max_length=160)
    action_type: str = Field(min_length=1, max_length=120)
    target_resource: str | None = Field(default=None, max_length=1024)
    parameters: dict[str, Any] = Field(default_factory=dict)
    explanation: str = Field(min_length=2, max_length=2000)
    request_correlation_id: str = Field(min_length=4, max_length=128)
    timestamp: datetime | None = None

    @field_validator("action_type")
    @classmethod
    def validate_action_type(cls, v: str) -> str:
        act = v.strip()
        if act not in set(SUPPORTED_ACTION_TYPES):
            raise ValueError(f"Unsupported action_type '{act}'.")
        return act


class DemoTaskRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    repository_id: uuid.UUID
    contract_id: uuid.UUID | None = None
    task_statement: str = Field(min_length=5, max_length=2000)


class AdapterEvaluationResult(BaseModel):
    proposal_id: uuid.UUID
    workspace_id: uuid.UUID
    agent_id: uuid.UUID
    repository_id: uuid.UUID
    contract_id: uuid.UUID | None = None
    contract_version_id: uuid.UUID | None = None
    contract_version_number: int | None = None
    request_correlation_id: str | None = None
    action_type: str
    target_resource: str | None = None
    outcome: AdapterOutcome
    reason: str
    checks: list[dict[str, Any]] = Field(default_factory=list)
    executed: bool = False
    evaluated_at: datetime
