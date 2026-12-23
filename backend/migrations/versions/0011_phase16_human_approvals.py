"""Phase 16: Human Approval System binding fields, CANCELLED status, and approval_events with FORCE RLS.

Revision ID: 0011_phase16_human_approvals
Revises: 0010_phase15_execution_gateway
Create Date: 2026-12-22
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0011_phase16_human_approvals"
down_revision: Union[str, None] = "0010_phase15_execution_gateway"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add 'cancelled' to approval_status native PostgreSQL enum outside transaction
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE approval_status ADD VALUE IF NOT EXISTS 'cancelled'")

    # Extend approval_requests with immutable bindings & separation-of-duties fields
    op.add_column(
        "approval_requests",
        sa.Column(
            "proposal_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("action_proposals.id", ondelete="CASCADE"),
            nullable=True,
        ),
    )
    op.add_column(
        "approval_requests",
        sa.Column(
            "contract_version_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("contract_versions.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "approval_requests",
        sa.Column(
            "verification_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("intent_verifications.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "approval_requests",
        sa.Column(
            "simulation_run_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("twin_simulation_runs.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "approval_requests",
        sa.Column(
            "requested_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "approval_requests",
        sa.Column("policy_version_snapshot", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "approval_requests",
        sa.Column("action_type", sa.String(length=120), nullable=True),
    )
    op.add_column(
        "approval_requests",
        sa.Column("target_resource", sa.String(length=1024), nullable=True),
    )
    op.add_column(
        "approval_requests",
        sa.Column(
            "requested_parameters_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.add_column(
        "approval_requests",
        sa.Column(
            "evidence_summary_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.add_column(
        "approval_requests",
        sa.Column("binding_sha256", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "approval_requests",
        sa.Column(
            "require_separation_of_duties",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
    )
    op.add_column(
        "approval_requests",
        sa.Column("min_approvers", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column(
        "approval_requests",
        sa.Column(
            "required_roles_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[\"owner\",\"admin\",\"reviewer\"]'::jsonb"),
        ),
    )
    op.add_column(
        "approval_requests",
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
    )
    op.create_index("ix_approval_requests_proposal_id", "approval_requests", ["proposal_id"])
    op.create_index("ix_approval_requests_binding_sha256", "approval_requests", ["binding_sha256"])
    op.create_index("ix_approval_requests_idempotency_key", "approval_requests", ["idempotency_key"])
    op.create_unique_constraint(
        "uq_approval_requests_workspace_idempotency",
        "approval_requests",
        ["workspace_id", "idempotency_key"],
    )

    op.create_table(
        "approval_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "approval_request_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("approval_requests.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "actor_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("event_type", sa.String(length=32), nullable=False),
        sa.Column("from_status", sa.String(length=24), nullable=True),
        sa.Column("to_status", sa.String(length=24), nullable=True),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column(
            "details_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_approval_events_workspace_id", "approval_events", ["workspace_id"])
    op.create_index("ix_approval_events_approval_request_id", "approval_events", ["approval_request_id"])
    op.create_index(
        "ix_approval_events_request_created",
        "approval_events",
        ["approval_request_id", "created_at"],
    )

    op.execute('ALTER TABLE "approval_events" ENABLE ROW LEVEL SECURITY')
    op.execute(
        """
        CREATE POLICY "approval_events_workspace_isolation"
        ON "approval_events"
        USING (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid)
        WITH CHECK (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid)
        """
    )
    op.execute('ALTER TABLE "approval_events" FORCE ROW LEVEL SECURITY')


def downgrade() -> None:
    op.execute('DROP POLICY IF EXISTS "approval_events_workspace_isolation" ON "approval_events"')
    op.execute('ALTER TABLE "approval_events" NO FORCE ROW LEVEL SECURITY')
    op.execute('ALTER TABLE "approval_events" DISABLE ROW LEVEL SECURITY')
    op.drop_table("approval_events")

    op.drop_constraint("uq_approval_requests_workspace_idempotency", "approval_requests", type_="unique")
    op.drop_index("ix_approval_requests_idempotency_key", table_name="approval_requests")
    op.drop_index("ix_approval_requests_binding_sha256", table_name="approval_requests")
    op.drop_index("ix_approval_requests_proposal_id", table_name="approval_requests")
    for col in (
        "idempotency_key",
        "required_roles_json",
        "min_approvers",
        "require_separation_of_duties",
        "binding_sha256",
        "evidence_summary_json",
        "requested_parameters_json",
        "target_resource",
        "action_type",
        "policy_version_snapshot",
        "requested_by_user_id",
        "simulation_run_id",
        "verification_id",
        "contract_version_id",
        "proposal_id",
    ):
        op.drop_column("approval_requests", col)
