"""Phase 17 canonical, hash-linked Audit Receipt & Integrity service.

Important honesty & security notes:
- Canonical JSON serialization + SHA-256 hash chaining detects accidental
  corruption or in-place alteration by ordinary application paths.
- A database hash chain alone is NOT immutable against a privileged database
  administrator (DBA) who can rewrite the entire chain and recompute hashes.
- External anchoring (WORM object lock, RFC 3161 TSA, or transparency log) is
  documented as future hardening and is NOT implemented in Phase 17.
- Receipts are written transactionally inside the same DB transaction as the
  underlying decision, approval, or execution event so failures roll back
  atomically rather than falsely reporting a fully audited event.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models.runtime import AuditReceipt

AUDIT_SCHEMA_VERSION = "1.0"

DBA_IMMUTABILITY_DISCLAIMER = (
    "A PostgreSQL hash chain detects accidental corruption, missing/reordered records, "
    "and in-place tampering, but is NOT immutable against a privileged database administrator "
    "who can rewrite the entire chain."
)

EXTERNAL_ANCHORING_NOTE = (
    "External anchoring (e.g., WORM object storage, RFC 3161 timestamp authority, or "
    "append-only transparency log) is NOT yet implemented and is recommended as future hardening."
)

_SENSITIVE_KEY_MARKERS = (
    "password",
    "secret",
    "api_key",
    "apikey",
    "access_token",
    "refresh_token",
    "private_key",
    "authorization",
    "credential",
    "webhook_secret",
)


def _normalize_ts_iso(dt: datetime) -> str:
    utc_dt = dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    return utc_dt.isoformat()


def redact_secrets(value: Any) -> Any:
    """Recursively redact sensitive keys before hashing or storing receipt envelopes."""
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            kl = str(k).lower()
            if any(marker in kl for marker in _SENSITIVE_KEY_MARKERS):
                out[str(k)] = "[REDACTED]"
            else:
                out[str(k)] = redact_secrets(v)
        return out
    if isinstance(value, list):
        return [redact_secrets(item) for item in value]
    return value


def canonicalize_json(obj: Any) -> str:
    """Deterministic canonical JSON serialization (sorted keys, compact separators)."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str)


def compute_receipt_hash(
    *,
    schema_version: str,
    workspace_id: uuid.UUID,
    sequence_number: int,
    previous_receipt_hash: str | None,
    event_type: str,
    event_ref_type: str,
    event_ref_id: str,
    recorded_at_iso: str,
    envelope: dict[str, Any],
) -> str:
    payload = {
        "schema_version": schema_version,
        "workspace_id": str(workspace_id),
        "sequence_number": sequence_number,
        "previous_receipt_hash": previous_receipt_hash,
        "event_type": event_type,
        "event_ref_type": event_ref_type,
        "event_ref_id": event_ref_id,
        "recorded_at": recorded_at_iso,
        "envelope": envelope,
    }
    return hashlib.sha256(canonicalize_json(payload).encode("utf-8")).hexdigest()


