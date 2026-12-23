"""Phase 17: Extend audit_receipts for hash-linked tamper-evident receipt chains.

Revision ID: 0012_phase17_audit_receipts
Revises: 0011_phase16_human_approvals
Create Date: 2026-12-22
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0012_phase17_audit_receipts"
down_revision: Union[str, None] = "0011_phase16_human_approvals"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column("audit_receipts", "decision_id", existing_type=postgresql.UUID(as_uuid=True), nullable=True)

    op.add_column("audit_receipts", sa.Column("sequence_number", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("audit_receipts", sa.Column("schema_version", sa.String(length=16), nullable=False, server_default="1.0"))
    op.add_column("audit_receipts", sa.Column("event_type", sa.String(length=64), nullable=False, server_default="policy_decision"))
    op.add_column("audit_receipts", sa.Column("event_ref_type", sa.String(length=64), nullable=False, server_default="security_decision"))
    op.add_column("audit_receipts", sa.Column("event_ref_id", sa.String(length=128), nullable=False, server_default=""))
    op.add_column(
        "audit_receipts",
        sa.Column(
            "proposal_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("action_proposals.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "audit_receipts",
        sa.Column(
            "contract_version_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("contract_versions.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "audit_receipts",
        sa.Column(
            "verification_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("intent_verifications.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "audit_receipts",
        sa.Column(
            "simulation_run_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("twin_simulation_runs.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "audit_receipts",
        sa.Column(
            "approval_request_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("approval_requests.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "audit_receipts",
        sa.Column(
            "execution_attempt_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("execution_attempts.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column("audit_receipts", sa.Column("policy_version_snapshot", sa.String(length=64), nullable=True))
    op.add_column(
        "audit_receipts",
        sa.Column(
            "actor_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "audit_receipts",
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.add_column("audit_receipts", sa.Column("audit_status", sa.String(length=24), nullable=False, server_default="complete"))

    op.create_index("ix_audit_receipts_event_type", "audit_receipts", ["event_type"])
    op.create_index("ix_audit_receipts_proposal_id", "audit_receipts", ["proposal_id"])
    op.create_index("ix_audit_receipts_workspace_seq", "audit_receipts", ["workspace_id", "sequence_number"])
    op.create_unique_constraint(
        "uq_audit_receipts_workspace_seq",
        "audit_receipts",
        ["workspace_id", "sequence_number"],
    )


def downgrade() -> None:
    op.drop_constraint("uq_audit_receipts_workspace_seq", "audit_receipts", type_="unique")
    op.drop_index("ix_audit_receipts_workspace_seq", table_name="audit_receipts")
    op.drop_index("ix_audit_receipts_proposal_id", table_name="audit_receipts")
    op.drop_index("ix_audit_receipts_event_type", table_name="audit_receipts")
    for col in (
        "audit_status",
        "recorded_at",
        "actor_user_id",
        "policy_version_snapshot",
        "execution_attempt_id",
        "approval_request_id",
        "simulation_run_id",
        "verification_id",
        "contract_version_id",
        "proposal_id",
        "event_ref_id",
        "event_ref_type",
        "event_type",
        "schema_version",
        "sequence_number",
    ):
        op.drop_column("audit_receipts", col)
    op.alter_column("audit_receipts", "decision_id", existing_type=postgresql.UUID(as_uuid=True), nullable=False)
