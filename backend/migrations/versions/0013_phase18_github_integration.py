"""Phase 18: GitHub App installations, repository connections, and webhook deliveries with FORCE RLS.

Revision ID: 0013_phase18_github_integration
Revises: 0012_phase17_audit_receipts
Create Date: 2026-12-22
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0013_phase18_github_integration"
down_revision: Union[str, None] = "0012_phase17_audit_receipts"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "github_installations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("installation_id", sa.String(length=64), nullable=False),
        sa.Column("account_id", sa.String(length=64), nullable=False),
        sa.Column("account_login", sa.String(length=160), nullable=False),
        sa.Column("account_type", sa.String(length=32), nullable=False, server_default="Organization"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="active"),
        sa.Column(
            "permissions_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("encrypted_access_token", sa.Text(), nullable=True),
        sa.Column("token_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "connected_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("disconnected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("installation_id", name="uq_gh_installations_installation_id"),
    )
    op.create_index("ix_github_installations_workspace_id", "github_installations", ["workspace_id"])
    op.create_index("ix_github_installations_installation_id", "github_installations", ["installation_id"])
    op.create_index("ix_gh_installations_workspace_status", "github_installations", ["workspace_id", "status"])

    op.create_table(
        "github_repository_connections",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "installation_pk_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("github_installations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "repository_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("repositories.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("github_repo_id", sa.String(length=64), nullable=False),
        sa.Column("full_name", sa.String(length=255), nullable=False),
        sa.Column("default_branch", sa.String(length=120), nullable=False, server_default="main"),
        sa.Column("is_private", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("is_selected", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="connected"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("workspace_id", "github_repo_id", name="uq_gh_repo_conn_ws_repo_id"),
    )
    op.create_index("ix_github_repository_connections_workspace_id", "github_repository_connections", ["workspace_id"])
    op.create_index("ix_github_repository_connections_installation_pk_id", "github_repository_connections", ["installation_pk_id"])
    op.create_index("ix_github_repository_connections_github_repo_id", "github_repository_connections", ["github_repo_id"])
    op.create_index("ix_github_repository_connections_full_name", "github_repository_connections", ["full_name"])
    op.create_index("ix_gh_repo_conn_ws_status", "github_repository_connections", ["workspace_id", "status"])

    op.create_table(
        "github_webhook_deliveries",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("delivery_id", sa.String(length=128), nullable=False),
        sa.Column("installation_id", sa.String(length=64), nullable=True),
        sa.Column("github_repo_id", sa.String(length=64), nullable=True),
        sa.Column("repository_full_name", sa.String(length=255), nullable=True),
        sa.Column("event_name", sa.String(length=64), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=True),
        sa.Column("event_type", sa.String(length=128), nullable=False),
        sa.Column("actor_login", sa.String(length=160), nullable=True),
        sa.Column("subject_ref", sa.String(length=255), nullable=True),
        sa.Column("source_url", sa.String(length=512), nullable=True),
        sa.Column("payload_sha256", sa.String(length=64), nullable=False),
        sa.Column("content_excerpt", sa.Text(), nullable=True),
        sa.Column("signature_verified", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_untrusted_input", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("processing_status", sa.String(length=36), nullable=False),
        sa.Column("diagnostic_message", sa.Text(), nullable=True),
        sa.Column(
            "proposal_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("action_proposals.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("event_timestamp", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("delivery_id", name="uq_gh_webhook_delivery_id"),
    )
    op.create_index("ix_github_webhook_deliveries_workspace_id", "github_webhook_deliveries", ["workspace_id"])
    op.create_index("ix_github_webhook_deliveries_delivery_id", "github_webhook_deliveries", ["delivery_id"])
    op.create_index("ix_github_webhook_deliveries_installation_id", "github_webhook_deliveries", ["installation_id"])
    op.create_index("ix_github_webhook_deliveries_event_type", "github_webhook_deliveries", ["event_type"])
    op.create_index(
        "ix_gh_webhook_ws_status_created",
        "github_webhook_deliveries",
        ["workspace_id", "processing_status", "created_at"],
    )

    for tbl in ("github_installations", "github_repository_connections", "github_webhook_deliveries"):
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
    for tbl in ("github_webhook_deliveries", "github_repository_connections", "github_installations"):
        op.execute(f'DROP POLICY IF EXISTS "{tbl}_workspace_isolation" ON "{tbl}"')
        op.execute(f'ALTER TABLE "{tbl}" NO FORCE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{tbl}" DISABLE ROW LEVEL SECURITY')
        op.drop_table(tbl)
