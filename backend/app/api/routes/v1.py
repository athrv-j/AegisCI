"""Versioned /api/v1/ API router scaffold."""

from __future__ import annotations

from fastapi import APIRouter, Request

from app.core.config import get_settings
from app.schemas.common import ApiMeta, ApiResponse

router = APIRouter(prefix="/api/v1", tags=["v1"])


@router.get("/status", response_model=ApiResponse[dict[str, object]], summary="API v1 platform status")
def api_v1_status(request: Request) -> ApiResponse[dict[str, object]]:
    settings = get_settings()
    return ApiResponse(
        data={
            "api_version": "v1",
            "database_provider": "neon_postgresql",
            "database_configured": settings.is_database_configured,
            "multi_tenant_isolation": "workspace_membership_and_force_rls",
            "execution_enabled": settings.execution_enabled,
            "modules": {
                "identity": "active",
                "workspaces": "active",
                "contracts": "active",
                "agent_adapter": "active",
                "provenance": "active",
                "intent_verification": "active",
                "policy_engine": "active",
                "digital_twin": "simulation_only",
                "intent_drift": "active",
                "execution_gateway": "live_enabled" if settings.execution_enabled else "dry_run_only",
                "human_approvals": "active_in_app",
                "audit_receipts": "active",
                "github_integration": "configured" if settings.is_github_app_configured else "unconfigured",
            },
        },
        meta=ApiMeta(request_id=getattr(request.state, "request_id", None)),
    )
