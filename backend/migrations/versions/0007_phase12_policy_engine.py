"""Phase 12: Deterministic Policy Engine rule conditions, decision provenance, and policy audit logs.

Revision ID: 0007_phase12_policy_engine
Revises: 0006_phase11_intent_verification
Create Date: 2026-12-22
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007_phase12_policy_engine"
down_revision: Union[str, None] = "0006_phase11_intent_verification"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Policy rule structured conditions & versioning
    op.add_column(
        "policy_rules",
        sa.Column(
            "conditions_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.add_column(
        "policy_rules",
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column(
        "policy_rules",
        sa.Column(
            "updated_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )

    # Security decision reproducibility & explicit linkage
    op.add_column(
        "security_decisions",
        sa.Column(
            "contract_version_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("contract_versions.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "security_decisions",
        sa.Column(
            "verification_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("intent_verifications.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "security_decisions",
        sa.Column("policy_version_snapshot", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "security_decisions",
        sa.Column("contract_compatibility", sa.String(length=40), nullable=True),
    )
    op.add_column(
        "security_decisions",
        sa.Column("intent_outcome", sa.String(length=40), nullable=True),
    )
    op.add_column(
        "security_decisions",
        sa.Column(
            "matched_rules_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "security_decisions",
        sa.Column(
            "risk_factors_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "security_decisions",
        sa.Column(
            "inputs_snapshot_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.add_column(
        "security_decisions",
        sa.Column("decision_hash", sa.String(length=64), nullable=True),
    )
    op.create_index("ix_security_decisions_contract_version_id", "security_decisions", ["contract_version_id"])
    op.create_index("ix_security_decisions_verification_id", "security_decisions", ["verification_id"])
    op.create_index("ix_security_decisions_decision_hash", "security_decisions", ["decision_hash"])

    # Policy rule audit trail (append-only, FORCE RLS)
    op.create_table(
        "policy_rule_audit_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "policy_rule_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("policy_rules.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "actor_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("event_type", sa.String(length=40), nullable=False),
        sa.Column("rule_code", sa.String(length=40), nullable=False),
        sa.Column("rule_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "changes_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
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
    )
    op.create_index("ix_policy_rule_audit_logs_workspace_id", "policy_rule_audit_logs", ["workspace_id"])
    op.create_index("ix_policy_rule_audit_logs_policy_rule_id", "policy_rule_audit_logs", ["policy_rule_id"])
    op.create_index("ix_policy_audit_workspace_created", "policy_rule_audit_logs", ["workspace_id", "created_at"])

    op.execute('ALTER TABLE "policy_rule_audit_logs" ENABLE ROW LEVEL SECURITY')
    op.execute(
        """
        CREATE POLICY "policy_rule_audit_logs_workspace_isolation"
        ON "policy_rule_audit_logs"
        USING (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid)
        WITH CHECK (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid)
        """
    )
    op.execute('ALTER TABLE "policy_rule_audit_logs" FORCE ROW LEVEL SECURITY')


def downgrade() -> None:
    op.execute(
        'DROP POLICY IF EXISTS "policy_rule_audit_logs_workspace_isolation" ON "policy_rule_audit_logs"'
    )
    op.execute('ALTER TABLE "policy_rule_audit_logs" NO FORCE ROW LEVEL SECURITY')
    op.execute('ALTER TABLE "policy_rule_audit_logs" DISABLE ROW LEVEL SECURITY')
    op.drop_table("policy_rule_audit_logs")

    op.drop_index("ix_security_decisions_decision_hash", table_name="security_decisions")
    op.drop_index("ix_security_decisions_verification_id", table_name="security_decisions")
    op.drop_index("ix_security_decisions_contract_version_id", table_name="security_decisions")
    for col in (
        "decision_hash",
        "inputs_snapshot_json",
        "risk_factors_json",
        "matched_rules_json",
        "intent_outcome",
        "contract_compatibility",
        "policy_version_snapshot",
        "verification_id",
        "contract_version_id",
    ):
        op.drop_column("security_decisions", col)

    op.drop_column("policy_rules", "updated_by_user_id")
    op.drop_column("policy_rules", "version")
    op.drop_column("policy_rules", "conditions_json")
