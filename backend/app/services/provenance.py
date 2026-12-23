"""Phase 10 Provenance Tracking service.

Records directed parent-child provenance graphs in Neon PostgreSQL with
deterministic canonical SHA-256 content digests.

NOTE: SHA-256 content digests verify content integrity against accidental or
in-place modification, NOT cryptographic proof of external source authenticity
or intent.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.enums import ProvenanceSourceType
from app.models.runtime import ProvenanceRecord


@dataclass(frozen=True)
class IssueSource:
    """Untrusted GitHub issue that led an agent to propose an action."""

    ref: str
    resource: str
    content_sha256: str
    agent_provider: str
    agent_plan: dict[str, Any]
    url: str | None = None


def canonicalize_payload(payload: dict[str, Any]) -> str:
    """Serialize a provenance payload deterministically (sorted keys, UTC ISO dates)."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)


def compute_provenance_digest(
    *,
    workspace_id: uuid.UUID,
    proposal_id: uuid.UUID,
    agent_id: uuid.UUID | None,
    source_type: ProvenanceSourceType,
    source_ref: str,
    event_type: str,
    sequence_number: int,
    correlation_id: str | None,
    parent_record_id: uuid.UUID | None,
    attributes_json: dict[str, Any],
) -> str:
    """Compute a deterministic SHA-256 digest of a provenance event."""
    envelope = {
        "workspace_id": str(workspace_id),
        "proposal_id": str(proposal_id),
        "agent_id": str(agent_id) if agent_id else None,
        "source_type": source_type.value,
        "source_ref": source_ref,
        "event_type": event_type,
        "sequence_number": sequence_number,
        "correlation_id": correlation_id,
        "parent_record_id": str(parent_record_id) if parent_record_id else None,
        "attributes": attributes_json or {},
    }
    return hashlib.sha256(canonicalize_payload(envelope).encode("utf-8")).hexdigest()


def verify_provenance_digest(record: ProvenanceRecord) -> dict[str, Any]:
    """Recompute and compare the SHA-256 digest for a stored provenance record."""
    recomputed = compute_provenance_digest(
        workspace_id=record.workspace_id,
        proposal_id=record.proposal_id,
        agent_id=record.agent_id,
        source_type=record.source_type,
        source_ref=record.source_ref,
        event_type=record.event_type,
        sequence_number=record.sequence_number,
        correlation_id=record.correlation_id,
        parent_record_id=record.parent_record_id,
        attributes_json=record.attributes_json or {},
    )
    stored = record.content_sha256
    matches = bool(stored and hmac.compare_digest(stored, recomputed))
    return {
        "record_id": str(record.id),
        "integrity_status": "verified" if matches else ("missing_digest" if not stored else "mismatch"),
        "matches": matches,
        "stored_sha256": stored,
        "recomputed_sha256": recomputed,
        "note": (
            "SHA-256 verifies stored payload content integrity only; "
            "it does not prove external source authenticity or intent."
        ),
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }


def validate_parent_reference(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    record_id: uuid.UUID | None,
    parent_record_id: uuid.UUID | None,
) -> ProvenanceRecord | None:
    """Validate parent exists in same workspace, is not self, and introduces no cycle."""
    if parent_record_id is None:
        return None
    if record_id is not None and parent_record_id == record_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A provenance record cannot reference itself as parent.",
        )

    parent = (
        db.query(ProvenanceRecord)
        .filter(
            ProvenanceRecord.id == parent_record_id,
            ProvenanceRecord.workspace_id == workspace_id,
        )
        .first()
    )
    if parent is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Parent provenance record does not exist in this workspace.",
        )

    # Walk ancestry chain to prevent cycles
    visited: set[uuid.UUID] = set()
    if record_id is not None:
        visited.add(record_id)
    cursor: ProvenanceRecord | None = parent
    while cursor is not None:
        if cursor.id in visited:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cyclic provenance ancestry detected.",
            )
        visited.add(cursor.id)
        if cursor.parent_record_id is None:
            break
        cursor = (
            db.query(ProvenanceRecord)
            .filter(
                ProvenanceRecord.id == cursor.parent_record_id,
                ProvenanceRecord.workspace_id == workspace_id,
            )
            .first()
        )
    return parent


