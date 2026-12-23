"""Phase 8 Intent Contract Engine API routes."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_principal
from app.core.config import get_settings
from app.core.security import (
    AuthenticatedPrincipal,
    auth_rate_limiter,
    require_workspace_membership,
)
from app.database.connection import get_db
from app.models.enums import ContractStatus, WorkspaceRole
from app.models.governance import ContractVersion, IntentContract, Repository
from app.repositories.workspace_repo import (
    assert_belongs_to_workspace,
    get_workspace_record,
    paginate_query,
)
from app.schemas.common import ApiMeta, ApiResponse
from app.schemas.contracts import (
    ContractDraftRequest,
    ContractImportRequest,
    ContractMatchResult,
    ContractTemplateOut,
    ContractValidationResult,
    ContractVersionCreateRequest,
    ContractVersionOut,
    ContractVersionSpec,
    ContractYamlOut,
    IntentContractCreateRequest,
    IntentContractOut,
    IntentContractUpdateRequest,
    NormalizedActionProposal,
)
from app.schemas.resources import PaginatedData
from app.services.contract_documents import (
    ContractDocumentError,
    export_contract_yaml,
    list_templates,
    parse_contract_yaml,
)
from app.services.contract_drafting import draft_contract
from app.services.contract_engine import (
    compute_contract_sha256,
    match_action_to_contract,
    validate_contract_version,
)
from app.services.triage_agent import AgentProviderError

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/contracts", tags=["contracts"])

WRITE_ROLES = (WorkspaceRole.OWNER, WorkspaceRole.ADMIN, WorkspaceRole.DEVELOPER)
APPROVE_ROLES = (WorkspaceRole.OWNER, WorkspaceRole.ADMIN)


def _meta(request: Request) -> ApiMeta:
    return ApiMeta(request_id=getattr(request.state, "request_id", None))


def _apply_spec_to_version(version: ContractVersion, spec: ContractVersionSpec) -> None:
    version.allowed_actions = list(spec.allowed_actions)
    version.denied_actions = list(spec.denied_actions)
    version.allowed_resources = list(spec.allowed_resources)
    version.restricted_resources = list(spec.restricted_resources)
    version.allowed_paths = list(spec.allowed_resources)
    version.forbidden_paths = list(spec.restricted_resources)
    version.parameter_constraints = {k: v.model_dump() for k, v in spec.parameter_constraints.items()}
    version.approval_requirements = spec.approval_requirements.model_dump()
    version.risk_limits = spec.risk_limits.model_dump()
    version.scope_constraints = {"allow_unexpected_parameters": spec.allow_unexpected_parameters}
    version.expires_at = spec.expires_at


def _get_versions(db: Session, workspace_id: uuid.UUID, contract_id: uuid.UUID) -> list[ContractVersion]:
    return (
        db.query(ContractVersion)
        .filter(
            ContractVersion.workspace_id == workspace_id,
            ContractVersion.contract_id == contract_id,
        )
        .order_by(ContractVersion.version_number.desc())
        .all()
    )


def _serialize_contract(db: Session, contract: IntentContract) -> IntentContractOut:
    versions = _get_versions(db, contract.workspace_id, contract.id)
    latest = versions[0] if versions else None
    active = next((v for v in versions if v.status == ContractStatus.ACTIVE), None)
    return IntentContractOut(
        id=contract.id,
        workspace_id=contract.workspace_id,
        repository_id=contract.repository_id,
        owner_user_id=contract.owner_user_id,
        code=contract.code,
        title=contract.title,
        description=contract.description,
        task_statement=contract.task_statement,
        status=contract.status,
        max_drift_score=contract.max_drift_score,
        current_version_number=contract.current_version_number,
        expires_at=contract.expires_at,
        created_at=contract.created_at,
        updated_at=contract.updated_at,
        active_version=ContractVersionOut.model_validate(active) if active else None,
        latest_version=ContractVersionOut.model_validate(latest) if latest else None,
    )


def _sync_expiration(contract: IntentContract, version: ContractVersion | None) -> None:
    if contract.status != ContractStatus.ACTIVE:
        return
    exp = (version.expires_at if version and version.expires_at else contract.expires_at)
    if exp is None:
        return
    exp_utc = exp if exp.tzinfo else exp.replace(tzinfo=timezone.utc)
    if exp_utc <= datetime.now(timezone.utc):
        contract.status = ContractStatus.EXPIRED
        if version is not None:
            version.status = ContractStatus.EXPIRED


@router.post("", response_model=ApiResponse[IntentContractOut], status_code=status.HTTP_201_CREATED)
def create_contract(
    workspace_id: uuid.UUID,
    payload: IntentContractCreateRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[IntentContractOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=WRITE_ROLES)
    assert_belongs_to_workspace(db, Repository, workspace_id, payload.repository_id, label="repository")

    contract = IntentContract(
        workspace_id=workspace_id,
        repository_id=payload.repository_id,
        owner_user_id=principal.user_id,
        code=payload.code.strip().upper(),
        title=payload.title.strip(),
        description=payload.description,
        task_statement=payload.task_statement.strip(),
        status=ContractStatus.DRAFT,
        max_drift_score=payload.max_drift_score,
        current_version_number=1,
        expires_at=payload.expires_at,
    )
    db.add(contract)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A contract with this code already exists in the workspace.",
        ) from exc

    version = ContractVersion(
        workspace_id=workspace_id,
        contract_id=contract.id,
        version_number=1,
        status=ContractStatus.DRAFT,
        is_immutable=False,
    )
    _apply_spec_to_version(version, payload.spec)
    if version.expires_at is None:
        version.expires_at = payload.expires_at
    db.add(version)
    db.flush()
    db.refresh(contract)
    serialized = _serialize_contract(db, contract)
    db.commit()
    return ApiResponse(data=serialized, meta=_meta(request))


@router.get("", response_model=ApiResponse[PaginatedData[IntentContractOut]])
def list_contracts(
    workspace_id: uuid.UUID,
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    contract_status: ContractStatus | None = Query(default=None, alias="status"),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[PaginatedData[IntentContractOut]]:
    require_workspace_membership(db, principal, workspace_id)
    q = db.query(IntentContract).filter(
        IntentContract.workspace_id == workspace_id,
        IntentContract.deleted_at.is_(None),
    )
    if contract_status is not None:
        q = q.filter(IntentContract.status == contract_status)
    items, total = paginate_query(
        q, page=page, page_size=page_size, order_by_col=IntentContract.updated_at
    )
    return ApiResponse(
        data=PaginatedData(
            items=[_serialize_contract(db, c) for c in items],
            total=total,
            page=page,
            page_size=page_size,
        ),
        meta=_meta(request),
    )


@router.get("/templates", response_model=ApiResponse[list[ContractTemplateOut]])
def get_contract_templates(
    workspace_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[list[ContractTemplateOut]]:
    require_workspace_membership(db, principal, workspace_id)
    return ApiResponse(
        data=[ContractTemplateOut(**t) for t in list_templates()], meta=_meta(request)
    )


@router.post(
    "/import",
    response_model=ApiResponse[IntentContractOut],
    status_code=status.HTTP_201_CREATED,
    summary="Create a draft contract from YAML",
)
def import_contract(
    workspace_id: uuid.UUID,
    payload: ContractImportRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[IntentContractOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=WRITE_ROLES)
    try:
        document = parse_contract_yaml(payload.yaml)
    except ContractDocumentError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    repository_id = None
    if document.repository:
        repository = (
            db.query(Repository)
            .filter(
                Repository.workspace_id == workspace_id,
                func.lower(Repository.full_name) == document.repository.lower(),
                Repository.deleted_at.is_(None),
            )
            .order_by(Repository.created_at)
            .first()
        )
        if repository is None:
            raise HTTPException(
                status_code=422,
                detail=f"Repository '{document.repository}' is not in this workspace.",
            )
        repository_id = repository.id
    body = IntentContractCreateRequest(
        **document.model_dump(exclude={"repository"}), repository_id=repository_id
    )
    return create_contract(workspace_id, body, request, principal, db)


@router.post(
    "/draft",
    response_model=ApiResponse[ContractYamlOut],
    summary="Suggest contract YAML with the live model (nothing is saved)",
)
def draft_contract_yaml(
    workspace_id: uuid.UUID,
    payload: ContractDraftRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[ContractYamlOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=WRITE_ROLES)
    settings = get_settings()
    if not settings.is_llm_configured:
        raise HTTPException(
            status_code=503, detail="AI drafting is off because no live model is configured."
        )
    auth_rate_limiter.check(
        key=f"contract-draft:{principal.user_id}", max_requests=10, window_seconds=60
    )
    try:
        text, notes = draft_contract(payload.task_statement.strip(), settings=settings)
    except AgentProviderError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    return ApiResponse(data=ContractYamlOut(yaml=text, notes=notes), meta=_meta(request))


@router.get("/{contract_id}/export", response_model=ApiResponse[ContractYamlOut])
def export_contract(
    workspace_id: uuid.UUID,
    contract_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[ContractYamlOut]:
    """Export the newest version, which may be a draft."""
    require_workspace_membership(db, principal, workspace_id)
    contract = get_workspace_record(db, IntentContract, workspace_id, contract_id)
    if contract is None:
        raise HTTPException(status_code=404, detail="Intent contract not found.")
    versions = _get_versions(db, workspace_id, contract.id)
    if not versions:
        raise HTTPException(status_code=404, detail="Contract has no versions.")
    repository = (
        get_workspace_record(db, Repository, workspace_id, contract.repository_id)
        if contract.repository_id
        else None
    )
    text = export_contract_yaml(contract, versions[0], repository.full_name if repository else None)
    return ApiResponse(data=ContractYamlOut(yaml=text), meta=_meta(request))


@router.get("/{contract_id}", response_model=ApiResponse[IntentContractOut])
def get_contract(
    workspace_id: uuid.UUID,
    contract_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[IntentContractOut]:
    require_workspace_membership(db, principal, workspace_id)
    contract = get_workspace_record(db, IntentContract, workspace_id, contract_id)
    if contract is None:
        raise HTTPException(status_code=404, detail="Intent contract not found.")
    return ApiResponse(data=_serialize_contract(db, contract), meta=_meta(request))


@router.patch("/{contract_id}", response_model=ApiResponse[IntentContractOut])
def update_draft_contract(
    workspace_id: uuid.UUID,
    contract_id: uuid.UUID,
    payload: IntentContractUpdateRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[IntentContractOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=WRITE_ROLES)
    contract = get_workspace_record(db, IntentContract, workspace_id, contract_id)
    if contract is None:
        raise HTTPException(status_code=404, detail="Intent contract not found.")

    versions = _get_versions(db, workspace_id, contract.id)
    latest = versions[0] if versions else None
    if latest is None or latest.is_immutable or latest.status != ContractStatus.DRAFT:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Activated or immutable contract versions cannot be modified. Create a new version instead.",
        )

    if payload.repository_id is not None:
        assert_belongs_to_workspace(db, Repository, workspace_id, payload.repository_id, label="repository")
        contract.repository_id = payload.repository_id
    if payload.title is not None:
        contract.title = payload.title.strip()
    if payload.description is not None:
        contract.description = payload.description
    if payload.task_statement is not None:
        contract.task_statement = payload.task_statement.strip()
    if payload.max_drift_score is not None:
        contract.max_drift_score = payload.max_drift_score
    if payload.expires_at is not None:
        contract.expires_at = payload.expires_at
        latest.expires_at = payload.expires_at
    if payload.spec is not None:
        _apply_spec_to_version(latest, payload.spec)

    db.flush()
    db.refresh(contract)
    serialized = _serialize_contract(db, contract)
    db.commit()
    return ApiResponse(data=serialized, meta=_meta(request))


@router.post("/{contract_id}/validate", response_model=ApiResponse[ContractValidationResult])
def validate_contract(
    workspace_id: uuid.UUID,
    contract_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[ContractValidationResult]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=WRITE_ROLES)
    contract = get_workspace_record(db, IntentContract, workspace_id, contract_id)
    if contract is None:
        raise HTTPException(status_code=404, detail="Intent contract not found.")
    versions = _get_versions(db, workspace_id, contract.id)
    if not versions:
        raise HTTPException(status_code=404, detail="Contract has no versions.")
    latest = versions[0]
    result = validate_contract_version(contract, latest)
    latest.validation_result_json = result.model_dump(mode="json")
    db.commit()
    return ApiResponse(data=result, meta=_meta(request))


@router.get("/{contract_id}/validation", response_model=ApiResponse[dict])
def get_contract_validation(
    workspace_id: uuid.UUID,
    contract_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[dict]:
    require_workspace_membership(db, principal, workspace_id)
    contract = get_workspace_record(db, IntentContract, workspace_id, contract_id)
    if contract is None:
        raise HTTPException(status_code=404, detail="Intent contract not found.")
    versions = _get_versions(db, workspace_id, contract.id)
    if not versions:
        raise HTTPException(status_code=404, detail="Contract has no versions.")
    return ApiResponse(data=versions[0].validation_result_json or {}, meta=_meta(request))


@router.post("/{contract_id}/activate", response_model=ApiResponse[IntentContractOut])
def activate_contract(
    workspace_id: uuid.UUID,
    contract_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[IntentContractOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=APPROVE_ROLES)
    contract = get_workspace_record(db, IntentContract, workspace_id, contract_id)
    if contract is None:
        raise HTTPException(status_code=404, detail="Intent contract not found.")
    if contract.status == ContractStatus.REVOKED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Revoked contracts cannot be reactivated.",
        )

    versions = _get_versions(db, workspace_id, contract.id)
    if not versions:
        raise HTTPException(status_code=404, detail="Contract has no versions.")
    target = versions[0]

    result = validate_contract_version(contract, target)
    target.validation_result_json = result.model_dump(mode="json")
    if not result.valid:
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "message": "Contract failed validation and cannot be activated.",
                "errors": [e.model_dump() for e in result.errors],
            },
        )

    # Supersede any prior active versions
    for v in versions[1:]:
        if v.status == ContractStatus.ACTIVE:
            v.status = ContractStatus.SUPERSEDED

    now = datetime.now(timezone.utc)
    target.status = ContractStatus.ACTIVE
    target.is_immutable = True
    target.signed_by_user_id = principal.user_id
    target.signed_at = now
    target.content_sha256 = compute_contract_sha256(contract, target)

    contract.status = ContractStatus.ACTIVE
    contract.current_version_number = target.version_number
    if target.expires_at is not None:
        contract.expires_at = target.expires_at

    db.flush()
    db.refresh(contract)
    serialized = _serialize_contract(db, contract)
    db.commit()
    return ApiResponse(data=serialized, meta=_meta(request))


@router.post("/{contract_id}/suspend", response_model=ApiResponse[IntentContractOut])
def suspend_contract(
    workspace_id: uuid.UUID,
    contract_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[IntentContractOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=APPROVE_ROLES)
    contract = get_workspace_record(db, IntentContract, workspace_id, contract_id)
    if contract is None:
        raise HTTPException(status_code=404, detail="Intent contract not found.")
    if contract.status != ContractStatus.ACTIVE:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only active contracts can be suspended.",
        )
    contract.status = ContractStatus.SUSPENDED
    for v in _get_versions(db, workspace_id, contract.id):
        if v.status == ContractStatus.ACTIVE:
            v.status = ContractStatus.SUSPENDED
    db.flush()
    db.refresh(contract)
    serialized = _serialize_contract(db, contract)
    db.commit()
    return ApiResponse(data=serialized, meta=_meta(request))


@router.post("/{contract_id}/revoke", response_model=ApiResponse[IntentContractOut])
def revoke_contract(
    workspace_id: uuid.UUID,
    contract_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[IntentContractOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=APPROVE_ROLES)
    contract = get_workspace_record(db, IntentContract, workspace_id, contract_id)
    if contract is None:
        raise HTTPException(status_code=404, detail="Intent contract not found.")
    contract.status = ContractStatus.REVOKED
    for v in _get_versions(db, workspace_id, contract.id):
        if v.status in (ContractStatus.ACTIVE, ContractStatus.SUSPENDED, ContractStatus.DRAFT):
            v.status = ContractStatus.REVOKED
            v.is_immutable = True
    db.flush()
    db.refresh(contract)
    serialized = _serialize_contract(db, contract)
    db.commit()
    return ApiResponse(data=serialized, meta=_meta(request))


@router.post("/{contract_id}/versions", response_model=ApiResponse[ContractVersionOut], status_code=status.HTTP_201_CREATED)
def create_contract_version(
    workspace_id: uuid.UUID,
    contract_id: uuid.UUID,
    payload: ContractVersionCreateRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[ContractVersionOut]:
    require_workspace_membership(db, principal, workspace_id, allowed_roles=WRITE_ROLES)
    contract = get_workspace_record(db, IntentContract, workspace_id, contract_id)
    if contract is None:
        raise HTTPException(status_code=404, detail="Intent contract not found.")
    if contract.status == ContractStatus.REVOKED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot create new versions of a revoked contract.",
        )

    versions = _get_versions(db, workspace_id, contract.id)
    prev = versions[0] if versions else None
    next_num = (prev.version_number + 1) if prev else 1

    new_v = ContractVersion(
        workspace_id=workspace_id,
        contract_id=contract.id,
        version_number=next_num,
        status=ContractStatus.DRAFT,
        is_immutable=False,
    )
    if payload.spec is not None:
        _apply_spec_to_version(new_v, payload.spec)
    elif prev is not None:
        new_v.allowed_actions = list(prev.allowed_actions or [])
        new_v.denied_actions = list(prev.denied_actions or [])
        new_v.allowed_resources = list(prev.allowed_resources or [])
        new_v.restricted_resources = list(prev.restricted_resources or [])
        new_v.allowed_paths = list(prev.allowed_paths or [])
        new_v.forbidden_paths = list(prev.forbidden_paths or [])
        new_v.parameter_constraints = dict(prev.parameter_constraints or {})
        new_v.approval_requirements = dict(prev.approval_requirements or {})
        new_v.risk_limits = dict(prev.risk_limits or {})
        new_v.scope_constraints = dict(prev.scope_constraints or {})
        new_v.expires_at = prev.expires_at

    contract.current_version_number = next_num
    db.add(new_v)
    db.flush()
    db.refresh(new_v)
    db.commit()
    return ApiResponse(data=ContractVersionOut.model_validate(new_v), meta=_meta(request))


@router.get("/{contract_id}/versions", response_model=ApiResponse[list[ContractVersionOut]])
def list_contract_versions(
    workspace_id: uuid.UUID,
    contract_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[list[ContractVersionOut]]:
    require_workspace_membership(db, principal, workspace_id)
    contract = get_workspace_record(db, IntentContract, workspace_id, contract_id)
    if contract is None:
        raise HTTPException(status_code=404, detail="Intent contract not found.")
    versions = _get_versions(db, workspace_id, contract.id)
    return ApiResponse(
        data=[ContractVersionOut.model_validate(v) for v in versions],
        meta=_meta(request),
    )


@router.post("/{contract_id}/match", response_model=ApiResponse[ContractMatchResult])
def match_action_against_contract(
    workspace_id: uuid.UUID,
    contract_id: uuid.UUID,
    proposal: NormalizedActionProposal,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[ContractMatchResult]:
    require_workspace_membership(db, principal, workspace_id)
    contract = get_workspace_record(db, IntentContract, workspace_id, contract_id)
    if contract is None:
        raise HTTPException(status_code=404, detail="Intent contract not found.")
    versions = _get_versions(db, workspace_id, contract.id)
    active = next((v for v in versions if v.status == ContractStatus.ACTIVE), None)
    _sync_expiration(contract, active)
    if contract.status == ContractStatus.EXPIRED:
        db.commit()
    result = match_action_to_contract(contract, active, proposal)
    return ApiResponse(data=result, meta=_meta(request))
