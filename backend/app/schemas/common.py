"""Shared consistent API response, error, and health schemas."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class ApiMeta(BaseModel):
    request_id: str | None = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    version: str = "v1"


class ApiResponse(BaseModel, Generic[T]):
    """Consistent success envelope for /api/v1/ responses."""

    success: bool = True
    data: T
    meta: ApiMeta = Field(default_factory=ApiMeta)


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: Any = None


class ErrorResponse(BaseModel):
    """Consistent error envelope with no sensitive internal stack traces."""

    success: bool = False
    error: ErrorDetail
    meta: ApiMeta = Field(default_factory=ApiMeta)


class HealthResponse(BaseModel):
    status: Literal["healthy"] = "healthy"
    service: str
    environment: str
    version: str = "0.1.0"
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class DatabaseHealthResponse(BaseModel):
    status: Literal["healthy", "unhealthy", "unconfigured"]
    database: str = "neon_postgresql"
    latency_ms: float | None = None
    message: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
