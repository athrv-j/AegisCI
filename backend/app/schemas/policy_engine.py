"""Strict Pydantic v2 schemas for Phase 12 Deterministic Policy Engine."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import PolicyAction, PolicySeverity, VerdictType


class ParameterCondition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    required: bool = False
    equals: Any = None
    not_equals: Any = None
    allowed_values: list[Any] | None = None
    min_value: float | None = None
    max_value: float | None = None
    contains: str | None = None
    matches: str | None = None


class PolicyConditions(BaseModel):
    """Structured deterministic matching conditions for a workspace policy rule."""

    model_config = ConfigDict(extra="forbid")

    actions: list[str] = Field(default_factory=list)
    resources: list[str] = Field(default_factory=list)
    repositories: list[str] = Field(default_factory=list)
    parameters: dict[str, ParameterCondition] = Field(default_factory=dict)
    intent_outcomes: list[str] = Field(default_factory=list)
    contract_compatibilities: list[str] = Field(default_factory=list)
    min_risk_score: int | None = Field(default=None, ge=0, le=100)
    require_trusted_provenance: bool | None = None


class PolicyRuleEngineCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=2, max_length=40)
    name: str = Field(min_length=2, max_length=200)
    description: str | None = None
    action: PolicyAction
    severity: PolicySeverity = PolicySeverity.HIGH
    expression: str = Field(default="", max_length=2000)
    conditions: PolicyConditions = Field(default_factory=PolicyConditions)
    priority: int = Field(default=100, ge=1, le=10000)
    is_enabled: bool = True


class PolicyRuleEngineUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = None
    action: PolicyAction | None = None
    severity: PolicySeverity | None = None
    expression: str | None = Field(default=None, max_length=2000)
    conditions: PolicyConditions | None = None
    priority: int | None = Field(default=None, ge=1, le=10000)
    is_enabled: bool | None = None


class PolicyRuleEngineOut(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    code: str
    name: str
    description: str | None = None
    action: PolicyAction
    severity: PolicySeverity
    expression: str
    conditions: dict[str, Any]
    version: int
    priority: int
    is_enabled: bool
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_orm_rule(cls, r: Any) -> "PolicyRuleEngineOut":
        return cls(
            id=r.id,
            workspace_id=r.workspace_id,
            code=r.code,
            name=r.name,
            description=r.description,
            action=r.action,
            severity=r.severity,
            expression=r.expression,
            conditions=r.conditions_json or {},
            version=r.version,
            priority=r.priority,
            is_enabled=r.is_enabled,
            created_at=r.created_at,
            updated_at=r.updated_at,
        )


class PolicyValidationIssue(BaseModel):
    field: str
    code: str
    message: str


class PolicyRuleValidationResult(BaseModel):
    valid: bool
    errors: list[PolicyValidationIssue] = Field(default_factory=list)
    warnings: list[PolicyValidationIssue] = Field(default_factory=list)
    checked_at: datetime


class PolicyRuleAuditOut(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    policy_rule_id: uuid.UUID | None = None
    actor_user_id: uuid.UUID | None = None
    event_type: str
    rule_code: str
    rule_version: int
    changes: dict[str, Any]
    created_at: datetime

    @classmethod
    def from_orm_audit(cls, r: Any) -> "PolicyRuleAuditOut":
        return cls(
            id=r.id,
            workspace_id=r.workspace_id,
            policy_rule_id=r.policy_rule_id,
            actor_user_id=r.actor_user_id,
            event_type=r.event_type,
            rule_code=r.rule_code,
            rule_version=r.rule_version,
            changes=r.changes_json or {},
            created_at=r.created_at,
        )


class PolicyDecisionOut(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    proposal_id: uuid.UUID
    policy_rule_id: uuid.UUID | None = None
    contract_version_id: uuid.UUID | None = None
    verification_id: uuid.UUID | None = None
    policy_version_snapshot: str | None = None
    contract_compatibility: str | None = None
    intent_outcome: str | None = None
    verdict: VerdictType
    risk_score: int
    latency_ms: int | None = None
    reason: str
    matched_rules: list[dict[str, Any]]
    risk_factors: list[dict[str, Any]]
    checks: list[dict[str, Any]]
    inputs_snapshot: dict[str, Any]
    decision_hash: str | None = None
    executed: Literal[False] = False
    decided_at: datetime

    @classmethod
    def from_orm_decision(cls, r: Any) -> "PolicyDecisionOut":
        return cls(
            id=r.id,
            workspace_id=r.workspace_id,
            proposal_id=r.proposal_id,
            policy_rule_id=r.policy_rule_id,
            contract_version_id=r.contract_version_id,
            verification_id=r.verification_id,
            policy_version_snapshot=r.policy_version_snapshot,
            contract_compatibility=r.contract_compatibility,
            intent_outcome=r.intent_outcome,
            verdict=r.verdict,
            risk_score=r.drift_score,
            latency_ms=r.latency_ms,
            reason=r.reason,
            matched_rules=r.matched_rules_json or [],
            risk_factors=r.risk_factors_json or [],
            checks=r.check_results_json or [],
            inputs_snapshot=r.inputs_snapshot_json or {},
            decision_hash=r.decision_hash,
            executed=False,
            decided_at=r.created_at,
        )
