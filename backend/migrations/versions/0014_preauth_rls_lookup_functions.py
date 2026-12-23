"""Add minimal read-only SECURITY DEFINER pre-auth lookup helpers for NOBYPASSRLS runtime role.

Revision ID: 0014_preauth_rls_lookups
Revises: 0013_phase18_github_integration
Create Date: 2026-12-23
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "0014_preauth_rls_lookups"
down_revision: Union[str, None] = "0013_phase18_github_integration"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.lookup_agent_by_api_key_hash(p_api_key_hash text)
        RETURNS TABLE (
            agent_id uuid,
            workspace_id uuid,
            is_active boolean
        )
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
            SELECT a.id, a.workspace_id, a.is_active
            FROM public.agents AS a
            WHERE a.api_key_hash = p_api_key_hash
              AND a.deleted_at IS NULL
            LIMIT 1;
        $$;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.lookup_github_installation_by_id(p_installation_id text)
        RETURNS TABLE (
            installation_pk_id uuid,
            workspace_id uuid,
            status text
        )
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
            SELECT i.id, i.workspace_id, i.status::text
            FROM public.github_installations AS i
            WHERE i.installation_id = p_installation_id
            LIMIT 1;
        $$;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.webhook_delivery_exists(p_delivery_id text)
        RETURNS boolean
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
            SELECT EXISTS (
                SELECT 1
                FROM public.github_webhook_deliveries AS d
                WHERE d.delivery_id = p_delivery_id
            );
        $$;
        """
    )

    op.execute("REVOKE ALL ON FUNCTION public.lookup_agent_by_api_key_hash(text) FROM PUBLIC;")
    op.execute("REVOKE ALL ON FUNCTION public.lookup_github_installation_by_id(text) FROM PUBLIC;")
    op.execute("REVOKE ALL ON FUNCTION public.webhook_delivery_exists(text) FROM PUBLIC;")

    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'aegisci_runtime') THEN
                GRANT EXECUTE ON FUNCTION public.lookup_agent_by_api_key_hash(text) TO aegisci_runtime;
                GRANT EXECUTE ON FUNCTION public.lookup_github_installation_by_id(text) TO aegisci_runtime;
                GRANT EXECUTE ON FUNCTION public.webhook_delivery_exists(text) TO aegisci_runtime;
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS public.webhook_delivery_exists(text);")
    op.execute("DROP FUNCTION IF EXISTS public.lookup_github_installation_by_id(text);")
    op.execute("DROP FUNCTION IF EXISTS public.lookup_agent_by_api_key_hash(text);")