def append_audit_receipt(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    event_type: str,
    event_ref_type: str,
    event_ref_id: str,
    envelope: dict[str, Any],
    decision_id: uuid.UUID | None = None,
    proposal_id: uuid.UUID | None = None,
    contract_version_id: uuid.UUID | None = None,
    verification_id: uuid.UUID | None = None,
    simulation_run_id: uuid.UUID | None = None,
    approval_request_id: uuid.UUID | None = None,
    execution_attempt_id: uuid.UUID | None = None,
    policy_version_snapshot: str | None = None,
    actor_user_id: uuid.UUID | None = None,
    recorded_at: datetime | None = None,
) -> AuditReceipt:
    """Append a hash-linked AuditReceipt inside the caller's DB transaction.

    Uses a transaction-scoped PostgreSQL advisory lock per workspace so concurrent
    writes serialize cleanly and produce unbroken sequence numbers and hash links.
    Does NOT commit — caller commits atomically with the underlying event.
    """
    # Per-workspace advisory transaction lock (auto-released at commit/rollback)
    lock_key = f"aegisci_audit_chain:{workspace_id}"
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": lock_key})

    last = (
        db.query(AuditReceipt.sequence_number, AuditReceipt.receipt_hash)
        .filter(AuditReceipt.workspace_id == workspace_id)
        .order_by(AuditReceipt.sequence_number.desc())
        .first()
    )
    if last is None:
        next_seq = 1
        prev_hash: str | None = None
    else:
        next_seq = int(last[0]) + 1
        prev_hash = str(last[1])

    ts = (recorded_at or datetime.now(timezone.utc)).astimezone(timezone.utc)
    # Round to microseconds cleanly as Postgres timestamptz stores microseconds
    ts_iso = _normalize_ts_iso(ts)
    clean_envelope = redact_secrets(envelope or {})

    receipt_hash = compute_receipt_hash(
        schema_version=AUDIT_SCHEMA_VERSION,
        workspace_id=workspace_id,
        sequence_number=next_seq,
        previous_receipt_hash=prev_hash,
        event_type=event_type,
        event_ref_type=event_ref_type,
        event_ref_id=event_ref_id,
        recorded_at_iso=ts_iso,
        envelope=clean_envelope,
    )

    receipt = AuditReceipt(
        workspace_id=workspace_id,
        sequence_number=next_seq,
        schema_version=AUDIT_SCHEMA_VERSION,
        event_type=event_type,
        event_ref_type=event_ref_type,
        event_ref_id=event_ref_id,
        decision_id=decision_id,
        proposal_id=proposal_id,
        contract_version_id=contract_version_id,
        verification_id=verification_id,
        simulation_run_id=simulation_run_id,
        approval_request_id=approval_request_id,
        execution_attempt_id=execution_attempt_id,
        policy_version_snapshot=policy_version_snapshot,
        actor_user_id=actor_user_id,
        receipt_hash=receipt_hash,
        previous_receipt_hash=prev_hash,
        envelope_json=clean_envelope,
        recorded_at=ts,
        audit_status="complete",
    )
    db.add(receipt)
    db.flush()
    return receipt


def verify_single_receipt(receipt: AuditReceipt) -> dict[str, Any]:
    """Recompute and compare the canonical SHA-256 digest for one receipt."""
    ts_iso = _normalize_ts_iso(receipt.recorded_at)
    recomputed = compute_receipt_hash(
        schema_version=receipt.schema_version,
        workspace_id=receipt.workspace_id,
        sequence_number=receipt.sequence_number,
        previous_receipt_hash=receipt.previous_receipt_hash,
        event_type=receipt.event_type,
        event_ref_type=receipt.event_ref_type,
        event_ref_id=receipt.event_ref_id,
        recorded_at_iso=ts_iso,
        envelope=receipt.envelope_json or {},
    )
    matches = bool(receipt.receipt_hash and hmac.compare_digest(receipt.receipt_hash, recomputed))
    return {
        "receipt_id": str(receipt.id),
        "sequence_number": receipt.sequence_number,
        "valid": matches,
        "stored_hash": receipt.receipt_hash,
        "recomputed_hash": recomputed,
        "previous_receipt_hash": receipt.previous_receipt_hash,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "dba_immutability_disclaimer": DBA_IMMUTABILITY_DISCLAIMER,
        "external_anchoring_status": "not_implemented",
    }


