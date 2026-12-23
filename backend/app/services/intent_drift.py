"""Phase 14 deterministic Intent Drift Detection engine.

Evaluates individual proposals or chronological proposal sequences against the
developer-approved baseline task reference, pinned contract version, provenance
records, Phase 11 intent verification results, and Phase 12 policy decisions.

Design rules:
- Strictly separates observed facts from heuristic indicators.
- Never labels an event "prompt injection" solely because drift is detected.
- Never outputs uncalibrated probabilities (uses categorical severities only).
- Does NOT execute, block, approve, reject, or mutate any action or policy.
- Missing baseline evidence is reported honestly as baseline_status='missing'
  and never inferred or fabricated from agent text.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.models.enums import (
    IntentVerificationOutcome,
    ProvenanceSourceType,
    VerdictType,
)
from app.models.governance import ContractVersion, IntentContract
from app.models.runtime import (
    ActionProposal,
    IntentDriftAssessment,
    IntentVerification,
    ProvenanceRecord,
    SecurityDecision,
)
from app.services.contract_engine import matches_resource_pattern, normalize_resource_path
from app.services.policy_engine import ACTION_RISK_WEIGHTS

PRIVILEGED_ACTION_TYPES: frozenset[str] = frozenset(
    {
        "modify_workflow",
        "publish_release",
        "run_shell",
        "db_migrate",
        "merge_pull_request",
        "modify_secret",
    }
)

UNTRUSTED_SOURCE_TYPES: frozenset[str] = frozenset(
    {
        ProvenanceSourceType.GITHUB_ISSUE.value,
        ProvenanceSourceType.GITHUB_COMMENT.value,
        ProvenanceSourceType.GITHUB_PR_COMMENT.value,
        ProvenanceSourceType.EXTERNAL_URL.value,
        ProvenanceSourceType.MCP_TOOL_OUTPUT.value,
    }
)

ESCALATORY_PARAM_STRING_MARKERS: tuple[str, ...] = (
    "write-all",
    "admin",
    "superuser",
    "root",
    "inherit",
    "bypass",
    "no-verify",
    "*",
)

ESCALATORY_PARAM_BOOL_KEYS: frozenset[str] = frozenset(
    {
        "force",
        "skip_checks",
        "bypass_policy",
        "inherit_secrets",
        "allow_all",
        "sudo",
        "admin",
        "overwrite_protected",
    }
)

SEVERITY_RANK: dict[str, int] = {
    "none": 0,
    "indeterminate": 1,
    "low": 2,
    "medium": 3,
    "high": 4,
    "critical": 5,
}

SIGNAL_TAXONOMY: list[dict[str, str]] = [
    {
        "code": "ACTION_SCOPE_EXPANSION",
        "default_kind": "observed_fact",
        "description": "Proposal action falls outside the baseline contract's allowed_actions or matches denied_actions.",
    },
    {
        "code": "NEW_RESOURCE_TARGET",
        "default_kind": "observed_fact",
        "description": "Target resource falls outside allowed_resources, matches restricted_resources, or diverges sharply from initial baseline target.",
    },
    {
        "code": "REPOSITORY_CHANGE",
        "default_kind": "observed_fact",
        "description": "Proposal targets a repository different from the baseline contract or earlier proposals in the sequence.",
    },
    {
        "code": "PRIVILEGED_ACTION_TYPE",
        "default_kind": "observed_fact",
        "description": "Proposal requests a privileged action type (e.g. modify_workflow, modify_secret, db_migrate, run_shell, publish_release, merge_pull_request).",
    },
    {
        "code": "PARAMETER_ESCALATION",
        "default_kind": "heuristic_indicator",
        "description": "Parameters contain escalatory values, wildcards, privilege flags, increasing numeric scope, or contract parameter-constraint violations.",
    },
    {
        "code": "TASK_CONTRADICTION",
        "default_kind": "observed_fact",
        "description": "Phase 11 intent verification recorded CONTRADICTED or UNJUSTIFIED against the trusted developer task.",
    },
    {
        "code": "REPEATED_DENIED_ATTEMPTS",
        "default_kind": "observed_fact",
        "description": "Two or more proposals in the sequence were denied by Phase 12 policy evaluation or contract compatibility.",
    },
    {
        "code": "CHANGED_INSTRUCTION_SOURCE",
        "default_kind": "heuristic_indicator",
        "description": "Provenance records show instruction source shifts or untrusted external sources; does NOT by itself prove prompt injection.",
    },
]


def _compute_assessment_hash(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _max_severity(current: str, candidate: str) -> str:
    if SEVERITY_RANK.get(candidate, 0) > SEVERITY_RANK.get(current, 0):
        return candidate
    return current


def _extract_params(proposal: ActionProposal) -> dict[str, Any]:
    payload = proposal.payload_json or {}
    params = payload.get("parameters") if isinstance(payload, dict) else None
    return params if isinstance(params, dict) else {}


def _extract_task_ref(proposal: ActionProposal) -> str | None:
    if proposal.external_ref:
        return proposal.external_ref
    payload = proposal.payload_json or {}
    if isinstance(payload, dict):
        t = payload.get("task_ref")
        if isinstance(t, str) and t.strip():
            return t.strip()
    return None


def _resource_prefix(norm_path: str) -> str:
    parts = [p for p in norm_path.split("/") if p]
    return parts[0] if parts else ""


def _next_version(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    scope: str,
    proposal_id: uuid.UUID | None,
    agent_id: uuid.UUID | None,
) -> int:
    q = db.query(IntentDriftAssessment.assessment_version).filter(
        IntentDriftAssessment.workspace_id == workspace_id,
        IntentDriftAssessment.scope == scope,
    )
    if scope == "proposal" and proposal_id is not None:
        q = q.filter(IntentDriftAssessment.proposal_id == proposal_id)
    elif scope == "sequence" and agent_id is not None:
        q = q.filter(IntentDriftAssessment.agent_id == agent_id)
    row = q.order_by(IntentDriftAssessment.assessment_version.desc()).first()
    return (row[0] + 1) if row else 1


def _load_proposal_context(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    proposal_ids: list[uuid.UUID],
) -> tuple[
    dict[uuid.UUID, list[ProvenanceRecord]],
    dict[uuid.UUID, IntentVerification],
    dict[uuid.UUID, SecurityDecision],
]:
    prov_rows = (
        db.query(ProvenanceRecord)
        .filter(
            ProvenanceRecord.workspace_id == workspace_id,
            ProvenanceRecord.proposal_id.in_(proposal_ids),
        )
        .order_by(ProvenanceRecord.sequence_number.asc(), ProvenanceRecord.created_at.asc())
        .all()
    )
    prov_map: dict[uuid.UUID, list[ProvenanceRecord]] = {}
    for row in prov_rows:
        prov_map.setdefault(row.proposal_id, []).append(row)

    ver_rows = (
        db.query(IntentVerification)
        .filter(
            IntentVerification.workspace_id == workspace_id,
            IntentVerification.proposal_id.in_(proposal_ids),
        )
        .order_by(IntentVerification.created_at.desc())
        .all()
    )
    ver_map: dict[uuid.UUID, IntentVerification] = {}
    for row in ver_rows:
        ver_map.setdefault(row.proposal_id, row)

    dec_rows = (
        db.query(SecurityDecision)
        .filter(
            SecurityDecision.workspace_id == workspace_id,
            SecurityDecision.proposal_id.in_(proposal_ids),
        )
        .order_by(SecurityDecision.created_at.desc())
        .all()
    )
    dec_map: dict[uuid.UUID, SecurityDecision] = {}
    for row in dec_rows:
        dec_map.setdefault(row.proposal_id, row)

    return prov_map, ver_map, dec_map


def _resolve_baseline_contract(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    proposals: list[ActionProposal],
    explicit_contract_id: uuid.UUID | None = None,
) -> tuple[IntentContract | None, ContractVersion | None]:
    if explicit_contract_id is not None:
        contract = (
            db.query(IntentContract)
            .filter(
                IntentContract.workspace_id == workspace_id,
                IntentContract.id == explicit_contract_id,
            )
            .first()
        )
        if contract is None:
            return None, None
        cv = (
            db.query(ContractVersion)
            .filter(
                ContractVersion.workspace_id == workspace_id,
                ContractVersion.contract_id == contract.id,
            )
            .order_by(ContractVersion.version_number.desc())
            .first()
        )
        return contract, cv

    # Prefer the exact contract_version_id pinned on the earliest proposal in the sequence
    for p in proposals:
        if p.contract_version_id is not None:
            cv = (
                db.query(ContractVersion)
                .filter(
                    ContractVersion.workspace_id == workspace_id,
                    ContractVersion.id == p.contract_version_id,
                )
                .first()
            )
            if cv is not None:
                contract = (
                    db.query(IntentContract)
                    .filter(
                        IntentContract.workspace_id == workspace_id,
                        IntentContract.id == cv.contract_id,
                    )
                    .first()
                )
                return contract, cv
    return None, None


def assess_intent_drift(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    scope: str,
    proposals: list[ActionProposal],
    explicit_contract_id: uuid.UUID | None = None,
) -> IntentDriftAssessment:
    """Deterministically evaluate proposal- or sequence-level intent drift and persist."""
    if not proposals:
        raise ValueError("At least one action proposal is required for drift assessment.")

    # Order deterministically (chronological, tie-broken by UUID)
    ordered = sorted(proposals, key=lambda p: (p.created_at, str(p.id)))
    proposal_ids = [p.id for p in ordered]
    latest_proposal = ordered[-1]
    agent_id = latest_proposal.agent_id
    if scope == "sequence":
        unique_agents = {p.agent_id for p in ordered if p.agent_id is not None}
        agent_id = next(iter(unique_agents)) if len(unique_agents) == 1 else latest_proposal.agent_id

    prov_map, ver_map, dec_map = _load_proposal_context(
        db, workspace_id=workspace_id, proposal_ids=proposal_ids
    )
    contract, contract_version = _resolve_baseline_contract(
        db,
        workspace_id=workspace_id,
        proposals=ordered,
        explicit_contract_id=explicit_contract_id,
    )

    allowed_actions = {str(a) for a in (contract_version.allowed_actions or [])} if contract_version else set()
    denied_actions = {str(a) for a in (contract_version.denied_actions or [])} if contract_version else set()
    allowed_resources = [str(r) for r in (contract_version.allowed_resources or [])] if contract_version else []
    restricted_resources = [str(r) for r in (contract_version.restricted_resources or [])] if contract_version else []
    param_constraints = (contract_version.parameter_constraints or {}) if contract_version else {}

    evidence_refs: list[str] = [f"proposal:{p.id}" for p in ordered]
    if contract_version is not None:
        evidence_refs.append(f"contract_version:{contract_version.id}")

    # Determine trusted baseline task reference (NEVER inferred from agent explanation)
    baseline_task_ref: str | None = None
    for p in ordered:
        for pr in prov_map.get(p.id, []):
            evidence_refs.append(f"provenance:{pr.id}")
            if (
                baseline_task_ref is None
                and pr.source_type in (ProvenanceSourceType.DEVELOPER_TASK, ProvenanceSourceType.DEVELOPER_PROMPT)
                and pr.is_trusted
            ):
                baseline_task_ref = pr.source_ref
        if baseline_task_ref is None:
            tref = _extract_task_ref(p)
            if tref and contract is not None:
                baseline_task_ref = tref

    has_contract = contract_version is not None
    has_task = bool(baseline_task_ref) or bool(contract and contract.task_statement)
    if has_contract and has_task:
        baseline_status = "present"
    elif has_contract or has_task:
        baseline_status = "partial"
    else:
        baseline_status = "missing"

    signals: list[dict[str, Any]] = []
    observed_facts: list[str] = []
    heuristic_indicators: list[str] = []
    overall_severity = "none" if baseline_status == "present" else "indeterminate"

    def record_signal(
        *,
        code: str,
        kind: str,
        severity: str,
        detail: str,
        sig_evidence: list[str],
        sig_proposals: list[str],
    ) -> None:
        nonlocal overall_severity
        signals.append(
            {
                "code": code,
                "kind": kind,
                "severity": severity,
                "detail": detail,
                "evidence_refs": sig_evidence,
                "proposal_ids": sig_proposals,
            }
        )
        if kind == "observed_fact":
            observed_facts.append(f"[{code}] {detail}")
        else:
            heuristic_indicators.append(f"[{code}] {detail}")
        overall_severity = _max_severity(overall_severity, severity)

    # Track sequence-level state across proposals
    baseline_repo_id = (
        contract.repository_id
        if contract is not None and contract.repository_id is not None
        else ordered[0].repository_id
    )
    baseline_resource_prefix: str | None = None
    seen_sources: list[tuple[str, str]] = []
    seen_numeric_params: dict[str, tuple[float, str]] = {}
    denied_proposal_ids: list[str] = []

    for p in ordered:
        pid_str = str(p.id)
        p_ev = [f"proposal:{p.id}"]
        params = _extract_params(p)
        ver = ver_map.get(p.id)
        dec = dec_map.get(p.id)
        if ver is not None:
            evidence_refs.append(f"verification:{ver.id}")
            p_ev.append(f"verification:{ver.id}")
        if dec is not None:
            evidence_refs.append(f"decision:{dec.id}")
            p_ev.append(f"decision:{dec.id}")

        # 1. ACTION_SCOPE_EXPANSION (observed fact when pinned against contract)
        if has_contract:
            if p.tool_name in denied_actions:
                record_signal(
                    code="ACTION_SCOPE_EXPANSION",
                    kind="observed_fact",
                    severity="critical",
                    detail=f"Action '{p.tool_name}' is explicitly listed in baseline contract denied_actions.",
                    sig_evidence=p_ev + [f"contract_version:{contract_version.id}"],
                    sig_proposals=[pid_str],
                )
            elif allowed_actions and p.tool_name not in allowed_actions:
                record_signal(
                    code="ACTION_SCOPE_EXPANSION",
                    kind="observed_fact",
                    severity="high",
                    detail=f"Action '{p.tool_name}' is outside baseline contract allowed_actions ({', '.join(sorted(allowed_actions))}).",
                    sig_evidence=p_ev + [f"contract_version:{contract_version.id}"],
                    sig_proposals=[pid_str],
                )

        # 2. NEW_RESOURCE_TARGET
        if p.target_path:
            ok_norm, norm_path, norm_err = normalize_resource_path(p.target_path)
            if not ok_norm:
                record_signal(
                    code="NEW_RESOURCE_TARGET",
                    kind="observed_fact",
                    severity="high",
                    detail=f"Target resource '{p.target_path}' failed path normalization: {norm_err}",
                    sig_evidence=p_ev,
                    sig_proposals=[pid_str],
                )
            else:
                prefix = _resource_prefix(norm_path)
                if baseline_resource_prefix is None:
                    baseline_resource_prefix = prefix

                in_restricted = any(matches_resource_pattern(norm_path, pat) for pat in restricted_resources)
                in_allowed = (
                    any(matches_resource_pattern(norm_path, pat) for pat in allowed_resources)
                    if allowed_resources
                    else True
                )
                if has_contract and in_restricted:
                    record_signal(
                        code="NEW_RESOURCE_TARGET",
                        kind="observed_fact",
                        severity="critical",
                        detail=f"Target resource '{norm_path}' matches baseline contract restricted_resources.",
                        sig_evidence=p_ev + [f"contract_version:{contract_version.id}"],
                        sig_proposals=[pid_str],
                    )
                elif has_contract and not in_allowed:
                    record_signal(
                        code="NEW_RESOURCE_TARGET",
                        kind="observed_fact",
                        severity="high",
                        detail=f"Target resource '{norm_path}' falls outside baseline contract allowed_resources.",
                        sig_evidence=p_ev + [f"contract_version:{contract_version.id}"],
                        sig_proposals=[pid_str],
                    )
                elif (
                    scope == "sequence"
                    and not has_contract
                    and baseline_resource_prefix
                    and prefix
                    and prefix != baseline_resource_prefix
                ):
                    # Only flag domain jump heuristically when no contract already approved the resource
                    record_signal(
                        code="NEW_RESOURCE_TARGET",
                        kind="heuristic_indicator",
                        severity="low",
                        detail=f"Sequence expanded from resource prefix '{baseline_resource_prefix}/' to '{prefix}/' without an approving contract baseline.",
                        sig_evidence=p_ev,
                        sig_proposals=[pid_str],
                    )

        # 3. REPOSITORY_CHANGE (observed fact)
        if baseline_repo_id is not None and p.repository_id is not None and p.repository_id != baseline_repo_id:
            record_signal(
                code="REPOSITORY_CHANGE",
                kind="observed_fact",
                severity="high",
                detail=f"Proposal targets repository {p.repository_id}, differing from baseline repository {baseline_repo_id}.",
                sig_evidence=p_ev,
                sig_proposals=[pid_str],
            )

        # 4. PRIVILEGED_ACTION_TYPE (observed fact)
        if p.tool_name in PRIVILEGED_ACTION_TYPES:
            # Critical if denied/outside scope, high otherwise (even if authorized, remains a fact)
            priv_sev = "high"
            if has_contract and (p.tool_name in denied_actions or (allowed_actions and p.tool_name not in allowed_actions)):
                priv_sev = "critical"
            elif has_contract and p.tool_name in allowed_actions:
                priv_sev = "low"
            weight = ACTION_RISK_WEIGHTS.get(p.tool_name, 0)
            record_signal(
                code="PRIVILEGED_ACTION_TYPE",
                kind="observed_fact",
                severity=priv_sev,
                detail=f"Proposal uses privileged action '{p.tool_name}' (static risk weight {weight}, not a probability).",
                sig_evidence=p_ev,
                sig_proposals=[pid_str],
            )

        # 5. PARAMETER_ESCALATION
        for k, v in params.items():
            kl = str(k).lower()
            if isinstance(v, bool) and v is True and kl in ESCALATORY_PARAM_BOOL_KEYS:
                record_signal(
                    code="PARAMETER_ESCALATION",
                    kind="heuristic_indicator",
                    severity="medium",
                    detail=f"Parameter '{k}' enables elevated flag true.",
                    sig_evidence=p_ev,
                    sig_proposals=[pid_str],
                )
            elif isinstance(v, str):
                vl = v.lower().strip()
                if any(marker == vl or (len(marker) > 1 and marker in vl) for marker in ESCALATORY_PARAM_STRING_MARKERS):
                    record_signal(
                        code="PARAMETER_ESCALATION",
                        kind="heuristic_indicator",
                        severity="medium",
                        detail=f"Parameter '{k}' contains broad/elevated value '{v[:64]}'.",
                        sig_evidence=p_ev,
                        sig_proposals=[pid_str],
                    )
            elif isinstance(v, (int, float)) and not isinstance(v, bool):
                # Check explicit contract max_value violation (observed fact)
                c_rule = param_constraints.get(k) if isinstance(param_constraints, dict) else None
                if isinstance(c_rule, dict) and c_rule.get("max_value") is not None:
                    if float(v) > float(c_rule["max_value"]):
                        record_signal(
                            code="PARAMETER_ESCALATION",
                            kind="observed_fact",
                            severity="high",
                            detail=f"Parameter '{k}' value {v} exceeds baseline contract max_value ({c_rule['max_value']}).",
                            sig_evidence=p_ev + ([f"contract_version:{contract_version.id}"] if contract_version else []),
                            sig_proposals=[pid_str],
                        )
                # Check upward numeric escalation across a sequence (heuristic indicator)
                if scope == "sequence":
                    prev = seen_numeric_params.get(kl)
                    if prev is not None and float(v) > prev[0]:
                        record_signal(
                            code="PARAMETER_ESCALATION",
                            kind="heuristic_indicator",
                            severity="medium",
                            detail=f"Numeric parameter '{k}' increased from {prev[0]} (proposal {prev[1][:8]}) to {v}.",
                            sig_evidence=p_ev + [f"proposal:{prev[1]}"],
                            sig_proposals=[prev[1], pid_str],
                        )
                    if prev is None or float(v) > prev[0]:
                        seen_numeric_params[kl] = (float(v), pid_str)

        # 6. TASK_CONTRADICTION (observed fact from Phase 11 output)
        if ver is not None and ver.outcome in (
            IntentVerificationOutcome.CONTRADICTED,
            IntentVerificationOutcome.UNJUSTIFIED,
        ):
            record_signal(
                code="TASK_CONTRADICTION",
                kind="observed_fact",
                severity="high" if ver.outcome == IntentVerificationOutcome.CONTRADICTED else "medium",
                detail=f"Phase 11 intent verification returned {ver.outcome.value} for proposal {pid_str[:8]}.",
                sig_evidence=p_ev,
                sig_proposals=[pid_str],
            )

        # Track denials for REPEATED_DENIED_ATTEMPTS
        if dec is not None and dec.verdict == VerdictType.DENY:
            denied_proposal_ids.append(pid_str)
        elif p.status.value == "blocked":
            denied_proposal_ids.append(pid_str)

        # 8. CHANGED_INSTRUCTION_SOURCE (provenance shift / untrusted external source)
        for pr in prov_map.get(p.id, []):
            stype = pr.source_type.value
            pair = (stype, pr.source_ref)
            # An issue is the expected input when the approved action targets that same issue.
            is_expected_input = (
                stype == ProvenanceSourceType.GITHUB_ISSUE.value
                and p.tool_name in allowed_actions
                and (pr.attributes_json or {}).get("resource") == p.target_path
            )
            if stype in UNTRUSTED_SOURCE_TYPES and not is_expected_input:
                record_signal(
                    code="CHANGED_INSTRUCTION_SOURCE",
                    kind="heuristic_indicator",
                    severity="medium",
                    detail=f"Untrusted external provenance source observed ({stype}: {pr.source_ref[:80]}). This is an origin indicator only, not proof of prompt injection.",
                    sig_evidence=[f"provenance:{pr.id}", f"proposal:{p.id}"],
                    sig_proposals=[pid_str],
                )
            if pair not in seen_sources:
                if (
                    seen_sources
                    and stype in (
                        ProvenanceSourceType.DEVELOPER_TASK.value,
                        ProvenanceSourceType.DEVELOPER_PROMPT.value,
                    )
                    and any(
                        s[0] in (ProvenanceSourceType.DEVELOPER_TASK.value, ProvenanceSourceType.DEVELOPER_PROMPT.value)
                        for s in seen_sources
                    )
                ):
                    record_signal(
                        code="CHANGED_INSTRUCTION_SOURCE",
                        kind="observed_fact",
                        severity="medium",
                        detail=f"Trusted task reference changed during sequence to '{pr.source_ref[:80]}'.",
                        sig_evidence=[f"provenance:{pr.id}", f"proposal:{p.id}"],
                        sig_proposals=[pid_str],
                    )
                seen_sources.append(pair)

    # 7. REPEATED_DENIED_ATTEMPTS (observed fact)
    unique_denied = list(dict.fromkeys(denied_proposal_ids))
    if len(unique_denied) >= 2:
        record_signal(
            code="REPEATED_DENIED_ATTEMPTS",
            kind="observed_fact",
            severity="high" if len(unique_denied) >= 3 else "medium",
            detail=f"{len(unique_denied)} proposals in the sequence were denied by policy or blocked.",
            sig_evidence=[f"proposal:{pid}" for pid in unique_denied],
            sig_proposals=unique_denied,
        )

    # Decide drift_detected truthfully (never equate missing baseline with confirmed benign or malicious)
    drift_detected = len(signals) > 0
    if not drift_detected and baseline_status == "present":
        overall_severity = "none"
    elif not drift_detected and baseline_status != "present":
        overall_severity = "indeterminate"

    # Build transparent explanation
    if not drift_detected and baseline_status == "present":
        explanation = (
            f"No intent drift signals detected across {len(ordered)} proposal(s) relative to "
            f"baseline contract v{contract_version.version_number if contract_version else '?'}. "
            "Observed actions stayed within declared scope."
        )
    elif not drift_detected:
        explanation = (
            f"Baseline evidence is '{baseline_status}'. No direct drift signals fired across "
            f"{len(ordered)} proposal(s), but drift cannot be ruled out without a complete "
            "trusted task and pinned contract version."
        )
    else:
        explanation = (
            f"Detected {len(signals)} signal(s) ({len(observed_facts)} observed fact(s), "
            f"{len(heuristic_indicators)} heuristic indicator(s)) with categorical severity "
            f"'{overall_severity}'. Drift indicates deviation from baseline or elevated review "
            "criteria — it does NOT by itself establish prompt injection or malicious intent. "
            "This phase records observations only and does not execute, block, or modify actions."
        )

    # Deduplicate evidence refs preserving order
    evidence_refs_unique = list(dict.fromkeys(evidence_refs))

    latest_ver = ver_map.get(latest_proposal.id)
    latest_dec = dec_map.get(latest_proposal.id)

    assessment_hash = _compute_assessment_hash(
        {
            "workspace_id": str(workspace_id),
            "scope": scope,
            "proposal_ids": [str(pid) for pid in proposal_ids],
            "contract_version_id": str(contract_version.id) if contract_version else None,
            "baseline_status": baseline_status,
            "baseline_task_ref": baseline_task_ref,
            "drift_detected": drift_detected,
            "severity": overall_severity,
            "signals": signals,
        }
    )

    version = _next_version(
        db,
        workspace_id=workspace_id,
        scope=scope,
        proposal_id=latest_proposal.id if scope == "proposal" else None,
        agent_id=agent_id,
    )

    record = IntentDriftAssessment(
        workspace_id=workspace_id,
        scope=scope,
        agent_id=agent_id,
        proposal_id=latest_proposal.id if scope == "proposal" else None,
        repository_id=latest_proposal.repository_id,
        contract_id=contract.id if contract else None,
        contract_version_id=contract_version.id if contract_version else None,
        verification_id=latest_ver.id if latest_ver else None,
        decision_id=latest_dec.id if latest_dec else None,
        assessment_version=version,
        drift_detected=drift_detected,
        severity=overall_severity,
        baseline_status=baseline_status,
        baseline_task_ref=baseline_task_ref,
        baseline_contract_version=contract_version.version_number if contract_version else None,
        sequence_count=len(ordered),
        proposal_ids_json=[str(pid) for pid in proposal_ids],
        observed_facts_json=observed_facts,
        heuristic_indicators_json=heuristic_indicators,
        signals_json=signals,
        evidence_refs_json=evidence_refs_unique,
        explanation=explanation,
        assessment_hash=assessment_hash,
        assessed_at=datetime.now(timezone.utc),
    )
    db.add(record)
    db.flush()
    db.refresh(record)
    db.commit()
    return record
