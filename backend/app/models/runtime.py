"""Runtime security models: proposals, provenance, decisions, approvals, audit receipts, integrations."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, WorkspaceOwnedMixin
from app.models.enums import (
    ApprovalStatus,
    IntegrationProvider,
    IntentVerificationOutcome,
    ProposalStatus,
    ProvenanceSourceType,
    VerdictType,
)


class ActionProposal(UUIDPrimaryKeyMixin, TimestampMixin, WorkspaceOwnedMixin, Base):
    __tablename__ = "action_proposals"
    __table_args__ = (
        Index("ix_action_proposals_workspace_status_created", "workspace_id", "status", "created_at"),
        UniqueConstraint("workspace_id", "request_id", name="uq_action_proposals_workspace_request_id"),
    )

    agent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("agents.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    repository_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("repositories.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    contract_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("contract_versions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    tool_name: Mapped[str] = mapped_column(String(120), nullable=False)
    target_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    summary: Mapped[str] = mapped_column(String(500), nullable=False)
    payload_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[ProposalStatus] = mapped_column(
        Enum(
            ProposalStatus,
            name="proposal_status",
            native_enum=True,
            values_callable=lambda obj: [e.value for e in obj],
        ),
        nullable=False,
        default=ProposalStatus.PENDING,
    )
    external_ref: Mapped[str | None] = mapped_column(String(160), nullable=True, index=True)
    request_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)


class ProvenanceRecord(UUIDPrimaryKeyMixin, TimestampMixin, WorkspaceOwnedMixin, Base):
    __tablename__ = "provenance_records"
    __table_args__ = (
        Index("ix_provenance_records_proposal_trusted", "proposal_id", "is_trusted"),
        Index("ix_provenance_records_root_seq", "root_record_id", "sequence_number"),
        CheckConstraint(
            "parent_record_id IS NULL OR parent_record_id <> id",
            name="no_self_parent",
        ),
    )

    proposal_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("action_proposals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    agent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("agents.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    parent_record_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("provenance_records.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    root_record_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("provenance_records.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False, default="legacy_event")
    correlation_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    source_type: Mapped[ProvenanceSourceType] = mapped_column(
        Enum(
            ProvenanceSourceType,
            name="provenance_source_type",
            native_enum=True,
            values_callable=lambda obj: [e.value for e in obj],
        ),
        nullable=False,
    )
    source_ref: Mapped[str] = mapped_column(String(512), nullable=False)
    is_trusted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    content_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    attributes_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class SecurityDecision(UUIDPrimaryKeyMixin, TimestampMixin, WorkspaceOwnedMixin, Base):
    __tablename__ = "security_decisions"
    __table_args__ = (
        Index("ix_security_decisions_workspace_verdict_created", "workspace_id", "verdict", "created_at"),
        CheckConstraint("drift_score >= 0 AND drift_score <= 100", name="drift_score_range"),
    )

    proposal_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("action_proposals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    policy_rule_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("policy_rules.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    contract_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("contract_versions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    verification_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("intent_verifications.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    policy_version_snapshot: Mapped[str | None] = mapped_column(String(64), nullable=True)
    contract_compatibility: Mapped[str | None] = mapped_column(String(40), nullable=True)
    intent_outcome: Mapped[str | None] = mapped_column(String(40), nullable=True)
    verdict: Mapped[VerdictType] = mapped_column(
        Enum(
            VerdictType,
            name="verdict_type",
            native_enum=True,
            values_callable=lambda obj: [e.value for e in obj],
        ),
        nullable=False,
    )
    drift_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    check_results_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    matched_rules_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    risk_factors_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    inputs_snapshot_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    decision_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)


class ApprovalRequest(UUIDPrimaryKeyMixin, TimestampMixin, WorkspaceOwnedMixin, Base):
    __tablename__ = "approval_requests"
    __table_args__ = (
        Index("ix_approval_requests_workspace_status", "workspace_id", "status"),
        UniqueConstraint(
            "workspace_id",
            "idempotency_key",
            name="uq_approval_requests_workspace_idempotency",
        ),
    )

    decision_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("security_decisions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    proposal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("action_proposals.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    contract_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("contract_versions.id", ondelete="SET NULL"),
        nullable=True,
    )
    verification_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("intent_verifications.id", ondelete="SET NULL"),
        nullable=True,
    )
    simulation_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("twin_simulation_runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    requested_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    requested_from_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    resolved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    policy_version_snapshot: Mapped[str | None] = mapped_column(String(64), nullable=True)
    action_type: Mapped[str | None] = mapped_column(String(120), nullable=True)
    target_resource: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    requested_parameters_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    evidence_summary_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    binding_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    require_separation_of_duties: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    min_approvers: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    required_roles_json: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=lambda: ["owner", "admin", "reviewer"]
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    status: Mapped[ApprovalStatus] = mapped_column(
        Enum(
            ApprovalStatus,
            name="approval_status",
            native_enum=True,
            values_callable=lambda obj: [e.value for e in obj],
        ),
        nullable=False,
        default=ApprovalStatus.PENDING,
    )
    resolution_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ApprovalEvent(UUIDPrimaryKeyMixin, TimestampMixin, WorkspaceOwnedMixin, Base):
    """Append-only transition & comment history for Phase 16 human approval requests."""

    __tablename__ = "approval_events"
    __table_args__ = (
        Index("ix_approval_events_request_created", "approval_request_id", "created_at"),
    )

    approval_request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("approval_requests.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(24), nullable=True)
    to_status: Mapped[str | None] = mapped_column(String(24), nullable=True)
    note: Mapped[str] = mapped_column(Text, nullable=False)
    details_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class AuditReceipt(UUIDPrimaryKeyMixin, TimestampMixin, WorkspaceOwnedMixin, Base):
    __tablename__ = "audit_receipts"
    __table_args__ = (
        UniqueConstraint("workspace_id", "receipt_hash", name="uq_audit_receipts_workspace_hash"),
        UniqueConstraint("workspace_id", "sequence_number", name="uq_audit_receipts_workspace_seq"),
        Index("ix_audit_receipts_workspace_created", "workspace_id", "created_at"),
        Index("ix_audit_receipts_workspace_seq", "workspace_id", "sequence_number"),
    )

    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    schema_version: Mapped[str] = mapped_column(String(16), nullable=False, default="1.0")
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, default="policy_decision", index=True)
    event_ref_type: Mapped[str] = mapped_column(String(64), nullable=False, default="security_decision")
    event_ref_id: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    decision_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("security_decisions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    proposal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("action_proposals.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    contract_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("contract_versions.id", ondelete="SET NULL"),
        nullable=True,
    )
    verification_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("intent_verifications.id", ondelete="SET NULL"),
        nullable=True,
    )
    simulation_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("twin_simulation_runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    approval_request_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("approval_requests.id", ondelete="SET NULL"),
        nullable=True,
    )
    execution_attempt_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("execution_attempts.id", ondelete="SET NULL"),
        nullable=True,
    )
    policy_version_snapshot: Mapped[str | None] = mapped_column(String(64), nullable=True)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    receipt_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    previous_receipt_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    envelope_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    signature: Mapped[str | None] = mapped_column(String(256), nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    audit_status: Mapped[str] = mapped_column(String(24), nullable=False, default="complete")


class GitHubInstallation(UUIDPrimaryKeyMixin, TimestampMixin, WorkspaceOwnedMixin, Base):
    """Phase 18 GitHub App installation bound to a single AegisCI workspace."""

    __tablename__ = "github_installations"
    __table_args__ = (
        UniqueConstraint("installation_id", name="uq_gh_installations_installation_id"),
        Index("ix_gh_installations_workspace_status", "workspace_id", "status"),
    )

    installation_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    account_id: Mapped[str] = mapped_column(String(64), nullable=False)
    account_login: Mapped[str] = mapped_column(String(160), nullable=False)
    account_type: Mapped[str] = mapped_column(String(32), nullable=False, default="Organization")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    permissions_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    encrypted_access_token: Mapped[str | None] = mapped_column(Text, nullable=True)
    token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    connected_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    disconnected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class GitHubRepositoryConnection(UUIDPrimaryKeyMixin, TimestampMixin, WorkspaceOwnedMixin, Base):
    """Workspace-scoped repository discovered/selected from an authorized GitHub App installation."""

    __tablename__ = "github_repository_connections"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "github_repo_id",
            name="uq_gh_repo_conn_ws_repo_id",
        ),
        Index("ix_gh_repo_conn_ws_status", "workspace_id", "status"),
    )

    installation_pk_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("github_installations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    repository_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("repositories.id", ondelete="SET NULL"),
        nullable=True,
    )
    github_repo_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    default_branch: Mapped[str] = mapped_column(String(120), nullable=False, default="main")
    is_private: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_selected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="connected")


class GitHubWebhookDelivery(UUIDPrimaryKeyMixin, TimestampMixin, WorkspaceOwnedMixin, Base):
    """Verified GitHub webhook delivery record (always treated as untrusted external input)."""

    __tablename__ = "github_webhook_deliveries"
    __table_args__ = (
        UniqueConstraint("delivery_id", name="uq_gh_webhook_delivery_id"),
        Index("ix_gh_webhook_ws_status_created", "workspace_id", "processing_status", "created_at"),
    )

    delivery_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    installation_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    github_repo_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    repository_full_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    event_name: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str | None] = mapped_column(String(64), nullable=True)
    event_type: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    actor_login: Mapped[str | None] = mapped_column(String(160), nullable=True)
    subject_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    content_excerpt: Mapped[str | None] = mapped_column(Text, nullable=True)
    signature_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_untrusted_input: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    processing_status: Mapped[str] = mapped_column(String(36), nullable=False)
    diagnostic_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    proposal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("action_proposals.id", ondelete="SET NULL"),
        nullable=True,
    )
    event_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class IntegrationConnection(UUIDPrimaryKeyMixin, TimestampMixin, WorkspaceOwnedMixin, Base):
    __tablename__ = "integration_connections"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "provider",
            "external_account_id",
            name="uq_integrations_workspace_provider_account",
        ),
    )

    provider: Mapped[IntegrationProvider] = mapped_column(
        Enum(
            IntegrationProvider,
            name="integration_provider",
            native_enum=True,
            values_callable=lambda obj: [e.value for e in obj],
        ),
        nullable=False,
    )
    display_name: Mapped[str] = mapped_column(String(160), nullable=False)
    external_account_id: Mapped[str] = mapped_column(String(160), nullable=False)
    installation_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    webhook_secret_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    config_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class IntentVerification(UUIDPrimaryKeyMixin, TimestampMixin, WorkspaceOwnedMixin, Base):
    """Persisted Phase 11 intent verification result — separate from contract compatibility."""

    __tablename__ = "intent_verifications"
    __table_args__ = (
        Index(
            "ix_intent_verifications_workspace_outcome_created",
            "workspace_id",
            "outcome",
            "created_at",
        ),
    )

    proposal_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("action_proposals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    contract_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("contract_versions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    outcome: Mapped[IntentVerificationOutcome] = mapped_column(
        Enum(
            IntentVerificationOutcome,
            name="intent_verification_outcome",
            native_enum=True,
            values_callable=lambda obj: [e.value for e in obj],
        ),
        nullable=False,
    )
    contract_compatibility: Mapped[str] = mapped_column(String(40), nullable=False)
    task_intent_compatibility: Mapped[str] = mapped_column(String(40), nullable=False)
    provenance_completeness: Mapped[str] = mapped_column(String(24), nullable=False)
    uncertainty: Mapped[str] = mapped_column(String(24), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    checks_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    failed_checks_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    evidence_refs_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    advisory_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class PolicyRuleAuditLog(UUIDPrimaryKeyMixin, TimestampMixin, WorkspaceOwnedMixin, Base):
    """Append-only audit trail for every workspace policy rule change."""

    __tablename__ = "policy_rule_audit_logs"
    __table_args__ = (
        Index("ix_policy_audit_workspace_created", "workspace_id", "created_at"),
    )

    policy_rule_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("policy_rules.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    rule_code: Mapped[str] = mapped_column(String(40), nullable=False)
    rule_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    changes_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class TwinSnapshot(UUIDPrimaryKeyMixin, TimestampMixin, WorkspaceOwnedMixin, Base):
    """Versioned synthetic repository/workspace state snapshot for Phase 13 simulations."""

    __tablename__ = "twin_snapshots"
    __table_args__ = (
        Index("ix_twin_snapshots_workspace_created", "workspace_id", "created_at"),
    )

    repository_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("repositories.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    source: Mapped[str] = mapped_column(String(80), nullable=False, default="manual_synthetic")
    completeness: Mapped[str] = mapped_column(String(24), nullable=False, default="complete")
    state_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    state_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TwinSimulationRun(UUIDPrimaryKeyMixin, TimestampMixin, WorkspaceOwnedMixin, Base):
    """Persisted, side-effect-free simulation run linked to proposal/contract/verification/decision."""

    __tablename__ = "twin_simulation_runs"
    __table_args__ = (
        Index("ix_twin_sim_workspace_status_created", "workspace_id", "status", "created_at"),
    )

    snapshot_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("twin_snapshots.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    proposal_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("action_proposals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    contract_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("contract_versions.id", ondelete="SET NULL"),
        nullable=True,
    )
    verification_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("intent_verifications.id", ondelete="SET NULL"),
        nullable=True,
    )
    decision_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("security_decisions.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    action_type: Mapped[str] = mapped_column(String(120), nullable=False)
    snapshot_completeness: Mapped[str] = mapped_column(String(24), nullable=False)
    uncertainty: Mapped[str] = mapped_column(String(24), nullable=False)
    before_state_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    after_state_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    diff_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    affected_resources_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    consequences_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    assumptions_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    unsupported_effects_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    warnings_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    simulation_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)


class IntentDriftAssessment(UUIDPrimaryKeyMixin, TimestampMixin, WorkspaceOwnedMixin, Base):
    """Persisted, versioned Phase 14 Intent Drift assessment (proposal or sequence scope)."""

    __tablename__ = "intent_drift_assessments"
    __table_args__ = (
        Index("ix_drift_workspace_scope_created", "workspace_id", "scope", "created_at"),
        Index("ix_drift_workspace_severity_created", "workspace_id", "severity", "created_at"),
    )

    scope: Mapped[str] = mapped_column(String(24), nullable=False)
    agent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("agents.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    proposal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("action_proposals.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    repository_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("repositories.id", ondelete="SET NULL"),
        nullable=True,
    )
    contract_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("intent_contracts.id", ondelete="SET NULL"),
        nullable=True,
    )
    contract_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("contract_versions.id", ondelete="SET NULL"),
        nullable=True,
    )
    verification_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("intent_verifications.id", ondelete="SET NULL"),
        nullable=True,
    )
    decision_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("security_decisions.id", ondelete="SET NULL"),
        nullable=True,
    )
    assessment_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    drift_detected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    severity: Mapped[str] = mapped_column(String(24), nullable=False)
    baseline_status: Mapped[str] = mapped_column(String(24), nullable=False)
    baseline_task_ref: Mapped[str | None] = mapped_column(String(512), nullable=True)
    baseline_contract_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sequence_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    proposal_ids_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    observed_facts_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    heuristic_indicators_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    signals_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    evidence_refs_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    assessment_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    assessed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ExecutionAttempt(UUIDPrimaryKeyMixin, TimestampMixin, WorkspaceOwnedMixin, Base):
    """Persisted Phase 15 Controlled Execution Gateway attempt (dry-run or live)."""

    __tablename__ = "execution_attempts"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "idempotency_key",
            name="uq_execution_attempts_workspace_idempotency",
        ),
        Index("ix_exec_attempts_workspace_state_created", "workspace_id", "state", "created_at"),
    )

    proposal_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("action_proposals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    agent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("agents.id", ondelete="SET NULL"),
        nullable=True,
    )
    repository_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("repositories.id", ondelete="SET NULL"),
        nullable=True,
    )
    contract_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("contract_versions.id", ondelete="SET NULL"),
        nullable=True,
    )
    verification_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("intent_verifications.id", ondelete="SET NULL"),
        nullable=True,
    )
    decision_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("security_decisions.id", ondelete="SET NULL"),
        nullable=True,
    )
    simulation_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("twin_simulation_runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    approval_request_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("approval_requests.id", ondelete="SET NULL"),
        nullable=True,
    )
    requested_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    mode: Mapped[str] = mapped_column(String(16), nullable=False, default="dry_run")
    state: Mapped[str] = mapped_column(String(24), nullable=False, default="RECEIVED")
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    executor_name: Mapped[str] = mapped_column(String(80), nullable=False, default="dry_run_noop")
    action_type: Mapped[str] = mapped_column(String(120), nullable=False)
    target_resource: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    parameters_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    gate_checks_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    timeout_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    max_retries: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    attempts_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    executor_confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    outcome_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    result_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ExecutionEvent(UUIDPrimaryKeyMixin, TimestampMixin, WorkspaceOwnedMixin, Base):
    """Append-only state transition timeline event for an execution attempt."""

    __tablename__ = "execution_events"
    __table_args__ = (
        Index("ix_exec_events_attempt_created", "attempt_id", "created_at"),
    )

    attempt_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("execution_attempts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    from_state: Mapped[str | None] = mapped_column(String(24), nullable=True)
    to_state: Mapped[str] = mapped_column(String(24), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    details_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
