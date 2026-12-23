"""Phase 13: Security Digital Twin snapshots and simulation runs with FORCE RLS.

Revision ID: 0008_phase13_digital_twin
Revises: 0007_phase12_policy_engine
Create Date: 2026-12-22
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008_phase13_digital_twin"
down_revision: Union[str, None] = "0007_phase12_policy_engine"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "twin_snapshots",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "repository_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("repositories.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("source", sa.String(length=80), nullable=False, server_default="manual_synthetic"),
        sa.Column("completeness", sa.String(length=24), nullable=False, server_default="complete"),
        sa.Column(
            "state_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("state_sha256", sa.String(length=64), nullable=False),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_twin_snapshots_workspace_id", "twin_snapshots", ["workspace_id"])
    op.create_index("ix_twin_snapshots_repository_id", "twin_snapshots", ["repository_id"])
    op.create_index("ix_twin_snapshots_state_sha256", "twin_snapshots", ["state_sha256"])
    op.create_index("ix_twin_snapshots_workspace_created", "twin_snapshots", ["workspace_id", "created_at"])

    op.create_table(
        "twin_simulation_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "snapshot_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("twin_snapshots.id", ondelete="SET NULL"),
            nullable=True,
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
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("action_type", sa.String(length=120), nullable=False),
        sa.Column("snapshot_completeness", sa.String(length=24), nullable=False),
        sa.Column("uncertainty", sa.String(length=24), nullable=False),
        sa.Column("before_state_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("after_state_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("diff_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("affected_resources_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("consequences_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("assumptions_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("unsupported_effects_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("warnings_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("simulation_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_twin_simulation_runs_workspace_id", "twin_simulation_runs", ["workspace_id"])
    op.create_index("ix_twin_simulation_runs_snapshot_id", "twin_simulation_runs", ["snapshot_id"])
    op.create_index("ix_twin_simulation_runs_proposal_id", "twin_simulation_runs", ["proposal_id"])
    op.create_index("ix_twin_simulation_runs_simulation_hash", "twin_simulation_runs", ["simulation_hash"])
    op.create_index(
        "ix_twin_sim_workspace_status_created",
        "twin_simulation_runs",
        ["workspace_id", "status", "created_at"],
    )

    for tbl in ("twin_snapshots", "twin_simulation_runs"):
        op.execute(f'ALTER TABLE "{tbl}" ENABLE ROW LEVEL SECURITY')
        op.execute(
            f"""
            CREATE POLICY "{tbl}_workspace_isolation"
            ON "{tbl}"
            USING (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid)
            WITH CHECK (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid)
            """
        )
        op.execute(f'ALTER TABLE "{tbl}" FORCE ROW LEVEL SECURITY')


def downgrade() -> None:
    for tbl in ("twin_simulation_runs", "twin_snapshots"):
        op.execute(f'DROP POLICY IF EXISTS "{tbl}_workspace_isolation" ON "{tbl}"')
        op.execute(f'ALTER TABLE "{tbl}" NO FORCE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{tbl}" DISABLE ROW LEVEL SECURITY')
        op.drop_table(tbl)
