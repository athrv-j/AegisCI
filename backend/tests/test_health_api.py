"""Tests for health endpoints, /api/v1/ status, and invalid DB connection handling."""

from __future__ import annotations

from unittest.mock import patch

from fastapi.testclient import TestClient


def test_health_endpoint_returns_healthy(client: TestClient) -> None:
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "healthy"
    assert resp.headers.get("X-Request-ID")


def test_database_health_unconfigured_returns_503(client: TestClient) -> None:
    with patch(
        "app.api.routes.health.check_database_health",
        return_value={
            "status": "unconfigured",
            "database": "neon_postgresql",
            "latency_ms": None,
            "message": "DATABASE_URL is not configured.",
        },
    ):
        resp = client.get("/api/health/database")
    assert resp.status_code == 503
    body = resp.json()
    assert body["status"] == "unconfigured"
    assert body["database"] == "neon_postgresql"


def test_database_health_invalid_connection_returns_503_without_leaking_secrets(
    client: TestClient,
) -> None:
    with patch(
        "app.api.routes.health.check_database_health",
        return_value={
            "status": "unhealthy",
            "database": "neon_postgresql",
            "latency_ms": None,
            "message": "Unable to establish database connection.",
        },
    ):
        resp = client.get("/api/health/database")
    assert resp.status_code == 503
    assert resp.json()["status"] == "unhealthy"
    assert "password" not in resp.text.lower()


def test_database_health_healthy_when_neon_reachable(client: TestClient) -> None:
    with patch(
        "app.api.routes.health.check_database_health",
        return_value={
            "status": "healthy",
            "database": "neon_postgresql",
            "latency_ms": 14.2,
            "message": "Database connection verified.",
        },
    ):
        resp = client.get("/api/health/database")
    assert resp.status_code == 200
    assert resp.json()["status"] == "healthy"
    assert resp.json()["latency_ms"] == 14.2


def test_api_v1_status_envelope(client: TestClient) -> None:
    resp = client.get("/api/v1/status")
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert body["data"]["api_version"] == "v1"
    assert body["data"]["database_provider"] == "neon_postgresql"
    assert body["meta"]["request_id"]
