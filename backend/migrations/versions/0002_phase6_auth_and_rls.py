"""Phase 6: refresh_tokens table, DEVELOPER role, and forced RLS policies.

Revision ID: 0002_phase6_auth_and_rls
Revises: 0001_initial_schema
Create Date: 2026-12-21
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_phase6_auth_and_rls"
down_revision: Union[str, None] = "0001_initial_schema"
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


def upgrade() -> None:
    # Add 'developer' role to workspace_role enum safely (PostgreSQL requires autocommit for ALTER TYPE ADD VALUE)
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE workspace_role ADD VALUE IF NOT EXISTS 'developer'")

    # Refresh token rotation table (stores SHA-256 hash only, never plaintext)
    op.create_table(
        "refresh_tokens",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("family_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "replaced_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("refresh_tokens.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("ip_address", sa.String(length=64), nullable=True),
        sa.Column("user_agent", sa.String(length=512), nullable=True),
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
        sa.UniqueConstraint("token_hash", name="uq_refresh_tokens_token_hash"),
    )
    op.create_index("ix_refresh_tokens_user_id", "refresh_tokens", ["user_id"])
    op.create_index("ix_refresh_tokens_family_id", "refresh_tokens", ["family_id"])
    op.create_index("ix_refresh_tokens_token_hash", "refresh_tokens", ["token_hash"], unique=True)
    op.create_index("ix_refresh_tokens_user_family", "refresh_tokens", ["user_id", "family_id"])

    # Update workspace_members RLS policy so authenticated users can discover their own memberships
    # while workspace-scoped operations still remain strictly bounded to app.current_workspace_id.
    op.execute('DROP POLICY IF EXISTS "workspace_members_workspace_isolation" ON "workspace_members"')
    op.execute(
        """
        CREATE POLICY "workspace_members_workspace_isolation"
        ON "workspace_members"
        USING (
            workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid
            OR user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
        )
        WITH CHECK (
            workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid
            OR user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
        )
        """
    )

    # Enforce RLS even for table owners during application sessions
    for table_name in WORKSPACE_SCOPED_TABLES:
        op.execute(f'ALTER TABLE "{table_name}" FORCE ROW LEVEL SECURITY')


def downgrade() -> None:
    for table_name in reversed(WORKSPACE_SCOPED_TABLES):
        op.execute(f'ALTER TABLE "{table_name}" NO FORCE ROW LEVEL SECURITY')

    op.execute('DROP POLICY IF EXISTS "workspace_members_workspace_isolation" ON "workspace_members"')
    op.execute(
        """
        CREATE POLICY "workspace_members_workspace_isolation"
        ON "workspace_members"
        USING (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid)
        WITH CHECK (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid)
        """
    )

    op.drop_table("refresh_tokens")
    # Note: PostgreSQL does not support dropping an enum value in-place without recreating the type.
