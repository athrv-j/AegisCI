"""Phase 13 workspace-scoped Security Digital Twin API routes."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_principal
from app.core.security import AuthenticatedPrincipal, require_workspace_membership
from app.database.connection import get_db
from app.models.governance import Repository
from app.models.enums import WorkspaceRole
from app.models.runtime import ActionProposal, TwinSimulationRun, TwinSnapshot
from app.repositories.workspace_repo import (
    assert_belongs_to_workspace,
    get_workspace_record,
    paginate_query,
)
from app.schemas.common import ApiMeta, ApiResponse
from app.schemas.resources import PaginatedData
from app.services.digital_twin import (
    SUPPORTED_SIMULATION_ACTIONS,
    compute_state_sha256,
    run_proposal_simulation,
)

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/digital-twin", tags=["digital-twin"])

WRITE_ROLES = (WorkspaceRole.OWNER, WorkspaceRole.ADMIN, WorkspaceRole.DEVELOPER)


class SnapshotCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=160)
    repository_id: uuid.UUID | None = None
    source: str = Field(default="manual_synthetic", max_length=80)
    completeness: Literal["complete", "partial", "stale"] = "complete"
    state_json: dict[str, Any] = Field(default_factory=dict)
    expires_at: datetime | None = None


class SimulationRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    snapshot_id: uuid.UUID | None = None


class SnapshotOut(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    repository_id: uuid.UUID | None = None
    name: str
    version: int
    source: str
    completeness: str
    state_json: dict[str, Any]
    state_sha256: str
    captured_at: str
    expires_at: str | None = None

    @classmethod
    def from_orm_item(cls, s: TwinSnapshot) -> "SnapshotOut":
        return cls(
            id=s.id,
            workspace_id=s.workspace_id,
            repository_id=s.repository_id,
            name=s.name,
            version=s.version,
            source=s.source,
            completeness=s.completeness,
            state_json=s.state_json or {},
            state_sha256=s.state_sha256,
            captured_at=s.captured_at.isoformat(),
            expires_at=s.expires_at.isoformat() if s.expires_at else None,
        )


class SimulationRunOut(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    snapshot_id: uuid.UUID | None = None
    proposal_id: uuid.UUID
    contract_version_id: uuid.UUID | None = None
    verification_id: uuid.UUID | None = None
    decision_id: uuid.UUID | None = None
    status: str
    action_type: str
    snapshot_completeness: str
    uncertainty: str
    before_state: dict[str, Any]
    after_state: dict[str, Any]
    diff: list[dict[str, Any]]
    affected_resources: list[str]
    consequences: list[str]
    assumptions: list[str]
    unsupported_effects: list[str]
    warnings: list[str]
    simulation_hash: str
    is_simulation: Literal[True] = True
    real_systems_modified: Literal[False] = False
    created_at: str

    @classmethod
    def from_orm_item(cls, r: TwinSimulationRun) -> "SimulationRunOut":
        return cls(
            id=r.id,
            workspace_id=r.workspace_id,
            snapshot_id=r.snapshot_id,
            proposal_id=r.proposal_id,
            contract_version_id=r.contract_version_id,
            verification_id=r.verification_id,
            decision_id=r.decision_id,
            status=r.status,
            action_type=r.action_type,
            snapshot_completeness=r.snapshot_completeness,
            uncertainty=r.uncertainty,
            before_state=r.before_state_json or {},
            after_state=r.after_state_json or {},
            diff=r.diff_json or [],
            affected_resources=r.affected_resources_json or [],
            consequences=r.consequences_json or [],
            assumptions=r.assumptions_json or [],
            unsupported_effects=r.unsupported_effects_json or [],
            warnings=r.warnings_json or [],
            simulation_hash=r.simulation_hash,
            is_simulation=True,
            real_systems_modified=False,
            created_at=r.created_at.isoformat(),
        )


def _meta(request: Request) -> ApiMeta:
    return ApiMeta(request_id=getattr(request.state, "request_id", None))


@router.get("/supported-actions", response_model=ApiResponse[list[str]])
def list_supported_actions(
    workspace_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[list[str]]:
    require_workspace_membership(db, principal, workspace_id)
    return ApiResponse(data=list(SUPPORTED_SIMULATION_ACTIONS), meta=_meta(request))


@router.post("/snapshots", response_model=ApiResponse[SnapshotOut], status_code=status.HTTP_201_CREATED)
def create_snapshot(
    workspace_id: uuid.UUID,
    payload: SnapshotCreateRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[SnapshotOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=WRITE_ROLES)
    assert_belongs_to_workspace(db, Repository, workspace_id, payload.repository_id, label="repository")

    latest_ver = (
        db.query(TwinSnapshot.version)
        .filter(
            TwinSnapshot.workspace_id == workspace_id,
            TwinSnapshot.name == payload.name.strip(),
        )
        .order_by(TwinSnapshot.version.desc())
        .first()
    )
    next_ver = (latest_ver[0] + 1) if latest_ver else 1

    snap = TwinSnapshot(
        workspace_id=workspace_id,
        repository_id=payload.repository_id,
        created_by_user_id=principal.user_id,
        name=payload.name.strip(),
        version=next_ver,
        source=payload.source,
        completeness=payload.completeness,
        state_json=payload.state_json,
        state_sha256=compute_state_sha256(payload.state_json),
        captured_at=datetime.now(timezone.utc),
        expires_at=payload.expires_at,
    )
    db.add(snap)
    db.flush()
    db.refresh(snap)
    db.commit()
    return ApiResponse(data=SnapshotOut.from_orm_item(snap), meta=_meta(request))


@router.get("/snapshots", response_model=ApiResponse[PaginatedData[SnapshotOut]])
def list_snapshots(
    workspace_id: uuid.UUID,
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[PaginatedData[SnapshotOut]]:
    require_workspace_membership(db, principal, workspace_id)
    q = db.query(TwinSnapshot).filter(TwinSnapshot.workspace_id == workspace_id)
    items, total = paginate_query(q, page=page, page_size=page_size, order_by_col=TwinSnapshot.created_at)
    return ApiResponse(
        data=PaginatedData(
            items=[SnapshotOut.from_orm_item(i) for i in items],
            total=total,
            page=page,
            page_size=page_size,
        ),
        meta=_meta(request),
    )


@router.get("/snapshots/{snapshot_id}", response_model=ApiResponse[SnapshotOut])
def get_snapshot(
    workspace_id: uuid.UUID,
    snapshot_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[SnapshotOut]:
    require_workspace_membership(db, principal, workspace_id)
    snap = get_workspace_record(db, TwinSnapshot, workspace_id, snapshot_id)
    if snap is None:
        raise HTTPException(status_code=404, detail="Snapshot not found.")
    return ApiResponse(data=SnapshotOut.from_orm_item(snap), meta=_meta(request))


@router.post(
    "/simulations/proposals/{proposal_id}",
    response_model=ApiResponse[SimulationRunOut],
    status_code=status.HTTP_201_CREATED,
)
def simulate_proposal(
    workspace_id: uuid.UUID,
    proposal_id: uuid.UUID,
    request: Request,
    payload: SimulationRunRequest | None = None,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[SimulationRunOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=WRITE_ROLES)
    proposal = get_workspace_record(db, ActionProposal, workspace_id, proposal_id)
    if proposal is None:
        raise HTTPException(status_code=404, detail="Action proposal not found.")

    snapshot: TwinSnapshot | None = None
    if payload and payload.snapshot_id is not None:
        snapshot = get_workspace_record(db, TwinSnapshot, workspace_id, payload.snapshot_id)
        if snapshot is None:
            raise HTTPException(status_code=404, detail="Snapshot not found in this workspace.")
    elif proposal.repository_id is not None:
        snapshot = (
            db.query(TwinSnapshot)
            .filter(
                TwinSnapshot.workspace_id == workspace_id,
                TwinSnapshot.repository_id == proposal.repository_id,
            )
            .order_by(TwinSnapshot.created_at.desc())
            .first()
        )

    run = run_proposal_simulation(
        db, workspace_id=workspace_id, proposal=proposal, snapshot=snapshot
    )
    return ApiResponse(data=SimulationRunOut.from_orm_item(run), meta=_meta(request))


@router.get("/simulations", response_model=ApiResponse[PaginatedData[SimulationRunOut]])
def list_simulations(
    workspace_id: uuid.UUID,
    request: Request,
    sim_status: str | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[PaginatedData[SimulationRunOut]]:
    require_workspace_membership(db, principal, workspace_id)
    q = db.query(TwinSimulationRun).filter(TwinSimulationRun.workspace_id == workspace_id)
    if sim_status:
        q = q.filter(TwinSimulationRun.status == sim_status)
    items, total = paginate_query(
        q, page=page, page_size=page_size, order_by_col=TwinSimulationRun.created_at
    )
    return ApiResponse(
        data=PaginatedData(
            items=[SimulationRunOut.from_orm_item(i) for i in items],
            total=total,
            page=page,
            page_size=page_size,
        ),
        meta=_meta(request),
    )


@router.get("/simulations/{run_id}", response_model=ApiResponse[SimulationRunOut])
def get_simulation_run(
    workspace_id: uuid.UUID,
    run_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[SimulationRunOut]:
    require_workspace_membership(db, principal, workspace_id)
    run = get_workspace_record(db, TwinSimulationRun, workspace_id, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Simulation run not found.")
    return ApiResponse(data=SimulationRunOut.from_orm_item(run), meta=_meta(request))


@router.get("/simulations/{run_id}/diff", response_model=ApiResponse[dict])
def get_simulation_diff(
    workspace_id: uuid.UUID,
    run_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[dict]:
    require_workspace_membership(db, principal, workspace_id)
    run = get_workspace_record(db, TwinSimulationRun, workspace_id, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Simulation run not found.")
    return ApiResponse(
        data={
            "run_id": str(run.id),
            "status": run.status,
            "is_simulation": True,
            "real_systems_modified": False,
            "snapshot_completeness": run.snapshot_completeness,
            "uncertainty": run.uncertainty,
            "diff": run.diff_json or [],
            "affected_resources": run.affected_resources_json or [],
            "consequences": run.consequences_json or [],
            "assumptions": run.assumptions_json or [],
            "unsupported_effects": run.unsupported_effects_json or [],
            "warnings": run.warnings_json or [],
            "simulation_hash": run.simulation_hash,
        },
        meta=_meta(request),
    )
