"""Phase 10: Directed provenance graph columns, enum values, and self-cycle constraint.

Revision ID: 0005_phase10_provenance
Revises: 0004_phase9_agent_adapter
Create Date: 2026-12-21
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005_phase10_provenance"
down_revision: Union[str, None] = "0004_phase9_agent_adapter"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        for val in (
            "developer_task",
            "github_comment",
            "agent_input",
            "agent_output",
            "action_proposal",
            "contract_evaluation",
            "system_event",
        ):
            op.execute(f"ALTER TYPE provenance_source_type ADD VALUE IF NOT EXISTS '{val}'")

    op.add_column(
        "provenance_records",
        sa.Column(
            "agent_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("agents.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "provenance_records",
        sa.Column(
            "parent_record_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("provenance_records.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "provenance_records",
        sa.Column(
            "root_record_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("provenance_records.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "provenance_records",
        sa.Column("sequence_number", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column(
        "provenance_records",
        sa.Column("event_type", sa.String(length=80), nullable=False, server_default="legacy_event"),
    )
    op.add_column(
        "provenance_records",
        sa.Column("correlation_id", sa.String(length=128), nullable=True),
    )

    op.create_index("ix_provenance_records_agent_id", "provenance_records", ["agent_id"])
    op.create_index("ix_provenance_records_parent_record_id", "provenance_records", ["parent_record_id"])
    op.create_index("ix_provenance_records_root_record_id", "provenance_records", ["root_record_id"])
    op.create_index("ix_provenance_records_correlation_id", "provenance_records", ["correlation_id"])
    op.create_index(
        "ix_provenance_records_root_seq", "provenance_records", ["root_record_id", "sequence_number"]
    )
    op.create_check_constraint(
        "ck_provenance_records_no_self_parent",
        "provenance_records",
        "parent_record_id IS NULL OR parent_record_id <> id",
    )


def downgrade() -> None:
    op.drop_constraint("ck_provenance_records_no_self_parent", "provenance_records", type_="check")
    op.drop_index("ix_provenance_records_root_seq", table_name="provenance_records")
    op.drop_index("ix_provenance_records_correlation_id", table_name="provenance_records")
    op.drop_index("ix_provenance_records_root_record_id", table_name="provenance_records")
    op.drop_index("ix_provenance_records_parent_record_id", table_name="provenance_records")
    op.drop_index("ix_provenance_records_agent_id", table_name="provenance_records")

    for col in (
        "correlation_id",
        "event_type",
        "sequence_number",
        "root_record_id",
        "parent_record_id",
        "agent_id",
    ):
        op.drop_column("provenance_records", col)
