"""Environment-based application and Neon PostgreSQL configuration."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def normalize_postgres_url(raw_url: str, *, require_ssl: bool = False, ssl_mode: str = "require") -> str:
    """Normalize a PostgreSQL URL to use SQLAlchemy psycopg 3 driver and reject SQLite."""
    url = raw_url.strip()
    if not url:
        return ""

    lower = url.lower()
    if lower.startswith("sqlite"):
        raise ValueError("SQLite is not supported. Configure a Neon PostgreSQL DATABASE_URL.")

    if lower.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://") :]
    elif lower.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://") :]
    elif lower.startswith("postgresql+psycopg://"):
        pass
    else:
        raise ValueError(
            "Invalid database URL scheme. Expected postgresql://, postgres://, or postgresql+psycopg://."
        )

    parts = urlsplit(url)
    query_items = dict(parse_qsl(parts.query, keep_blank_values=True))
    host = (parts.hostname or "").lower()
    is_local = host in {"localhost", "127.0.0.1", "::1"}

    if require_ssl and not is_local and "sslmode" not in query_items:
        query_items["sslmode"] = ssl_mode

    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query_items), parts.fragment))


class Settings(BaseSettings):
    """Typed application settings loaded from environment variables or backend/.env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "AegisCI API"
    app_env: Literal["development", "staging", "production", "test"] = "development"
    app_debug: bool = False
    log_level: str = "INFO"

    # Neon PostgreSQL connection URLs
    database_url: str = ""
    direct_database_url: str = ""
    test_database_url: str = ""

    # SSL & Pooling
    db_ssl_mode: str = "require"
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=10, ge=0, le=100)
    db_pool_timeout: int = Field(default=30, ge=1, le=120)
    db_pool_recycle: int = Field(default=1800, ge=60, le=7200)
    db_use_null_pool: bool = False
    db_connect_timeout: int = Field(default=10, ge=1, le=60)
    db_echo: bool = False

    # Security / JWT (must be explicitly configured in staging/production)
    jwt_secret_key: str = ""
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = Field(default=15, ge=5, le=10080)
    jwt_refresh_expire_days: int = Field(default=7, ge=1, le=90)
    auth_cookie_secure: bool = False
    auth_cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    auth_rate_limit_max: int = Field(default=10, ge=1, le=200)
    auth_rate_limit_window_seconds: int = Field(default=60, ge=10, le=3600)

    # CORS origins (comma-separated string)
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Phase 15 Controlled Execution Gateway (real execution DISABLED by default)
    execution_enabled: bool = False
    execution_allowed_actions: str = ""
    execution_allowed_targets: str = ""
    execution_max_timeout_seconds: int = Field(default=10, ge=1, le=60)
    execution_max_retries: int = Field(default=1, ge=0, le=3)
    execution_decision_max_age_seconds: int = Field(default=300, ge=10, le=86400)

    # Phase 18 GitHub App Integration (least-privilege; zero secrets returned to clients)
    github_app_id: str = ""
    github_app_slug: str = ""
    github_app_private_key: str = ""
    github_webhook_secret: str = ""
    github_api_base_url: str = "https://api.github.com"
    credentials_encryption_key: str = ""

    # Optional live triage model (any OpenAI-compatible chat completions endpoint)
    llm_api_url: str = ""
    llm_model: str = ""
    llm_api_key: str = ""

    @property
    def is_llm_configured(self) -> bool:
        return bool(self.llm_api_url and self.llm_model)

    @field_validator("llm_api_url")
    @classmethod
    def validate_llm_api_url(cls, value: str) -> str:
        if not value:
            return ""
        parts = urlsplit(value)
        is_loopback = parts.hostname in {"localhost", "127.0.0.1", "::1"}
        if parts.scheme != "https" and not (parts.scheme == "http" and is_loopback):
            raise ValueError("LLM_API_URL must use https (http is allowed for localhost only).")
        return value

    @property
    def is_github_app_configured(self) -> bool:
        return bool(self.github_app_id and self.github_app_private_key)

    @property
    def execution_allowed_action_set(self) -> set[str]:
        return {a.strip() for a in self.execution_allowed_actions.split(",") if a.strip()}

    @property
    def execution_allowed_target_list(self) -> list[str]:
        return [t.strip() for t in self.execution_allowed_targets.split(",") if t.strip()]

    @field_validator("database_url", "direct_database_url", "test_database_url")
    @classmethod
    def validate_postgres_urls(cls, value: str) -> str:
        if not value:
            return ""
        return normalize_postgres_url(value)

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def effective_database_url(self) -> str:
        raw = self.test_database_url if self.app_env == "test" and self.test_database_url else self.database_url
        if not raw:
            return ""
        return normalize_postgres_url(raw, require_ssl=True, ssl_mode=self.db_ssl_mode)

    @property
    def effective_migration_url(self) -> str:
        """Prefer unpooled DIRECT_DATABASE_URL for Alembic migrations."""
        raw = self.direct_database_url or self.database_url
        if not raw:
            return ""
        return normalize_postgres_url(raw, require_ssl=True, ssl_mode=self.db_ssl_mode)

    @property
    def is_database_configured(self) -> bool:
        return bool(self.effective_database_url)

    def validate_runtime_security(self) -> None:
        """Fail fast in staging/production if critical security settings are missing."""
        if self.app_env in {"staging", "production"}:
            if not self.jwt_secret_key or len(self.jwt_secret_key) < 32:
                raise ValueError(
                    "JWT_SECRET_KEY must be set to a strong secret (>= 32 chars) in staging/production."
                )
            if not self.effective_database_url:
                raise ValueError("DATABASE_URL must be configured in staging/production.")
            if "*" in self.cors_origin_list:
                raise ValueError("Wildcard CORS origin '*' is not permitted in staging/production.")
            if self.auth_cookie_samesite == "none" and not (
                self.auth_cookie_secure or self.app_env == "production"
            ):
                raise ValueError("AUTH_COOKIE_SAMESITE=none requires AUTH_COOKIE_SECURE=true.")
            if self.app_env == "production":
                if not self.auth_cookie_secure:
                    raise ValueError("AUTH_COOKIE_SECURE must be true in production (HTTPS cookies).")
                if self.app_debug:
                    raise ValueError("APP_DEBUG must be false in production.")
                if any("localhost" in o or "127.0.0.1" in o for o in self.cors_origin_list):
                    raise ValueError("localhost origins are not permitted in production CORS_ORIGINS.")
                if self.direct_database_url and self.database_url == self.direct_database_url:
                    raise ValueError(
                        "DATABASE_URL (pooled runtime role) and DIRECT_DATABASE_URL (migration role) "
                        "must be separate connections in production."
                    )
                if urlsplit(self.effective_database_url).username == "neondb_owner":
                    raise ValueError(
                        "Production DATABASE_URL must use a dedicated NOBYPASSRLS runtime role, not neondb_owner."
                    )
                if self.github_app_id or self.github_app_private_key:
                    if not (self.github_app_id and self.github_app_private_key):
                        raise ValueError(
                            "Both GITHUB_APP_ID and GITHUB_APP_PRIVATE_KEY must be set when GitHub App is enabled."
                        )
                    if not self.credentials_encryption_key:
                        raise ValueError(
                            "CREDENTIALS_ENCRYPTION_KEY is required in production when GitHub App is enabled."
                        )
                    if not self.github_webhook_secret:
                        raise ValueError(
                            "GITHUB_WEBHOOK_SECRET is required in production when GitHub App is enabled."
                        )
                if self.execution_enabled and not (
                    self.execution_allowed_action_set and self.execution_allowed_target_list
                ):
                    raise ValueError(
                        "EXECUTION_ENABLED=true requires non-empty EXECUTION_ALLOWED_ACTIONS and EXECUTION_ALLOWED_TARGETS."
                    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
