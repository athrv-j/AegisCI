"""Phase 10 workspace-scoped Provenance Tracking API routes."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_principal
from app.core.security import AuthenticatedPrincipal, require_workspace_membership
from app.database.connection import get_db
from app.models.enums import ProvenanceSourceType
from app.models.runtime import ProvenanceRecord
from app.repositories.workspace_repo import get_workspace_record, paginate_query
from app.schemas.common import ApiMeta, ApiResponse
from app.schemas.resources import PaginatedData
from app.services.provenance import verify_provenance_digest

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/provenance", tags=["provenance"])


class ProvenanceNodeOut(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    proposal_id: uuid.UUID
    agent_id: uuid.UUID | None = None
    parent_record_id: uuid.UUID | None = None
    root_record_id: uuid.UUID | None = None
    sequence_number: int
    event_type: str
    correlation_id: str | None = None
    source_type: ProvenanceSourceType
    source_ref: str
    is_trusted: bool
    content_sha256: str | None = None
    attributes_json: dict
    created_at: str

    @classmethod
    def from_orm_node(cls, r: ProvenanceRecord) -> "ProvenanceNodeOut":
        return cls(
            id=r.id,
            workspace_id=r.workspace_id,
            proposal_id=r.proposal_id,
            agent_id=r.agent_id,
            parent_record_id=r.parent_record_id,
            root_record_id=r.root_record_id,
            sequence_number=r.sequence_number,
            event_type=r.event_type,
            correlation_id=r.correlation_id,
            source_type=r.source_type,
            source_ref=r.source_ref,
            is_trusted=r.is_trusted,
            content_sha256=r.content_sha256,
            attributes_json=r.attributes_json or {},
            created_at=r.created_at.isoformat(),
        )


def _meta(request: Request) -> ApiMeta:
    return ApiMeta(request_id=getattr(request.state, "request_id", None))


@router.get("", response_model=ApiResponse[PaginatedData[ProvenanceNodeOut]])
def list_provenance_events(
    workspace_id: uuid.UUID,
    request: Request,
    source_type: ProvenanceSourceType | None = None,
    event_type: str | None = None,
    correlation_id: str | None = None,
    q: str | None = Query(default=None, max_length=200),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[PaginatedData[ProvenanceNodeOut]]:
    require_workspace_membership(db, principal, workspace_id)
    query = db.query(ProvenanceRecord).filter(ProvenanceRecord.workspace_id == workspace_id)
    if source_type is not None:
        query = query.filter(ProvenanceRecord.source_type == source_type)
    if event_type:
        query = query.filter(ProvenanceRecord.event_type == event_type)
    if correlation_id:
        query = query.filter(ProvenanceRecord.correlation_id == correlation_id)
    if q:
        query = query.filter(ProvenanceRecord.source_ref.ilike(f"%{q.strip()}%"))
    items, total = paginate_query(
        query, page=page, page_size=page_size, order_by_col=ProvenanceRecord.created_at
    )
    return ApiResponse(
        data=PaginatedData(
            items=[ProvenanceNodeOut.from_orm_node(i) for i in items],
            total=total,
            page=page,
            page_size=page_size,
        ),
        meta=_meta(request),
    )


@router.get("/proposals/{proposal_id}", response_model=ApiResponse[list[ProvenanceNodeOut]])
def get_proposal_provenance(
    workspace_id: uuid.UUID,
    proposal_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[list[ProvenanceNodeOut]]:
    require_workspace_membership(db, principal, workspace_id)
    rows = (
        db.query(ProvenanceRecord)
        .filter(
            ProvenanceRecord.workspace_id == workspace_id,
            ProvenanceRecord.proposal_id == proposal_id,
        )
        .order_by(ProvenanceRecord.sequence_number.asc(), ProvenanceRecord.created_at.asc())
        .all()
    )
    return ApiResponse(
        data=[ProvenanceNodeOut.from_orm_node(r) for r in rows],
        meta=_meta(request),
    )


@router.get("/traces/{root_id}", response_model=ApiResponse[list[ProvenanceNodeOut]])
def get_root_trace(
    workspace_id: uuid.UUID,
    root_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[list[ProvenanceNodeOut]]:
    require_workspace_membership(db, principal, workspace_id)
    rows = (
        db.query(ProvenanceRecord)
        .filter(
            ProvenanceRecord.workspace_id == workspace_id,
            ProvenanceRecord.root_record_id == root_id,
        )
        .order_by(ProvenanceRecord.sequence_number.asc(), ProvenanceRecord.created_at.asc())
        .all()
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Provenance trace not found.")
    return ApiResponse(
        data=[ProvenanceNodeOut.from_orm_node(r) for r in rows],
        meta=_meta(request),
    )


@router.get("/{record_id}/lineage", response_model=ApiResponse[dict])
def get_record_lineage(
    workspace_id: uuid.UUID,
    record_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[dict]:
    require_workspace_membership(db, principal, workspace_id)
    node = get_workspace_record(db, ProvenanceRecord, workspace_id, record_id)
    if node is None:
        raise HTTPException(status_code=404, detail="Provenance record not found.")

    parent = (
        get_workspace_record(db, ProvenanceRecord, workspace_id, node.parent_record_id)
        if node.parent_record_id
        else None
    )
    children = (
        db.query(ProvenanceRecord)
        .filter(
            ProvenanceRecord.workspace_id == workspace_id,
            ProvenanceRecord.parent_record_id == node.id,
        )
        .order_by(ProvenanceRecord.sequence_number.asc())
        .all()
    )
    return ApiResponse(
        data={
            "node": ProvenanceNodeOut.from_orm_node(node).model_dump(mode="json"),
            "parent": ProvenanceNodeOut.from_orm_node(parent).model_dump(mode="json") if parent else None,
            "children": [ProvenanceNodeOut.from_orm_node(c).model_dump(mode="json") for c in children],
        },
        meta=_meta(request),
    )


@router.post("/{record_id}/verify", response_model=ApiResponse[dict])
def verify_record_digest(
    workspace_id: uuid.UUID,
    record_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[dict]:
    require_workspace_membership(db, principal, workspace_id)
    node = get_workspace_record(db, ProvenanceRecord, workspace_id, record_id)
    if node is None:
        raise HTTPException(status_code=404, detail="Provenance record not found.")
    return ApiResponse(data=verify_provenance_digest(node), meta=_meta(request))
