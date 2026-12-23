"""FastAPI application factory for AegisCI."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import (
    agent_adapter,
    approvals,
    audit,
    auth,
    contracts,
    digital_twin,
    execution_gateway,
    github,
    health,
    intent_drift,
    intent_verification,
    policy_engine,
    provenance,
    resources,
    triage,
    v1,
    workspaces,
)
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.database.connection import dispose_engine
from app.middleware.request_context import RequestContextMiddleware
from app.schemas.common import ApiMeta, ErrorDetail, ErrorResponse

logger = logging.getLogger("aegisci.app")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    settings.validate_runtime_security()
    logger.info(
        "Starting %s (env=%s, db_configured=%s)",
        settings.app_name,
        settings.app_env,
        settings.is_database_configured,
        extra={"event": "app_startup"},
    )
    yield
    dispose_engine()
    logger.info("Shutdown complete", extra={"event": "app_shutdown"})


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        docs_url="/api/docs" if settings.app_env != "production" else None,
        redoc_url="/api/redoc" if settings.app_env != "production" else None,
        openapi_url="/api/openapi.json" if settings.app_env != "production" else None,
        lifespan=lifespan,
    )

    # Request correlation & structured logging
    app.add_middleware(RequestContextMiddleware)

    # Security response headers
    @app.middleware("http")
    async def security_headers_middleware(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
        if settings.app_env == "production":
            response.headers.setdefault("Strict-Transport-Security", "max-age=63072000; includeSubDomains")
        return response

    # Environment-driven CORS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID", "X-Workspace-Id", "X-Agent-Key"],
    )

    # Centralized exception handling (no leaked internal details)
    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
        body = ErrorResponse(
            error=ErrorDetail(
                code=f"HTTP_{exc.status_code}",
                message=str(exc.detail),
            ),
            meta=ApiMeta(request_id=getattr(request.state, "request_id", None)),
        )
        return JSONResponse(
            status_code=exc.status_code,
            content=body.model_dump(mode="json"),
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        sanitized = [
            {
                "loc": err.get("loc"),
                "msg": err.get("msg"),
                "type": err.get("type"),
            }
            for err in exc.errors()
        ]
        body = ErrorResponse(
            error=ErrorDetail(
                code="VALIDATION_ERROR",
                message="Request validation failed.",
                details=sanitized,
            ),
            meta=ApiMeta(request_id=getattr(request.state, "request_id", None)),
        )
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content=body.model_dump(mode="json"),
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        logger.error(
            "Unhandled server exception (%s)",
            type(exc).__name__,
            extra={"request_id": request_id, "event": "unhandled_exception"},
        )
        body = ErrorResponse(
            error=ErrorDetail(
                code="INTERNAL_SERVER_ERROR",
                message="An unexpected error occurred.",
            ),
            meta=ApiMeta(request_id=request_id),
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=body.model_dump(mode="json"),
        )

    app.include_router(health.router)
    app.include_router(v1.router)
    app.include_router(auth.router)
    app.include_router(workspaces.router)
    app.include_router(resources.router)
    app.include_router(contracts.router)
    app.include_router(agent_adapter.workspace_router)
    app.include_router(agent_adapter.adapter_router)
    app.include_router(triage.router)
    app.include_router(triage.adapter_router)
    app.include_router(provenance.router)
    app.include_router(intent_verification.router)
    app.include_router(policy_engine.router)
    app.include_router(digital_twin.router)
    app.include_router(intent_drift.router)
    app.include_router(execution_gateway.router)
    app.include_router(approvals.router)
    app.include_router(audit.router)
    app.include_router(github.webhook_router)
    app.include_router(github.workspace_router)

    return app


app = create_app()
