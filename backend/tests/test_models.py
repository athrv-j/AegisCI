"""Schema metadata tests verifying all 26 SQLAlchemy 2.x models and workspace ownership."""

from __future__ import annotations

from sqlalchemy.dialects.postgresql import UUID

import app.models  # noqa: F401
from app.database.base import Base

EXPECTED_TABLES = {
    "users",
    "workspaces",
    "workspace_members",
    "refresh_tokens",
    "agents",
    "repositories",
    "intent_contracts",
    "contract_versions",
    "policy_rules",
    "policy_rule_audit_logs",
    "action_proposals",
    "provenance_records",
    "security_decisions",
    "approval_requests",
    "audit_receipts",
    "integration_connections",
    "intent_verifications",
    "twin_snapshots",
    "twin_simulation_runs",
    "intent_drift_assessments",
    "execution_attempts",
    "execution_events",
    "approval_events",
    "github_installations",
    "github_repository_connections",
    "github_webhook_deliveries",
}

WORKSPACE_OWNED_TABLES = EXPECTED_TABLES - {"users", "workspaces", "refresh_tokens"}


def test_all_26_tables_registered_in_metadata() -> None:
    assert EXPECTED_TABLES.issubset(set(Base.metadata.tables.keys()))
    assert len(Base.metadata.tables) == 26


def test_all_tables_have_uuid_primary_keys_and_timestamps() -> None:
    for table_name in EXPECTED_TABLES:
        table = Base.metadata.tables[table_name]
        assert "id" in table.c, f"{table_name} missing UUID id"
        assert isinstance(table.c["id"].type, UUID), f"{table_name}.id must be PostgreSQL UUID"
        assert table.c["id"].primary_key
        assert "created_at" in table.c, f"{table_name} missing created_at"
        assert "updated_at" in table.c, f"{table_name} missing updated_at"


def test_workspace_owned_tables_enforce_workspace_fk() -> None:
    for table_name in WORKSPACE_OWNED_TABLES:
        table = Base.metadata.tables[table_name]
        assert "workspace_id" in table.c, f"{table_name} missing workspace_id"
        assert not table.c["workspace_id"].nullable, f"{table_name}.workspace_id must be NOT NULL"
        fk_targets = {fk.target_fullname for fk in table.c["workspace_id"].foreign_keys}
        assert "workspaces.id" in fk_targets, f"{table_name}.workspace_id must reference workspaces.id"
