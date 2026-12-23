"""Phase 21 production configuration hardening & security header tests."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import create_app


def _prod_base(**overrides) -> Settings:
    data = {
        "app_env": "production",
        "app_debug": False,
        "database_url": "postgresql://aegisci_runtime:secret@ep-x-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require",
        "direct_database_url": "",
        "jwt_secret_key": "a" * 48,
        "auth_cookie_secure": True,
        "cors_origins": "https://app.aegisci.example",
        "execution_enabled": False,
        "github_app_id": "",
        "github_app_private_key": "",
        "github_webhook_secret": "",
        "credentials_encryption_key": "",
    }
    data.update(overrides)
    return Settings(_env_file=None, **data)


def test_production_runtime_security_valid_config_passes() -> None:
    _prod_base().validate_runtime_security()


def test_production_rejects_insecure_cookie_debug_localhost_and_wildcard() -> None:
    with pytest.raises(ValueError, match="AUTH_COOKIE_SECURE"):
        _prod_base(auth_cookie_secure=False).validate_runtime_security()
    with pytest.raises(ValueError, match="APP_DEBUG"):
        _prod_base(app_debug=True).validate_runtime_security()
    with pytest.raises(ValueError, match="localhost"):
        _prod_base(cors_origins="http://localhost:5173").validate_runtime_security()
    with pytest.raises(ValueError, match="Wildcard"):
        _prod_base(cors_origins="*").validate_runtime_security()
    with pytest.raises(ValueError, match="JWT_SECRET_KEY"):
        _prod_base(jwt_secret_key="short").validate_runtime_security()


def test_production_rejects_live_execution_without_allowlists() -> None:
    with pytest.raises(ValueError, match="EXECUTION_ALLOWED_ACTIONS"):
        _prod_base(execution_enabled=True, execution_allowed_actions="", execution_allowed_targets="").validate_runtime_security()
    # Explicit allowlists pass validation (still requires approved executor & gates)
    _prod_base(
        execution_enabled=True,
        execution_allowed_actions="read_issue",
        execution_allowed_targets="issues/**",
    ).validate_runtime_security()


def test_production_rejects_owner_role_identical_direct_url_and_incomplete_github() -> None:
    with pytest.raises(ValueError, match="neondb_owner"):
        _prod_base(
            database_url="postgresql://neondb_owner:secret@ep-x.us-east-2.aws.neon.tech/neondb?sslmode=require"
        ).validate_runtime_security()
    same_url = "postgresql://aegisci_runtime:secret@ep-x-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require"
    with pytest.raises(ValueError, match="separate connections"):
        _prod_base(database_url=same_url, direct_database_url=same_url).validate_runtime_security()
    with pytest.raises(ValueError, match="CREDENTIALS_ENCRYPTION_KEY"):
        _prod_base(github_app_id="12345", github_app_private_key="pem").validate_runtime_security()
    with pytest.raises(ValueError, match="GITHUB_WEBHOOK_SECRET"):
        _prod_base(
            github_app_id="12345",
            github_app_private_key="pem",
            credentials_encryption_key="k" * 44,
        ).validate_runtime_security()


def test_staging_rejects_samesite_none_without_secure_cookie() -> None:
    with pytest.raises(ValueError, match="AUTH_COOKIE_SAMESITE=none"):
        Settings(
            _env_file=None,
            app_env="staging",
            database_url="postgresql://aegisci_runtime:secret@ep-x-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require",
            jwt_secret_key="a" * 48,
            auth_cookie_secure=False,
            auth_cookie_samesite="none",
        ).validate_runtime_security()


def test_cookie_csrf_origin_check_and_xff_rate_limit_protection(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.security import auth_rate_limiter

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("APP_DEBUG", "false")
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql://aegisci_runtime:dummy@ep-x-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require",
    )
    monkeypatch.delenv("DIRECT_DATABASE_URL", raising=False)
    monkeypatch.setenv("EXECUTION_ENABLED", "false")
    monkeypatch.setenv("AUTH_COOKIE_SECURE", "true")
    monkeypatch.setenv("AUTH_COOKIE_SAMESITE", "none")
    monkeypatch.setenv("CORS_ORIGINS", "https://app.aegisci.example")
    monkeypatch.setenv("JWT_SECRET_KEY", "x" * 48)
    monkeypatch.setenv("AUTH_RATE_LIMIT_MAX", "2")
    get_settings.cache_clear()
    auth_rate_limiter.reset()
    try:
        with TestClient(create_app()) as tc:
            tc.cookies.set("aegisci_refresh_token", "dummy-cookie-token")
            r = tc.post(
                "/api/v1/auth/refresh",
                headers={"Origin": "https://evil.attacker.example"},
                json={},
            )
            assert r.status_code == 403
            # Verify X-Forwarded-For spoofing does NOT bypass rate limiter (same client host)
            r2 = tc.post("/api/v1/auth/refresh", headers={"Origin": "https://evil.attacker.example", "X-Forwarded-For": "1.2.3.4"}, json={})
            assert r2.status_code == 403
            r3 = tc.post("/api/v1/auth/refresh", headers={"Origin": "https://evil.attacker.example", "X-Forwarded-For": "5.6.7.8"}, json={})
            assert r3.status_code == 429
    finally:
        auth_rate_limiter.reset()
        get_settings.cache_clear()


def test_security_response_headers_present(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("APP_DEBUG", "false")
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql://aegisci_runtime:dummy@ep-x-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require",
    )
    monkeypatch.delenv("DIRECT_DATABASE_URL", raising=False)
    monkeypatch.setenv("EXECUTION_ENABLED", "false")
    monkeypatch.setenv("AUTH_COOKIE_SECURE", "true")
    monkeypatch.setenv("CORS_ORIGINS", "https://app.aegisci.example")
    monkeypatch.setenv("JWT_SECRET_KEY", "x" * 48)
    get_settings.cache_clear()
    try:
        with TestClient(create_app()) as tc:
            r = tc.get("/api/health")
            assert r.status_code == 200
            assert r.headers["x-content-type-options"] == "nosniff"
            assert r.headers["x-frame-options"] == "DENY"
            assert r.headers["referrer-policy"] == "strict-origin-when-cross-origin"
            assert "permissions-policy" in {k.lower() for k in r.headers}
            assert "strict-transport-security" in {k.lower() for k in r.headers}
            # OpenAPI docs disabled in production
            assert tc.get("/api/docs").status_code == 404
    finally:
        get_settings.cache_clear()
