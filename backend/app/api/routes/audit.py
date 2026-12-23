"""Phase 17 workspace-scoped read-only Audit Integrity & Receipts API routes.

No PUT, PATCH, or DELETE endpoints are exposed on audit receipts.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_principal
from app.core.security import AuthenticatedPrincipal, require_workspace_membership
from app.database.connection import get_db
from app.models.runtime import AuditReceipt
from app.repositories.workspace_repo import get_workspace_record, paginate_query
from app.schemas.common import ApiMeta, ApiResponse
from app.schemas.resources import PaginatedData
from app.services.audit_receipts import (
    DBA_IMMUTABILITY_DISCLAIMER,
    EXTERNAL_ANCHORING_NOTE,
    redact_secrets,
    verify_audit_chain,
    verify_single_receipt,
)

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/audit", tags=["audit"])


class AuditReceiptDetailOut(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    sequence_number: int
    schema_version: str
    event_type: str
    event_ref_type: str
    event_ref_id: str
    decision_id: uuid.UUID | None = None
    proposal_id: uuid.UUID | None = None
    contract_version_id: uuid.UUID | None = None
    verification_id: uuid.UUID | None = None
    simulation_run_id: uuid.UUID | None = None
    approval_request_id: uuid.UUID | None = None
    execution_attempt_id: uuid.UUID | None = None
    policy_version_snapshot: str | None = None
    actor_user_id: uuid.UUID | None = None
    receipt_hash: str
    previous_receipt_hash: str | None = None
    envelope: dict[str, Any]
    audit_status: str
    recorded_at: str
    created_at: str

    @classmethod
    def from_orm_item(cls, r: AuditReceipt) -> "AuditReceiptDetailOut":
        return cls(
            id=r.id,
            workspace_id=r.workspace_id,
            sequence_number=r.sequence_number,
            schema_version=r.schema_version,
            event_type=r.event_type,
            event_ref_type=r.event_ref_type,
            event_ref_id=r.event_ref_id,
            decision_id=r.decision_id,
            proposal_id=r.proposal_id,
            contract_version_id=r.contract_version_id,
            verification_id=r.verification_id,
            simulation_run_id=r.simulation_run_id,
            approval_request_id=r.approval_request_id,
            execution_attempt_id=r.execution_attempt_id,
            policy_version_snapshot=r.policy_version_snapshot,
            actor_user_id=r.actor_user_id,
            receipt_hash=r.receipt_hash,
            previous_receipt_hash=r.previous_receipt_hash,
            envelope=redact_secrets(r.envelope_json or {}),
            audit_status=r.audit_status,
            recorded_at=r.recorded_at.isoformat(),
            created_at=r.created_at.isoformat(),
        )


def _meta(request: Request) -> ApiMeta:
    return ApiMeta(request_id=getattr(request.state, "request_id", None))


@router.get("/receipts", response_model=ApiResponse[PaginatedData[AuditReceiptDetailOut]])
def list_receipts(
    workspace_id: uuid.UUID,
    request: Request,
    event_type: str | None = Query(default=None),
    proposal_id: uuid.UUID | None = Query(default=None),
    decision_id: uuid.UUID | None = Query(default=None),
    approval_request_id: uuid.UUID | None = Query(default=None),
    execution_attempt_id: uuid.UUID | None = Query(default=None),
    from_seq: int | None = Query(default=None, ge=1),
    to_seq: int | None = Query(default=None, ge=1),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[PaginatedData[AuditReceiptDetailOut]]:
    require_workspace_membership(db, principal, workspace_id)
    q = db.query(AuditReceipt).filter(AuditReceipt.workspace_id == workspace_id)
    if event_type:
        q = q.filter(AuditReceipt.event_type == event_type)
    if proposal_id is not None:
        q = q.filter(AuditReceipt.proposal_id == proposal_id)
    if decision_id is not None:
        q = q.filter(AuditReceipt.decision_id == decision_id)
    if approval_request_id is not None:
        q = q.filter(AuditReceipt.approval_request_id == approval_request_id)
    if execution_attempt_id is not None:
        q = q.filter(AuditReceipt.execution_attempt_id == execution_attempt_id)
    if from_seq is not None:
        q = q.filter(AuditReceipt.sequence_number >= from_seq)
    if to_seq is not None:
        q = q.filter(AuditReceipt.sequence_number <= to_seq)

    items, total = paginate_query(
        q, page=page, page_size=page_size, order_by_col=AuditReceipt.sequence_number
    )
    return ApiResponse(
        data=PaginatedData(
            items=[AuditReceiptDetailOut.from_orm_item(i) for i in items],
            total=total,
            page=page,
            page_size=page_size,
        ),
        meta=_meta(request),
    )


@router.get("/receipts/{receipt_id}", response_model=ApiResponse[AuditReceiptDetailOut])
def get_receipt(
    workspace_id: uuid.UUID,
    receipt_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[AuditReceiptDetailOut]:
    require_workspace_membership(db, principal, workspace_id)
    receipt = get_workspace_record(db, AuditReceipt, workspace_id, receipt_id)
    if receipt is None:
        raise HTTPException(status_code=404, detail="Audit receipt not found.")
    return ApiResponse(data=AuditReceiptDetailOut.from_orm_item(receipt), meta=_meta(request))


@router.get("/receipts/{receipt_id}/verify", response_model=ApiResponse[dict])
def verify_receipt(
    workspace_id: uuid.UUID,
    receipt_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[dict]:
    require_workspace_membership(db, principal, workspace_id)
    receipt = get_workspace_record(db, AuditReceipt, workspace_id, receipt_id)
    if receipt is None:
        raise HTTPException(status_code=404, detail="Audit receipt not found.")
    return ApiResponse(data=verify_single_receipt(receipt), meta=_meta(request))


@router.get("/verify-chain", response_model=ApiResponse[dict])
def verify_chain_endpoint(
    workspace_id: uuid.UUID,
    request: Request,
    from_seq: int | None = Query(default=None, ge=1),
    to_seq: int | None = Query(default=None, ge=1),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[dict]:
    require_workspace_membership(db, principal, workspace_id)
    return ApiResponse(
        data=verify_audit_chain(db, workspace_id=workspace_id, from_seq=from_seq, to_seq=to_seq),
        meta=_meta(request),
    )


@router.get("/export", response_model=ApiResponse[dict])
def export_receipts(
    workspace_id: uuid.UUID,
    request: Request,
    from_seq: int | None = Query(default=None, ge=1),
    to_seq: int | None = Query(default=None, ge=1),
    limit: int = Query(default=500, ge=1, le=2000),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[dict]:
    require_workspace_membership(db, principal, workspace_id)
    q = db.query(AuditReceipt).filter(AuditReceipt.workspace_id == workspace_id)
    if from_seq is not None:
        q = q.filter(AuditReceipt.sequence_number >= from_seq)
    if to_seq is not None:
        q = q.filter(AuditReceipt.sequence_number <= to_seq)
    rows = q.order_by(AuditReceipt.sequence_number.asc()).limit(limit).all()
    verification = verify_audit_chain(db, workspace_id=workspace_id, from_seq=from_seq, to_seq=to_seq)
    return ApiResponse(
        data={
            "workspace_id": str(workspace_id),
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "count": len(rows),
            "chain_verification": verification,
            "dba_immutability_disclaimer": DBA_IMMUTABILITY_DISCLAIMER,
            "external_anchoring_note": EXTERNAL_ANCHORING_NOTE,
            "receipts": [AuditReceiptDetailOut.from_orm_item(r).model_dump(mode="json") for r in rows],
        },
        meta=_meta(request),
    )
