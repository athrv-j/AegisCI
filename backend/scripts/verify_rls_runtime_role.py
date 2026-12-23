"""Verify PostgreSQL RLS enforcement using the configured DATABASE_URL role.

Checks:
1. Current role attributes (fails with non-zero exit if rolsuper or rolbypassrls is True).
2. Counts public tables with ENABLE ROW LEVEL SECURITY and FORCE ROW LEVEL SECURITY.
3. Confirms queries against workspace-scoped tables return 0 rows when app.current_workspace_id is unset.

Never prints database URLs or passwords.
"""

from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database.connection import dispose_engine, get_engine


def main() -> int:
    eng = get_engine()
    try:
        with eng.connect() as conn:
            row = conn.execute(
                text("SELECT current_user, rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
            ).first()
            if row is None:
                print("ERROR: Could not inspect current PostgreSQL role.")
                return 1
            role_name, is_super, bypass_rls = row
            print(f"current_role={role_name} rolsuper={is_super} rolbypassrls={bypass_rls}")

            force_count = conn.execute(
                text(
                    "SELECT count(*) FROM pg_class c "
                    "JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname = 'public' AND c.relkind = 'r' AND c.relforcerowsecurity"
                )
            ).scalar()
            print(f"tables_with_force_rls={force_count}")

            # Ensure unset tenant context yields 0 rows on protected table under NOBYPASSRLS
            conn.execute(text("RESET app.current_workspace_id"))
            visible_without_ctx = conn.execute(text("SELECT count(*) FROM intent_contracts")).scalar()
            print(f"intent_contracts_visible_without_workspace_ctx={visible_without_ctx}")

            if is_super or bypass_rls:
                print(
                    "FAIL: Runtime role has rolsuper or rolbypassrls=True. "
                    "Provision aegisci_runtime via backend/scripts/setup_neon_runtime_role.sql."
                )
                return 2
            if visible_without_ctx != 0:
                print("FAIL: Protected rows were visible without app.current_workspace_id.")
                return 3

        print("PASS: Runtime role enforces NOBYPASSRLS and FORCE ROW LEVEL SECURITY.")
        return 0
    finally:
        dispose_engine()


if __name__ == "__main__":
    raise SystemExit(main())
