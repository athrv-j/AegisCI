"""Phase 14: Intent Drift Detection assessments with FORCE RLS.

Revision ID: 0009_phase14_intent_drift
Revises: 0008_phase13_digital_twin
Create Date: 2026-12-22
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0009_phase14_intent_drift"
down_revision: Union[str, None] = "0008_phase13_digital_twin"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "intent_drift_assessments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("scope", sa.String(length=24), nullable=False),
        sa.Column(
            "agent_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("agents.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "proposal_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("action_proposals.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "repository_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("repositories.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "contract_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("intent_contracts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "contract_version_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("contract_versions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "verification_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("intent_verifications.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "decision_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("security_decisions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("assessment_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("drift_detected", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("severity", sa.String(length=24), nullable=False),
        sa.Column("baseline_status", sa.String(length=24), nullable=False),
        sa.Column("baseline_task_ref", sa.String(length=512), nullable=True),
        sa.Column("baseline_contract_version", sa.Integer(), nullable=True),
        sa.Column("sequence_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "proposal_ids_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "observed_facts_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "heuristic_indicators_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "signals_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "evidence_refs_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("assessment_hash", sa.String(length=64), nullable=False),
        sa.Column("assessed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_intent_drift_assessments_workspace_id", "intent_drift_assessments", ["workspace_id"])
    op.create_index("ix_intent_drift_assessments_agent_id", "intent_drift_assessments", ["agent_id"])
    op.create_index("ix_intent_drift_assessments_proposal_id", "intent_drift_assessments", ["proposal_id"])
    op.create_index("ix_intent_drift_assessments_assessment_hash", "intent_drift_assessments", ["assessment_hash"])
    op.create_index(
        "ix_drift_workspace_scope_created",
        "intent_drift_assessments",
        ["workspace_id", "scope", "created_at"],
    )
    op.create_index(
        "ix_drift_workspace_severity_created",
        "intent_drift_assessments",
        ["workspace_id", "severity", "created_at"],
    )

    op.execute('ALTER TABLE "intent_drift_assessments" ENABLE ROW LEVEL SECURITY')
    op.execute(
        """
        CREATE POLICY "intent_drift_assessments_workspace_isolation"
        ON "intent_drift_assessments"
        USING (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid)
        WITH CHECK (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid)
        """
    )
    op.execute('ALTER TABLE "intent_drift_assessments" FORCE ROW LEVEL SECURITY')


def downgrade() -> None:
    op.execute(
        'DROP POLICY IF EXISTS "intent_drift_assessments_workspace_isolation" ON "intent_drift_assessments"'
    )
    op.execute('ALTER TABLE "intent_drift_assessments" NO FORCE ROW LEVEL SECURITY')
    op.execute('ALTER TABLE "intent_drift_assessments" DISABLE ROW LEVEL SECURITY')
    op.drop_table("intent_drift_assessments")
