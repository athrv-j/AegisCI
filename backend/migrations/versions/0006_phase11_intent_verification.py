"""Phase 11: intent_verifications table with FORCE ROW LEVEL SECURITY.

Revision ID: 0006_phase11_intent_verification
Revises: 0005_phase10_provenance
Create Date: 2026-12-22
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006_phase11_intent_verification"
down_revision: Union[str, None] = "0005_phase10_provenance"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    outcome_enum = postgresql.ENUM(
        "VERIFIED",
        "UNJUSTIFIED",
        "CONTRADICTED",
        "UNVERIFIABLE",
        "REVIEW_REQUIRED",
        name="intent_verification_outcome",
        create_type=True,
    )
    outcome_enum.create(op.get_bind(), checkfirst=True)
    outcome_enum_col = postgresql.ENUM(
        "VERIFIED",
        "UNJUSTIFIED",
        "CONTRADICTED",
        "UNVERIFIABLE",
        "REVIEW_REQUIRED",
        name="intent_verification_outcome",
        create_type=False,
    )

    op.create_table(
        "intent_verifications",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "proposal_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("action_proposals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "contract_version_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("contract_versions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("outcome", outcome_enum_col, nullable=False),
        sa.Column("contract_compatibility", sa.String(length=40), nullable=False),
        sa.Column("task_intent_compatibility", sa.String(length=40), nullable=False),
        sa.Column("provenance_completeness", sa.String(length=24), nullable=False),
        sa.Column("uncertainty", sa.String(length=24), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column(
            "checks_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "failed_checks_json",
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
        sa.Column(
            "advisory_json",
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
    op.create_index("ix_intent_verifications_workspace_id", "intent_verifications", ["workspace_id"])
    op.create_index("ix_intent_verifications_proposal_id", "intent_verifications", ["proposal_id"])
    op.create_index(
        "ix_intent_verifications_contract_version_id",
        "intent_verifications",
        ["contract_version_id"],
    )
    op.create_index(
        "ix_intent_verifications_workspace_outcome_created",
        "intent_verifications",
        ["workspace_id", "outcome", "created_at"],
    )

    op.execute('ALTER TABLE "intent_verifications" ENABLE ROW LEVEL SECURITY')
    op.execute(
        """
        CREATE POLICY "intent_verifications_workspace_isolation"
        ON "intent_verifications"
        USING (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid)
        WITH CHECK (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid)
        """
    )
    op.execute('ALTER TABLE "intent_verifications" FORCE ROW LEVEL SECURITY')


def downgrade() -> None:
    op.execute('DROP POLICY IF EXISTS "intent_verifications_workspace_isolation" ON "intent_verifications"')
    op.execute('ALTER TABLE "intent_verifications" NO FORCE ROW LEVEL SECURITY')
    op.execute('ALTER TABLE "intent_verifications" DISABLE ROW LEVEL SECURITY')
    op.drop_table("intent_verifications")
    postgresql.ENUM(name="intent_verification_outcome").drop(op.get_bind(), checkfirst=True)
