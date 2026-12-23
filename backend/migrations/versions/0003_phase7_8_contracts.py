"""Phase 7 & 8: Intent contract structured spec, immutability, soft deletes, and range constraints.

Revision ID: 0003_phase7_8_contracts
Revises: 0002_phase6_auth_and_rls
Create Date: 2026-12-21
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_phase7_8_contracts"
down_revision: Union[str, None] = "0002_phase6_auth_and_rls"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE contract_status ADD VALUE IF NOT EXISTS 'suspended'")
        op.execute("ALTER TYPE contract_status ADD VALUE IF NOT EXISTS 'expired'")

    # Soft delete columns on manageable resources
    for tbl in ("agents", "repositories", "policy_rules", "integration_connections", "intent_contracts"):
        op.add_column(tbl, sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))

    # Intent contract header additions
    op.add_column("intent_contracts", sa.Column("task_statement", sa.Text(), nullable=True))
    op.add_column("intent_contracts", sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(
        "ck_intent_contracts_max_drift_range",
        "intent_contracts",
        "max_drift_score >= 0 AND max_drift_score <= 100",
    )

    # Structured contract version specification fields
    contract_status_enum = postgresql.ENUM(name="contract_status", create_type=False)
    op.add_column(
        "contract_versions",
        sa.Column("status", contract_status_enum, nullable=False, server_default="draft"),
    )
    op.add_column(
        "contract_versions",
        sa.Column(
            "allowed_actions",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "contract_versions",
        sa.Column(
            "denied_actions",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "contract_versions",
        sa.Column(
            "allowed_resources",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "contract_versions",
        sa.Column(
            "restricted_resources",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "contract_versions",
        sa.Column(
            "parameter_constraints",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.add_column(
        "contract_versions",
        sa.Column(
            "approval_requirements",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.add_column(
        "contract_versions",
        sa.Column(
            "risk_limits",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.add_column(
        "contract_versions",
        sa.Column(
            "validation_result_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.add_column(
        "contract_versions",
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "contract_versions",
        sa.Column("is_immutable", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )

    # Security decision drift range constraint
    op.create_check_constraint(
        "ck_security_decisions_drift_score_range",
        "security_decisions",
        "drift_score >= 0 AND drift_score <= 100",
    )


def downgrade() -> None:
    op.drop_constraint("ck_security_decisions_drift_score_range", "security_decisions", type_="check")
    for col in (
        "is_immutable",
        "expires_at",
        "validation_result_json",
        "risk_limits",
        "approval_requirements",
        "parameter_constraints",
        "restricted_resources",
        "allowed_resources",
        "denied_actions",
        "allowed_actions",
        "status",
    ):
        op.drop_column("contract_versions", col)

    op.drop_constraint("ck_intent_contracts_max_drift_range", "intent_contracts", type_="check")
    op.drop_column("intent_contracts", "expires_at")
    op.drop_column("intent_contracts", "task_statement")

    for tbl in ("intent_contracts", "integration_connections", "policy_rules", "repositories", "agents"):
        op.drop_column(tbl, "deleted_at")
