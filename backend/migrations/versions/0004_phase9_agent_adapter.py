"""Phase 9: Agent Adapter api_key_hash, capabilities, and proposal request_id idempotency.

Revision ID: 0004_phase9_agent_adapter
Revises: 0003_phase7_8_contracts
Create Date: 2026-12-21
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_phase9_agent_adapter"
down_revision: Union[str, None] = "0003_phase7_8_contracts"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("agents", sa.Column("api_key_hash", sa.String(length=64), nullable=True))
    op.add_column(
        "agents",
        sa.Column(
            "capabilities",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.create_index("ix_agents_api_key_hash", "agents", ["api_key_hash"], unique=True)

    op.add_column("action_proposals", sa.Column("request_id", sa.String(length=128), nullable=True))
    op.create_index("ix_action_proposals_request_id", "action_proposals", ["request_id"])
    op.create_unique_constraint(
        "uq_action_proposals_workspace_request_id",
        "action_proposals",
        ["workspace_id", "request_id"],
    )


def downgrade() -> None:
    op.drop_constraint("uq_action_proposals_workspace_request_id", "action_proposals", type_="unique")
    op.drop_index("ix_action_proposals_request_id", table_name="action_proposals")
    op.drop_column("action_proposals", "request_id")

    op.drop_index("ix_agents_api_key_hash", table_name="agents")
    op.drop_column("agents", "capabilities")
    op.drop_column("agents", "api_key_hash")
