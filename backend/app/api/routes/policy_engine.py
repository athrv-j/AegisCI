"""Phase 12 workspace-scoped Deterministic Policy Engine API routes."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_principal
from app.core.security import AuthenticatedPrincipal, require_workspace_membership
from app.database.connection import get_db
from app.models.enums import VerdictType, WorkspaceRole
from app.models.governance import PolicyRule
from app.models.runtime import ActionProposal, PolicyRuleAuditLog, SecurityDecision
from app.repositories.workspace_repo import get_workspace_record, paginate_query
from app.schemas.common import ApiMeta, ApiResponse
from app.schemas.policy_engine import (
    PolicyDecisionOut,
    PolicyRuleAuditOut,
    PolicyRuleEngineCreate,
    PolicyRuleEngineOut,
    PolicyRuleEngineUpdate,
    PolicyRuleValidationResult,
)
from app.schemas.resources import PaginatedData
from app.services.policy_engine import (
    evaluate_proposal_policy,
    record_policy_audit,
    validate_policy_rule_spec,
)

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/policy-engine", tags=["policy-engine"])

ADMIN_ROLES = (WorkspaceRole.OWNER, WorkspaceRole.ADMIN)
EVAL_ROLES = (WorkspaceRole.OWNER, WorkspaceRole.ADMIN, WorkspaceRole.DEVELOPER)


def _meta(request: Request) -> ApiMeta:
    return ApiMeta(request_id=getattr(request.state, "request_id", None))


@router.post(
    "/rules/validate",
    response_model=ApiResponse[PolicyRuleValidationResult],
    summary="Validate a structured policy rule definition without saving",
)
def validate_rule(
    workspace_id: uuid.UUID,
    payload: PolicyRuleEngineCreate,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[PolicyRuleValidationResult]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=EVAL_ROLES)
    res = validate_policy_rule_spec(
        code=payload.code,
        name=payload.name,
        conditions=payload.conditions.model_dump(),
        expression=payload.expression,
    )
    return ApiResponse(data=res, meta=_meta(request))


@router.get(
    "/rules",
    response_model=ApiResponse[PaginatedData[PolicyRuleEngineOut]],
    summary="List structured workspace policy rules ordered deterministically",
)
def list_engine_rules(
    workspace_id: uuid.UUID,
    request: Request,
    is_enabled: bool | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[PaginatedData[PolicyRuleEngineOut]]:
    require_workspace_membership(db, principal, workspace_id)
    q = db.query(PolicyRule).filter(
        PolicyRule.workspace_id == workspace_id,
        PolicyRule.deleted_at.is_(None),
    )
    if is_enabled is not None:
        q = q.filter(PolicyRule.is_enabled.is_(is_enabled))
    items, total = paginate_query(
        q, page=page, page_size=page_size, order_by_col=PolicyRule.priority, sort_dir="asc"
    )
    return ApiResponse(
        data=PaginatedData(
            items=[PolicyRuleEngineOut.from_orm_rule(r) for r in items],
            total=total,
            page=page,
            page_size=page_size,
        ),
        meta=_meta(request),
    )


@router.post(
    "/rules",
    response_model=ApiResponse[PolicyRuleEngineOut],
    status_code=status.HTTP_201_CREATED,
    summary="Create a validated structured policy rule (OWNER/ADMIN only)",
)
def create_engine_rule(
    workspace_id: uuid.UUID,
    payload: PolicyRuleEngineCreate,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[PolicyRuleEngineOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=ADMIN_ROLES)
    cond_dict = payload.conditions.model_dump()
    val = validate_policy_rule_spec(
        code=payload.code, name=payload.name, conditions=cond_dict, expression=payload.expression
    )
    if not val.valid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"message": "Policy rule validation failed.", "errors": [e.model_dump() for e in val.errors]},
        )

    rule = PolicyRule(
        workspace_id=workspace_id,
        code=payload.code.strip().upper(),
        name=payload.name.strip(),
        description=payload.description,
        action=payload.action,
        severity=payload.severity,
        expression=payload.expression.strip() or f"structured:{payload.action.value}",
        conditions_json=cond_dict,
        version=1,
        priority=payload.priority,
        is_enabled=payload.is_enabled,
        updated_by_user_id=principal.user_id,
    )
    db.add(rule)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A policy rule with this code already exists in the workspace.",
        ) from exc

    record_policy_audit(
        db,
        workspace_id=workspace_id,
        policy_rule_id=rule.id,
        actor_user_id=principal.user_id,
        event_type="created",
        rule_code=rule.code,
        rule_version=rule.version,
        changes={"action": rule.action.value, "priority": rule.priority, "is_enabled": rule.is_enabled},
    )
    db.flush()
    db.refresh(rule)
    db.commit()
    return ApiResponse(data=PolicyRuleEngineOut.from_orm_rule(rule), meta=_meta(request))


@router.patch(
    "/rules/{rule_id}",
    response_model=ApiResponse[PolicyRuleEngineOut],
    summary="Update a policy rule, incrementing version and recording audit trail",
)
def update_engine_rule(
    workspace_id: uuid.UUID,
    rule_id: uuid.UUID,
    payload: PolicyRuleEngineUpdate,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[PolicyRuleEngineOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=ADMIN_ROLES)
    rule = get_workspace_record(db, PolicyRule, workspace_id, rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail="Policy rule not found.")

    changes = payload.model_dump(exclude_unset=True)
    if "conditions" in changes and changes["conditions"] is not None:
        cond_dict = payload.conditions.model_dump() if payload.conditions else {}
        val = validate_policy_rule_spec(
            code=rule.code,
            name=changes.get("name", rule.name),
            conditions=cond_dict,
            expression=changes.get("expression", rule.expression),
        )
        if not val.valid:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"message": "Policy rule validation failed.", "errors": [e.model_dump() for e in val.errors]},
            )
        rule.conditions_json = cond_dict

    prev_enabled = rule.is_enabled
    for field in ("name", "description", "action", "severity", "expression", "priority", "is_enabled"):
        if field in changes and changes[field] is not None:
            setattr(rule, field, changes[field])

    rule.version += 1
    rule.updated_by_user_id = principal.user_id

    if "is_enabled" in changes and changes["is_enabled"] != prev_enabled:
        event_type = "enabled" if rule.is_enabled else "disabled"
    else:
        event_type = "updated"

    safe_changes = {
        k: (v.value if hasattr(v, "value") else v)
        for k, v in changes.items()
    }
    record_policy_audit(
        db,
        workspace_id=workspace_id,
        policy_rule_id=rule.id,
        actor_user_id=principal.user_id,
        event_type=event_type,
        rule_code=rule.code,
        rule_version=rule.version,
        changes=safe_changes,
    )
    db.flush()
    db.refresh(rule)
    db.commit()
    return ApiResponse(data=PolicyRuleEngineOut.from_orm_rule(rule), meta=_meta(request))


@router.delete(
    "/rules/{rule_id}",
    response_model=ApiResponse[dict[str, bool]],
    summary="Soft-delete and disable a policy rule with audit trail",
)
def delete_engine_rule(
    workspace_id: uuid.UUID,
    rule_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, bool]]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=ADMIN_ROLES)
    rule = get_workspace_record(db, PolicyRule, workspace_id, rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail="Policy rule not found.")
    rule.deleted_at = datetime.now(timezone.utc)
    rule.is_enabled = False
    rule.version += 1
    rule.updated_by_user_id = principal.user_id
    record_policy_audit(
        db,
        workspace_id=workspace_id,
        policy_rule_id=rule.id,
        actor_user_id=principal.user_id,
        event_type="deleted",
        rule_code=rule.code,
        rule_version=rule.version,
        changes={"deleted": True},
    )
    db.commit()
    return ApiResponse(data={"deleted": True}, meta=_meta(request))


@router.get(
    "/rules/audit",
    response_model=ApiResponse[PaginatedData[PolicyRuleAuditOut]],
    summary="List append-only policy rule change audit logs",
)
def list_policy_audit_logs(
    workspace_id: uuid.UUID,
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=30, ge=1, le=100),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[PaginatedData[PolicyRuleAuditOut]]:
    require_workspace_membership(db, principal, workspace_id)
    q = db.query(PolicyRuleAuditLog).filter(PolicyRuleAuditLog.workspace_id == workspace_id)
    items, total = paginate_query(
        q, page=page, page_size=page_size, order_by_col=PolicyRuleAuditLog.created_at
    )
    return ApiResponse(
        data=PaginatedData(
            items=[PolicyRuleAuditOut.from_orm_audit(r) for r in items],
            total=total,
            page=page,
            page_size=page_size,
        ),
        meta=_meta(request),
    )


@router.post(
    "/evaluate/proposals/{proposal_id}",
    response_model=ApiResponse[PolicyDecisionOut],
    status_code=status.HTTP_201_CREATED,
    summary="Deterministically evaluate a proposal and persist immutable SecurityDecision (never executes)",
)
def evaluate_proposal(
    workspace_id: uuid.UUID,
    proposal_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[PolicyDecisionOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=EVAL_ROLES)
    proposal = get_workspace_record(db, ActionProposal, workspace_id, proposal_id)
    if proposal is None:
        raise HTTPException(status_code=404, detail="Action proposal not found.")
    decision = evaluate_proposal_policy(db, workspace_id=workspace_id, proposal=proposal)
    return ApiResponse(data=PolicyDecisionOut.from_orm_decision(decision), meta=_meta(request))


@router.get(
    "/decisions",
    response_model=ApiResponse[PaginatedData[PolicyDecisionOut]],
    summary="List immutable policy engine decisions",
)
def list_decisions(
    workspace_id: uuid.UUID,
    request: Request,
    verdict: VerdictType | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[PaginatedData[PolicyDecisionOut]]:
    require_workspace_membership(db, principal, workspace_id)
    q = db.query(SecurityDecision).filter(SecurityDecision.workspace_id == workspace_id)
    if verdict is not None:
        q = q.filter(SecurityDecision.verdict == verdict)
    items, total = paginate_query(
        q, page=page, page_size=page_size, order_by_col=SecurityDecision.created_at
    )
    return ApiResponse(
        data=PaginatedData(
            items=[PolicyDecisionOut.from_orm_decision(d) for d in items],
            total=total,
            page=page,
            page_size=page_size,
        ),
        meta=_meta(request),
    )


@router.get(
    "/decisions/{decision_id}",
    response_model=ApiResponse[PolicyDecisionOut],
    summary="Retrieve a single immutable policy decision",
)
def get_decision(
    workspace_id: uuid.UUID,
    decision_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[PolicyDecisionOut]:
    require_workspace_membership(db, principal, workspace_id)
    decision = get_workspace_record(db, SecurityDecision, workspace_id, decision_id)
    if decision is None:
        raise HTTPException(status_code=404, detail="Security decision not found.")
    return ApiResponse(data=PolicyDecisionOut.from_orm_decision(decision), meta=_meta(request))
