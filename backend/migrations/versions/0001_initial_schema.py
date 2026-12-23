"""Initial AegisCI schema (14 tables + indexes + PostgreSQL RLS policies).

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-21
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

WORKSPACE_SCOPED_TABLES = [
    "workspace_members",
    "agents",
    "repositories",
    "intent_contracts",
    "contract_versions",
    "policy_rules",
    "action_proposals",
    "provenance_records",
    "security_decisions",
    "approval_requests",
    "audit_receipts",
    "integration_connections",
]


def _uuid_pk() -> sa.Column:
    return sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False)


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    ]


def _workspace_fk() -> sa.Column:
    return sa.Column(
        "workspace_id",
        postgresql.UUID(as_uuid=True),
        sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )


def upgrade() -> None:
    workspace_role = postgresql.ENUM(
        "owner", "admin", "reviewer", "member", "viewer", name="workspace_role", create_type=True
    )
    contract_status = postgresql.ENUM(
        "draft", "active", "superseded", "revoked", name="contract_status", create_type=True
    )
    policy_action = postgresql.ENUM(
        "allow", "deny", "escalate", name="policy_action", create_type=True
    )
    policy_severity = postgresql.ENUM(
        "critical", "high", "medium", "low", name="policy_severity", create_type=True
    )
    proposal_status = postgresql.ENUM(
        "pending", "verified", "blocked", "escalated", "executed",
        name="proposal_status",
        create_type=True,
    )
    verdict_type = postgresql.ENUM(
        "allow", "deny", "escalate", name="verdict_type", create_type=True
    )
    approval_status = postgresql.ENUM(
        "pending", "approved", "rejected", "expired", name="approval_status", create_type=True
    )
    provenance_source_type = postgresql.ENUM(
        "developer_prompt",
        "signed_contract",
        "github_issue",
        "github_pr_comment",
        "repository_file",
        "mcp_tool_output",
        "external_url",
        name="provenance_source_type",
        create_type=True,
    )
    integration_provider = postgresql.ENUM(
        "github", "gitlab", "slack", "webhook", name="integration_provider", create_type=True
    )

    # 1. users
    op.create_table(
        "users",
        _uuid_pk(),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("full_name", sa.String(length=200), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=True),
        sa.Column("avatar_url", sa.String(length=1024), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("is_verified", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    # 2. workspaces
    op.create_table(
        "workspaces",
        _uuid_pk(),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("slug", sa.String(length=120), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        *_timestamps(),
        sa.UniqueConstraint("slug", name="uq_workspaces_slug"),
    )
    op.create_index("ix_workspaces_slug", "workspaces", ["slug"], unique=True)

    # 3. workspace_members
    op.create_table(
        "workspace_members",
        _uuid_pk(),
        _workspace_fk(),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", workspace_role, nullable=False, server_default="member"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        *_timestamps(),
        sa.UniqueConstraint("workspace_id", "user_id", name="uq_workspace_members_workspace_user"),
    )
    op.create_index("ix_workspace_members_workspace_id", "workspace_members", ["workspace_id"])
    op.create_index("ix_workspace_members_user_id", "workspace_members", ["user_id"])
    op.create_index(
        "ix_workspace_members_user_workspace", "workspace_members", ["user_id", "workspace_id"]
    )

    # 4. agents
    op.create_table(
        "agents",
        _uuid_pk(),
        _workspace_fk(),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("slug", sa.String(length=120), nullable=False),
        sa.Column("provider", sa.String(length=80), nullable=False, server_default="custom"),
        sa.Column("model_identifier", sa.String(length=160), nullable=True),
        sa.Column("public_key_fingerprint", sa.String(length=128), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "metadata_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        *_timestamps(),
        sa.UniqueConstraint("workspace_id", "slug", name="uq_agents_workspace_slug"),
    )
    op.create_index("ix_agents_workspace_id", "agents", ["workspace_id"])
    op.create_index("ix_agents_slug", "agents", ["slug"])

    # 5. repositories
    op.create_table(
        "repositories",
        _uuid_pk(),
        _workspace_fk(),
        sa.Column("provider", sa.String(length=40), nullable=False, server_default="github"),
        sa.Column("external_id", sa.String(length=128), nullable=True),
        sa.Column("full_name", sa.String(length=255), nullable=False),
        sa.Column("default_branch", sa.String(length=120), nullable=False, server_default="main"),
        sa.Column("is_private", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        *_timestamps(),
        sa.UniqueConstraint("workspace_id", "full_name", name="uq_repositories_workspace_full_name"),
    )
    op.create_index("ix_repositories_workspace_id", "repositories", ["workspace_id"])
    op.create_index("ix_repositories_external_id", "repositories", ["external_id"])
    op.create_index("ix_repositories_full_name", "repositories", ["full_name"])

    # 6. intent_contracts
    op.create_table(
        "intent_contracts",
        _uuid_pk(),
        _workspace_fk(),
        sa.Column(
            "repository_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("repositories.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "owner_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("title", sa.String(length=240), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", contract_status, nullable=False, server_default="draft"),
        sa.Column("max_drift_score", sa.Integer(), nullable=False, server_default="25"),
        sa.Column("current_version_number", sa.Integer(), nullable=False, server_default="1"),
        *_timestamps(),
        sa.UniqueConstraint("workspace_id", "code", name="uq_intent_contracts_workspace_code"),
    )
    op.create_index("ix_intent_contracts_workspace_id", "intent_contracts", ["workspace_id"])
    op.create_index("ix_intent_contracts_repository_id", "intent_contracts", ["repository_id"])
    op.create_index(
        "ix_intent_contracts_workspace_status", "intent_contracts", ["workspace_id", "status"]
    )

    # 7. contract_versions
    op.create_table(
        "contract_versions",
        _uuid_pk(),
        _workspace_fk(),
        sa.Column(
            "contract_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("intent_contracts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column(
            "allowed_paths",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "forbidden_paths",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "allowed_tools",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "scope_constraints",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("content_sha256", sa.String(length=64), nullable=True),
        sa.Column(
            "signed_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("signed_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.UniqueConstraint(
            "contract_id", "version_number", name="uq_contract_versions_contract_version"
        ),
    )
    op.create_index("ix_contract_versions_workspace_id", "contract_versions", ["workspace_id"])
    op.create_index("ix_contract_versions_contract_id", "contract_versions", ["contract_id"])
    op.create_index("ix_contract_versions_content_sha256", "contract_versions", ["content_sha256"])

    # 8. policy_rules
    op.create_table(
        "policy_rules",
        _uuid_pk(),
        _workspace_fk(),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("action", policy_action, nullable=False),
        sa.Column("severity", policy_severity, nullable=False, server_default="high"),
        sa.Column("expression", sa.Text(), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        *_timestamps(),
        sa.UniqueConstraint("workspace_id", "code", name="uq_policy_rules_workspace_code"),
    )
    op.create_index("ix_policy_rules_workspace_id", "policy_rules", ["workspace_id"])
    op.create_index(
        "ix_policy_rules_workspace_enabled", "policy_rules", ["workspace_id", "is_enabled"]
    )

    # 9. action_proposals
    op.create_table(
        "action_proposals",
        _uuid_pk(),
        _workspace_fk(),
        sa.Column(
            "agent_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("agents.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "repository_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("repositories.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "contract_version_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("contract_versions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("tool_name", sa.String(length=120), nullable=False),
        sa.Column("target_path", sa.String(length=1024), nullable=True),
        sa.Column("summary", sa.String(length=500), nullable=False),
        sa.Column(
            "payload_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("status", proposal_status, nullable=False, server_default="pending"),
        sa.Column("external_ref", sa.String(length=160), nullable=True),
        *_timestamps(),
    )
    op.create_index("ix_action_proposals_workspace_id", "action_proposals", ["workspace_id"])
    op.create_index("ix_action_proposals_agent_id", "action_proposals", ["agent_id"])
    op.create_index("ix_action_proposals_repository_id", "action_proposals", ["repository_id"])
    op.create_index(
        "ix_action_proposals_contract_version_id", "action_proposals", ["contract_version_id"]
    )
    op.create_index("ix_action_proposals_external_ref", "action_proposals", ["external_ref"])
    op.create_index(
        "ix_action_proposals_workspace_status_created",
        "action_proposals",
        ["workspace_id", "status", "created_at"],
    )

    # 10. provenance_records
    op.create_table(
        "provenance_records",
        _uuid_pk(),
        _workspace_fk(),
        sa.Column(
            "proposal_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("action_proposals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source_type", provenance_source_type, nullable=False),
        sa.Column("source_ref", sa.String(length=512), nullable=False),
        sa.Column("is_trusted", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("content_sha256", sa.String(length=64), nullable=True),
        sa.Column(
            "attributes_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        *_timestamps(),
    )
    op.create_index("ix_provenance_records_workspace_id", "provenance_records", ["workspace_id"])
    op.create_index("ix_provenance_records_proposal_id", "provenance_records", ["proposal_id"])
    op.create_index(
        "ix_provenance_records_proposal_trusted",
        "provenance_records",
        ["proposal_id", "is_trusted"],
    )

    # 11. security_decisions
    op.create_table(
        "security_decisions",
        _uuid_pk(),
        _workspace_fk(),
        sa.Column(
            "proposal_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("action_proposals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "policy_rule_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("policy_rules.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("verdict", verdict_type, nullable=False),
        sa.Column("drift_score", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column(
            "check_results_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        *_timestamps(),
    )
    op.create_index("ix_security_decisions_workspace_id", "security_decisions", ["workspace_id"])
    op.create_index("ix_security_decisions_proposal_id", "security_decisions", ["proposal_id"])
    op.create_index("ix_security_decisions_policy_rule_id", "security_decisions", ["policy_rule_id"])
    op.create_index(
        "ix_security_decisions_workspace_verdict_created",
        "security_decisions",
        ["workspace_id", "verdict", "created_at"],
    )

    # 12. approval_requests
    op.create_table(
        "approval_requests",
        _uuid_pk(),
        _workspace_fk(),
        sa.Column(
            "decision_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("security_decisions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "requested_from_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "resolved_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("status", approval_status, nullable=False, server_default="pending"),
        sa.Column("resolution_note", sa.Text(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
    )
    op.create_index("ix_approval_requests_workspace_id", "approval_requests", ["workspace_id"])
    op.create_index("ix_approval_requests_decision_id", "approval_requests", ["decision_id"])
    op.create_index(
        "ix_approval_requests_workspace_status", "approval_requests", ["workspace_id", "status"]
    )

    # 13. audit_receipts
    op.create_table(
        "audit_receipts",
        _uuid_pk(),
        _workspace_fk(),
        sa.Column(
            "decision_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("security_decisions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("receipt_hash", sa.String(length=64), nullable=False),
        sa.Column("previous_receipt_hash", sa.String(length=64), nullable=True),
        sa.Column(
            "envelope_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("signature", sa.String(length=256), nullable=True),
        *_timestamps(),
        sa.UniqueConstraint("workspace_id", "receipt_hash", name="uq_audit_receipts_workspace_hash"),
    )
    op.create_index("ix_audit_receipts_workspace_id", "audit_receipts", ["workspace_id"])
    op.create_index("ix_audit_receipts_decision_id", "audit_receipts", ["decision_id"])
    op.create_index("ix_audit_receipts_receipt_hash", "audit_receipts", ["receipt_hash"])
    op.create_index(
        "ix_audit_receipts_workspace_created", "audit_receipts", ["workspace_id", "created_at"]
    )

    # 14. integration_connections
    op.create_table(
        "integration_connections",
        _uuid_pk(),
        _workspace_fk(),
        sa.Column("provider", integration_provider, nullable=False),
        sa.Column("display_name", sa.String(length=160), nullable=False),
        sa.Column("external_account_id", sa.String(length=160), nullable=False),
        sa.Column("installation_id", sa.String(length=160), nullable=True),
        sa.Column("webhook_secret_ref", sa.String(length=255), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "config_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.UniqueConstraint(
            "workspace_id",
            "provider",
            "external_account_id",
            name="uq_integrations_workspace_provider_account",
        ),
    )
    op.create_index(
        "ix_integration_connections_workspace_id", "integration_connections", ["workspace_id"]
    )

    # Enable PostgreSQL Row Level Security (RLS) on all workspace-scoped tables
    for table_name in WORKSPACE_SCOPED_TABLES:
        op.execute(f'ALTER TABLE "{table_name}" ENABLE ROW LEVEL SECURITY')
        op.execute(
            f"""
            CREATE POLICY "{table_name}_workspace_isolation"
            ON "{table_name}"
            USING (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid)
            WITH CHECK (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid)
            """
        )


def downgrade() -> None:
    for table_name in reversed(WORKSPACE_SCOPED_TABLES):
        op.execute(f'DROP POLICY IF EXISTS "{table_name}_workspace_isolation" ON "{table_name}"')
        op.execute(f'ALTER TABLE "{table_name}" DISABLE ROW LEVEL SECURITY')

    for table_name in [
        "integration_connections",
        "audit_receipts",
        "approval_requests",
        "security_decisions",
        "provenance_records",
        "action_proposals",
        "policy_rules",
        "contract_versions",
        "intent_contracts",
        "repositories",
        "agents",
        "workspace_members",
        "workspaces",
        "users",
    ]:
        op.drop_table(table_name)

    for enum_name in [
        "integration_provider",
        "provenance_source_type",
        "approval_status",
        "verdict_type",
        "proposal_status",
        "policy_severity",
        "policy_action",
        "contract_status",
        "workspace_role",
    ]:
        postgresql.ENUM(name=enum_name).drop(op.get_bind(), checkfirst=True)
