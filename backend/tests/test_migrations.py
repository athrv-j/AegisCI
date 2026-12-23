"""Offline Alembic migration verification against PostgreSQL dialect (no live DB needed)."""

from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

BACKEND_DIR = Path(__file__).resolve().parent.parent


def test_alembic_initial_migration_generates_postgresql_ddl_and_rls(
    capsys: pytest.CaptureFixture[str],
) -> None:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", "postgresql+psycopg://localhost/aegisci")

    command.upgrade(cfg, "head", sql=True)
    ddl = capsys.readouterr().out

    for table in (
        "users",
        "workspaces",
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
    ):
        assert f"CREATE TABLE {table}" in ddl, f"Missing CREATE TABLE for {table}"

    assert "ENABLE ROW LEVEL SECURITY" in ddl
    assert "current_setting('app.current_workspace_id', true)" in ddl