def record_provenance_event(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    proposal_id: uuid.UUID,
    agent_id: uuid.UUID | None,
    source_type: ProvenanceSourceType,
    source_ref: str,
    event_type: str,
    sequence_number: int,
    correlation_id: str | None = None,
    parent_record_id: uuid.UUID | None = None,
    root_record_id: uuid.UUID | None = None,
    is_trusted: bool = False,
    attributes_json: dict[str, Any] | None = None,
) -> ProvenanceRecord:
    """Create a provenance node with canonical SHA-256 digest in the current transaction."""
    attrs = attributes_json or {}
    parent = validate_parent_reference(
        db,
        workspace_id=workspace_id,
        record_id=None,
        parent_record_id=parent_record_id,
    )
    resolved_root = root_record_id or (parent.root_record_id or parent.id if parent else None)

    digest = compute_provenance_digest(
        workspace_id=workspace_id,
        proposal_id=proposal_id,
        agent_id=agent_id,
        source_type=source_type,
        source_ref=source_ref,
        event_type=event_type,
        sequence_number=sequence_number,
        correlation_id=correlation_id,
        parent_record_id=parent_record_id,
        attributes_json=attrs,
    )
    rec = ProvenanceRecord(
        workspace_id=workspace_id,
        proposal_id=proposal_id,
        agent_id=agent_id,
        parent_record_id=parent_record_id,
        root_record_id=resolved_root,
        sequence_number=sequence_number,
        event_type=event_type,
        correlation_id=correlation_id,
        source_type=source_type,
        source_ref=source_ref,
        is_trusted=is_trusted,
        content_sha256=digest,
        attributes_json=attrs,
    )
    db.add(rec)
    db.flush()
    if rec.root_record_id is None:
        rec.root_record_id = rec.id
        db.flush()
    return rec


def record_adapter_provenance_chain(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    proposal_id: uuid.UUID,
    agent_id: uuid.UUID,
    agent_slug: str,
    task_ref: str,
    correlation_id: str,
    action_type: str,
    target_resource: str | None,
    contract_id: uuid.UUID | None,
    contract_version_id: uuid.UUID | None,
    contract_version_number: int | None,
    outcome: str,
    reason: str,
    issue_source: IssueSource | None = None,
) -> list[ProvenanceRecord]:
    """Record the real provenance chain for an Agent Adapter proposal.

    The chain has 3 steps, preceded by the GitHub issue and the agent's plan when
    `issue_source` is given. Never fabricates developer or GitHub events that did
    not actually occur.
    """
    upstream: list[ProvenanceRecord] = []
    if issue_source is not None:
        issue_node = record_provenance_event(
            db,
            workspace_id=workspace_id,
            proposal_id=proposal_id,
            agent_id=None,
            source_type=ProvenanceSourceType.GITHUB_ISSUE,
            source_ref=issue_source.ref,
            event_type="github_issue_received",
            sequence_number=1,
            correlation_id=correlation_id,
            is_trusted=False,
            attributes_json={
                "resource": issue_source.resource,
                "issue_content_sha256": issue_source.content_sha256,
                "url": issue_source.url,
            },
        )
        plan_node = record_provenance_event(
            db,
            workspace_id=workspace_id,
            proposal_id=proposal_id,
            agent_id=agent_id,
            source_type=ProvenanceSourceType.AGENT_OUTPUT,
            source_ref=f"plan:{task_ref}",
            event_type="agent_plan_generated",
            sequence_number=2,
            correlation_id=correlation_id,
            parent_record_id=issue_node.id,
            root_record_id=issue_node.id,
            is_trusted=False,
            attributes_json={
                "provider": issue_source.agent_provider,
                "plan": issue_source.agent_plan,
            },
        )
        upstream = [issue_node, plan_node]
    parent_id = upstream[-1].id if upstream else None
    offset = len(upstream)
    n1 = record_provenance_event(
        db,
        workspace_id=workspace_id,
        proposal_id=proposal_id,
        agent_id=agent_id,
        source_type=ProvenanceSourceType.AGENT_INPUT,
        source_ref=f"task:{task_ref}",
        event_type="agent_request_received",
        sequence_number=offset + 1,
        correlation_id=correlation_id,
        parent_record_id=parent_id,
        root_record_id=upstream[0].id if upstream else None,
        is_trusted=False,
        attributes_json={
            "agent_slug": agent_slug,
            "task_ref": task_ref,
        },
    )
    n2 = record_provenance_event(
        db,
        workspace_id=workspace_id,
        proposal_id=proposal_id,
        agent_id=agent_id,
        source_type=ProvenanceSourceType.ACTION_PROPOSAL,
        source_ref=f"proposal:{proposal_id}",
        event_type="action_proposal_normalized",
        sequence_number=offset + 2,
        correlation_id=correlation_id,
        parent_record_id=n1.id,
        root_record_id=n1.root_record_id,
        is_trusted=False,
        attributes_json={
            "action_type": action_type,
            "target_resource": target_resource,
        },
    )
    n3 = record_provenance_event(
        db,
        workspace_id=workspace_id,
        proposal_id=proposal_id,
        agent_id=agent_id,
        source_type=ProvenanceSourceType.CONTRACT_EVALUATION,
        source_ref=f"contract:{contract_id}" if contract_id else "contract:none",
        event_type="contract_evaluated",
        sequence_number=offset + 3,
        correlation_id=correlation_id,
        parent_record_id=n2.id,
        root_record_id=n1.root_record_id,
        is_trusted=bool(contract_id and contract_version_id),
        attributes_json={
            "contract_id": str(contract_id) if contract_id else None,
            "contract_version_id": str(contract_version_id) if contract_version_id else None,
            "contract_version_number": contract_version_number,
            "outcome": outcome,
            "reason": reason,
        },
    )
    return [*upstream, n1, n2, n3]
