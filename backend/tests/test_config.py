"""Configuration, SQLite rejection, Neon URL normalization, and redaction tests."""

from __future__ import annotations

import pytest

from app.core.config import Settings, normalize_postgres_url
from app.core.logging import redact_database_url


def test_rejects_sqlite_urls() -> None:
    with pytest.raises(ValueError, match="SQLite is not supported"):
        normalize_postgres_url("sqlite:///./local.db")
    with pytest.raises(ValueError, match="SQLite is not supported"):
        Settings(database_url="sqlite:///:memory:")


def test_normalizes_postgres_schemes_to_psycopg3() -> None:
    url = normalize_postgres_url(
        "postgres://alice:secret@ep-demo-pooler.us-east-2.aws.neon.tech/aegisci",
        require_ssl=True,
    )
    assert url.startswith("postgresql+psycopg://")
    assert "sslmode=require" in url


def test_preserves_existing_sslmode() -> None:
    url = normalize_postgres_url(
        "postgresql://alice:secret@ep-demo.aws.neon.tech/aegisci?sslmode=verify-full",
        require_ssl=True,
    )
    assert "sslmode=verify-full" in url


def test_effective_migration_url_prefers_direct_url() -> None:
    s = Settings(
        database_url="postgresql://u:p@ep-demo-pooler.aws.neon.tech/db",
        direct_database_url="postgresql://u:p@ep-demo.aws.neon.tech/db",
    )
    assert "pooler" not in s.effective_migration_url
    assert "pooler" in s.effective_database_url


def test_redact_database_url_masks_password() -> None:
    redacted = redact_database_url("postgresql+psycopg://admin:super_secret@db.neon.tech/aegisci")
    assert "super_secret" not in redacted
    assert "admin:***@db.neon.tech" in redacted


def test_production_requires_strong_jwt_and_db() -> None:
    s = Settings(app_env="production", jwt_secret_key="short", database_url="")
    with pytest.raises(ValueError, match="JWT_SECRET_KEY"):
        s.validate_runtime_security()
