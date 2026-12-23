"""Health check routes: /api/health and /api/health/database."""

from __future__ import annotations

from fastapi import APIRouter, Response, status

from app.core.config import get_settings
from app.database.connection import check_database_health
from app.schemas.common import DatabaseHealthResponse, HealthResponse

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="Application liveness check")
def health_check() -> HealthResponse:
    settings = get_settings()
    return HealthResponse(
        status="healthy",
        service=settings.app_name,
        environment=settings.app_env,
    )


@router.get(
    "/health/database",
    response_model=DatabaseHealthResponse,
    summary="Neon PostgreSQL connectivity check",
)
def database_health_check(response: Response) -> DatabaseHealthResponse:
    result = check_database_health()
    if result["status"] != "healthy":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return DatabaseHealthResponse(**result)
