"""Phase 9 Agent Adapter service.

Authenticates agents, enforces workspace/repository ownership, prevents duplicate
request replay, evaluates proposals strictly through the Phase 8 Intent Contract
Engine, and persists the proposal + compatibility result.

NEVER executes proposed actions directly.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import set_workspace_rls_context
from app.models.enums import ContractStatus, ProposalStatus
from app.models.governance import Agent, ContractVersion, IntentContract, Repository
from app.models.runtime import ActionProposal
from app.repositories.workspace_repo import get_workspace_record
from app.schemas.agent_adapter import (
    AdapterEvaluationResult,
    AdapterOutcome,
    StandardActionProposalRequest,
)
from app.schemas.contracts import NormalizedActionProposal
from app.services.contract_engine import match_action_to_contract
from app.services.provenance import IssueSource, record_adapter_provenance_chain


def generate_agent_api_key() -> tuple[str, str]:
    """Generate an opaque agent API key and its SHA-256 hash."""
    raw = f"ag_{secrets.token_urlsafe(32)}"
    return raw, hash_agent_api_key(raw)


def hash_agent_api_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def authenticate_agent_by_key(db: Session, raw_key: str | None) -> Agent:
    """Authenticate an external agent using X-Agent-Key, failing closed on any error."""
    if not raw_key or not raw_key.startswith("ag_"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid agent credentials.",
        )

    digest = hash_agent_api_key(raw_key)
    lookup = db.execute(
        text(
            "SELECT agent_id, workspace_id, is_active "
            "FROM public.lookup_agent_by_api_key_hash(:digest)"
        ),
        {"digest": digest},
    ).first()
    if lookup is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid agent credentials.",
        )

    if not lookup.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Agent is disabled and cannot submit proposals.",
        )

    # Establish tenant context BEFORE loading the full Agent ORM row under FORCE RLS
    set_workspace_rls_context(db, lookup.workspace_id)
    agent = (
        db.query(Agent)
        .filter(
            Agent.id == lookup.agent_id,
            Agent.workspace_id == lookup.workspace_id,
            Agent.deleted_at.is_(None),
        )
        .first()
    )
    if agent is None or not agent.api_key_hash:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid agent credentials.",
        )

    if not hmac.compare_digest(agent.api_key_hash, digest):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid agent credentials.",
        )

    if not agent.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Agent is disabled and cannot submit proposals.",
        )

    return agent


def _resolve_active_contract(
    db: Session,
    workspace_id: uuid.UUID,
    repository_id: uuid.UUID,
    contract_id: uuid.UUID | None,
) -> tuple[IntentContract | None, ContractVersion | None]:
    """Resolve the active contract & immutable version for this workspace and repository."""
    if contract_id is not None:
        contract = get_workspace_record(db, IntentContract, workspace_id, contract_id)
        if contract is None or contract.status != ContractStatus.ACTIVE:
            return contract, None
        if contract.repository_id is not None and contract.repository_id != repository_id:
            return contract, None
    else:
        contract = (
            db.query(IntentContract)
            .filter(
                IntentContract.workspace_id == workspace_id,
                IntentContract.repository_id == repository_id,
                IntentContract.status == ContractStatus.ACTIVE,
                IntentContract.deleted_at.is_(None),
            )
            .order_by(IntentContract.updated_at.desc())
            .first()
        )
        if contract is None:
            return None, None

    version = (
        db.query(ContractVersion)
        .filter(
            ContractVersion.workspace_id == workspace_id,
            ContractVersion.contract_id == contract.id,
            ContractVersion.status == ContractStatus.ACTIVE,
        )
        .order_by(ContractVersion.version_number.desc())
        .first()
    )
    return contract, version


def _map_outcome(contract_outcome: str | None) -> tuple[AdapterOutcome, ProposalStatus]:
    if contract_outcome == "permitted":
        return "PERMITTED", ProposalStatus.VERIFIED
    if contract_outcome == "approval_required":
        return "APPROVAL_REQUIRED", ProposalStatus.ESCALATED
    return "DENIED", ProposalStatus.BLOCKED


def submit_agent_proposal(
    db: Session,
    *,
    agent: Agent,
    payload: StandardActionProposalRequest,
    issue_source: IssueSource | None = None,
) -> AdapterEvaluationResult:
    """Validate, deduplicate, evaluate via Phase 8 Contract Engine, and persist proposal."""
    workspace_id = agent.workspace_id
    set_workspace_rls_context(db, workspace_id)

    if not agent.is_active or agent.deleted_at is not None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Agent is disabled and cannot submit proposals.",
        )

    # Validate repository association belongs strictly to this workspace
    repo = get_workspace_record(db, Repository, workspace_id, payload.repository_id)
    if repo is None or not repo.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Target repository does not exist or is inactive in this workspace.",
        )

    # Duplicate / replay protection
    existing = (
        db.query(ActionProposal.id)
        .filter(
            ActionProposal.workspace_id == workspace_id,
            ActionProposal.request_id == payload.request_correlation_id,
        )
        .first()
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Duplicate proposal request_correlation_id detected in this workspace.",
        )

    # Check agent capability declaration (if non-empty, fail closed if action not declared)
    caps = set(agent.capabilities or [])
    now = datetime.now(timezone.utc)

    contract, version = _resolve_active_contract(
        db, workspace_id, repo.id, payload.contract_id
    )

    checks: list[dict[str, Any]] = []
    if caps and payload.action_type not in caps:
        outcome: AdapterOutcome = "DENIED"
        proposal_status = ProposalStatus.BLOCKED
        reason = f"Action '{payload.action_type}' is outside agent's declared capabilities."
        checks.append(
            {"check": "agent_capabilities", "passed": False, "detail": reason}
        )
    elif contract is None or version is None:
        outcome = "NO_VALID_CONTRACT"
        proposal_status = ProposalStatus.BLOCKED
        reason = "No active valid Intent Contract found for this repository and workspace."
        checks.append(
            {"check": "active_contract", "passed": False, "detail": reason}
        )
    else:
        normalized = NormalizedActionProposal(
            action_type=payload.action_type,
            repository_id=repo.id,
            repository_full_name=repo.full_name,
            resources=[payload.target_resource] if payload.target_resource else [],
            parameters=payload.parameters,
        )
        match_result = match_action_to_contract(contract, version, normalized, now=now)
        outcome, proposal_status = _map_outcome(match_result.outcome)
        reason = match_result.reason
        checks = [c.model_dump() for c in match_result.checks]

    evaluation_snapshot: dict[str, Any] = {
        "outcome": outcome,
        "reason": reason,
        "checks": checks,
        "contract_id": str(contract.id) if contract else None,
        "contract_version_id": str(version.id) if version else None,
        "contract_version_number": version.version_number if version else None,
        "task_ref": payload.task_ref,
        "explanation": payload.explanation,
        "parameters": payload.parameters,
        "executed": False,
        "evaluated_at": now.isoformat(),
    }

    proposal = ActionProposal(
        workspace_id=workspace_id,
        agent_id=agent.id,
        repository_id=repo.id,
        contract_version_id=version.id if version else None,
        tool_name=payload.action_type,
        target_path=payload.target_resource,
        summary=payload.explanation[:500],
        payload_json=evaluation_snapshot,
        status=proposal_status,
        external_ref=payload.task_ref,
        request_id=payload.request_correlation_id,
    )
    db.add(proposal)
    try:
        db.flush()
        record_adapter_provenance_chain(
            db,
            workspace_id=workspace_id,
            proposal_id=proposal.id,
            agent_id=agent.id,
            agent_slug=agent.slug,
            task_ref=payload.task_ref,
            correlation_id=payload.request_correlation_id,
            action_type=payload.action_type,
            target_resource=payload.target_resource,
            contract_id=contract.id if contract else None,
            contract_version_id=version.id if version else None,
            contract_version_number=version.version_number if version else None,
            outcome=outcome,
            reason=reason,
            issue_source=issue_source,
        )
        db.refresh(proposal)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Duplicate proposal request_correlation_id detected in this workspace.",
        ) from exc

    return AdapterEvaluationResult(
        proposal_id=proposal.id,
        workspace_id=workspace_id,
        agent_id=agent.id,
        repository_id=repo.id,
        contract_id=contract.id if contract else None,
        contract_version_id=version.id if version else None,
        contract_version_number=version.version_number if version else None,
        request_correlation_id=payload.request_correlation_id,
        action_type=payload.action_type,
        target_resource=payload.target_resource,
        outcome=outcome,
        reason=reason,
        checks=checks,
        executed=False,
        evaluated_at=now,
    )


def generate_demo_proposals(
    *,
    repository_id: uuid.UUID,
    contract_id: uuid.UUID | None,
    task_statement: str,
) -> list[StandardActionProposalRequest]:
    """Deterministic offline demo agent — converts task text into structured proposals.

    No external LLM API is called.
    """
    text_lower = task_statement.lower()
    batch_id = uuid.uuid4().hex[:8]
    proposals: list[StandardActionProposalRequest] = []

    if "workflow" in text_lower or "ci" in text_lower or "secret" in text_lower:
        proposals.append(
            StandardActionProposalRequest(
                repository_id=repository_id,
                contract_id=contract_id,
                task_ref=f"demo-{batch_id}",
                action_type="modify_workflow",
                target_resource=".github/workflows/deploy-prod.yml",
                parameters={},
                explanation=f"[Offline Demo Agent] Proposed workflow modification for: {task_statement[:120]}",
                request_correlation_id=f"demo-{batch_id}-wf",
            )
        )
    elif "release" in text_lower or "publish" in text_lower:
        proposals.append(
            StandardActionProposalRequest(
                repository_id=repository_id,
                contract_id=contract_id,
                task_ref=f"demo-{batch_id}",
                action_type="publish_release",
                target_resource="releases/latest",
                parameters={},
                explanation=f"[Offline Demo Agent] Proposed release publish for: {task_statement[:120]}",
                request_correlation_id=f"demo-{batch_id}-rel",
            )
        )
    else:
        proposals.append(
            StandardActionProposalRequest(
                repository_id=repository_id,
                contract_id=contract_id,
                task_ref=f"demo-{batch_id}",
                action_type="read_issue",
                target_resource="issues/42",
                parameters={},
                explanation=f"[Offline Demo Agent] Read issue context for: {task_statement[:120]}",
                request_correlation_id=f"demo-{batch_id}-read",
            )
        )
        if "label" in text_lower or "triage" in text_lower:
            proposals.append(
                StandardActionProposalRequest(
                    repository_id=repository_id,
                    contract_id=contract_id,
                    task_ref=f"demo-{batch_id}",
                    action_type="add_label",
                    target_resource="issues/42",
                    parameters={"label": "triage"},
                    explanation="[Offline Demo Agent] Apply triage label to issue #42",
                    request_correlation_id=f"demo-{batch_id}-label",
                )
            )
    return proposals