def verify_audit_chain(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    from_seq: int | None = None,
    to_seq: int | None = None,
) -> dict[str, Any]:
    """Verify hash-chain continuity, sequence integrity, and content digests."""
    q = db.query(AuditReceipt).filter(AuditReceipt.workspace_id == workspace_id)
    if from_seq is not None:
        q = q.filter(AuditReceipt.sequence_number >= from_seq)
    if to_seq is not None:
        q = q.filter(AuditReceipt.sequence_number <= to_seq)

    rows = q.order_by(AuditReceipt.sequence_number.asc(), AuditReceipt.created_at.asc()).all()
    issues: list[dict[str, Any]] = []

    if not rows:
        return {
            "workspace_id": str(workspace_id),
            "intact": True,
            "checked_count": 0,
            "from_seq": from_seq,
            "to_seq": to_seq,
            "issues": [],
            "head_hash": None,
            "checked_at": datetime.now(timezone.utc).isoformat(),
            "dba_immutability_disclaimer": DBA_IMMUTABILITY_DISCLAIMER,
            "external_anchoring_note": EXTERNAL_ANCHORING_NOTE,
            "external_anchoring_status": "not_implemented",
        }

    # For segment checks starting mid-chain, fetch immediate predecessor if present
    expected_prev_hash: str | None = None
    expected_seq = rows[0].sequence_number
    if from_seq is not None and from_seq > 1:
        pred = (
            db.query(AuditReceipt.receipt_hash)
            .filter(
                AuditReceipt.workspace_id == workspace_id,
                AuditReceipt.sequence_number == from_seq - 1,
            )
            .first()
        )
        expected_prev_hash = str(pred[0]) if pred else None
        expected_seq = from_seq
    elif from_seq is None:
        expected_seq = 1

    prev_recorded_at: datetime | None = None
    for row in rows:
        # 1. Sequence continuity check (missing / duplicate / reordered)
        if row.sequence_number != expected_seq:
            issues.append(
                {
                    "code": "MISSING_SEQUENCE" if row.sequence_number > expected_seq else "REORDERED_OR_DUPLICATE_SEQUENCE",
                    "receipt_id": str(row.id),
                    "sequence_number": row.sequence_number,
                    "expected_sequence": expected_seq,
                    "detail": f"Expected sequence {expected_seq}, found {row.sequence_number}.",
                }
            )
        # 2. Previous hash link check
        if expected_seq == 1 and from_seq is None:
            if row.previous_receipt_hash is not None:
                issues.append(
                    {
                        "code": "BROKEN_CHAIN_LINK",
                        "receipt_id": str(row.id),
                        "sequence_number": row.sequence_number,
                        "detail": "Genesis receipt (sequence 1) must have null previous_receipt_hash.",
                    }
                )
        elif row.sequence_number == expected_seq and row.previous_receipt_hash != expected_prev_hash:
            issues.append(
                {
                    "code": "BROKEN_CHAIN_LINK",
                    "receipt_id": str(row.id),
                    "sequence_number": row.sequence_number,
                    "detail": "previous_receipt_hash does not match the preceding receipt's receipt_hash.",
                }
            )
        elif row.sequence_number != expected_seq and expected_prev_hash is not None:
            if row.previous_receipt_hash != expected_prev_hash:
                issues.append(
                    {
                        "code": "BROKEN_CHAIN_LINK",
                        "receipt_id": str(row.id),
                        "sequence_number": row.sequence_number,
                        "detail": "Chain link broken across sequence gap.",
                    }
                )

        # 3. Monotonic timestamp check (detects reordered timestamps)
        row_ts = row.recorded_at.astimezone(timezone.utc) if row.recorded_at.tzinfo else row.recorded_at.replace(tzinfo=timezone.utc)
        if prev_recorded_at is not None and row_ts < prev_recorded_at:
            issues.append(
                {
                    "code": "REORDERED_TIMESTAMP",
                    "receipt_id": str(row.id),
                    "sequence_number": row.sequence_number,
                    "detail": f"Receipt timestamp {row_ts.isoformat()} precedes prior receipt {prev_recorded_at.isoformat()}.",
                }
            )

        # 4. Canonical content digest verification
        single = verify_single_receipt(row)
        if not single["valid"]:
            issues.append(
                {
                    "code": "ALTERED_CONTENT",
                    "receipt_id": str(row.id),
                    "sequence_number": row.sequence_number,
                    "detail": "Recomputed SHA-256 digest does not match stored receipt_hash.",
                }
            )

        expected_prev_hash = row.receipt_hash
        expected_seq = row.sequence_number + 1
        prev_recorded_at = row_ts

    return {
        "workspace_id": str(workspace_id),
        "intact": len(issues) == 0,
        "checked_count": len(rows),
        "from_seq": rows[0].sequence_number,
        "to_seq": rows[-1].sequence_number,
        "issues": issues,
        "head_hash": rows[-1].receipt_hash,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "dba_immutability_disclaimer": DBA_IMMUTABILITY_DISCLAIMER,
        "external_anchoring_note": EXTERNAL_ANCHORING_NOTE,
        "external_anchoring_status": "not_implemented",
    }
