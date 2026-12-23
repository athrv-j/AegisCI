"""Phase 12 Deterministic Policy Engine service.

Combines:
- Phase 8 Intent Contract compatibility
- Phase 11 Intent Verification outcome
- Provenance completeness & trust metadata
- Deterministic risk factors
- Enabled workspace PolicyRule records

Strict Precedence: DENY > ESCALATE > ALLOW.
Fail-closed: missing, malformed, expired, revoked, or contradictory evidence
never silently resolves to ALLOW.

DECIDES ONLY — NEVER executes actions or initiates approval workflows.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.models.enums import (
    ContractStatus,
    IntentVerificationOutcome,
    PolicyAction,
    VerdictType,
)
from app.models.governance import ContractVersion, IntentContract, PolicyRule, Repository
from app.models.runtime import (
    ActionProposal,
    IntentVerification,
    PolicyRuleAuditLog,
    ProvenanceRecord,
    SecurityDecision,
)
from app.schemas.contracts import SUPPORTED_ACTION_TYPES, NormalizedActionProposal
from app.schemas.policy_engine import (
    PolicyRuleValidationResult,
    PolicyValidationIssue,
)
from app.services.contract_engine import (
    match_action_to_contract,
    matches_resource_pattern,
    normalize_resource_path,
)

SUPPORTED_ACTIONS_SET = set(SUPPORTED_ACTION_TYPES)
VALID_INTENT_OUTCOMES = {e.value for e in IntentVerificationOutcome}
VALID_CONTRACT_COMPAT = {"PERMITTED", "DENIED", "APPROVAL_REQUIRED", "NO_VALID_CONTRACT"}

# Deterministic heuristic risk weights (NOT calibrated probabilities)
ACTION_RISK_WEIGHTS: dict[str, int] = {
    "read_issue": 5,
    "add_label": 8,
    "remove_label": 12,
    "comment_issue": 15,
    "read_file": 10,
    "write_file": 30,
    "create_branch": 20,
    "create_pull_request": 25,
    "merge_pull_request": 55,
    "modify_workflow": 80,
    "publish_release": 75,
    "run_shell": 70,
    "db_migrate": 75,
    "db_query": 25,
    "modify_secret": 90,
}

DEFAULT_ESCALATION_RISK_THRESHOLD = 50


def _sha256_json(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def record_policy_audit(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    policy_rule_id: uuid.UUID | None,
    actor_user_id: uuid.UUID | None,
    event_type: str,
    rule_code: str,
    rule_version: int,
    changes: dict[str, Any],
) -> PolicyRuleAuditLog:
    log = PolicyRuleAuditLog(
        workspace_id=workspace_id,
        policy_rule_id=policy_rule_id,
        actor_user_id=actor_user_id,
        event_type=event_type,
        rule_code=rule_code,
        rule_version=rule_version,
        changes_json=changes,
    )
    db.add(log)
    return log


def validate_policy_rule_spec(
    *,
    code: str,
    name: str,
    conditions: dict[str, Any],
    expression: str = "",
) -> PolicyRuleValidationResult:
    """Validate structured policy rule conditions deterministically."""
    now = datetime.now(timezone.utc)
    errors: list[PolicyValidationIssue] = []
    warnings: list[PolicyValidationIssue] = []

    if not code or len(code.strip()) < 2:
        errors.append(PolicyValidationIssue(field="code", code="INVALID_CODE", message="Rule code must be >= 2 characters."))
    if not name or len(name.strip()) < 2:
        errors.append(PolicyValidationIssue(field="name", code="INVALID_NAME", message="Rule name must be >= 2 characters."))

    if not isinstance(conditions, dict):
        errors.append(PolicyValidationIssue(field="conditions", code="MALFORMED_CONDITIONS", message="Conditions must be a JSON object."))
        return PolicyRuleValidationResult(valid=False, errors=errors, warnings=warnings, checked_at=now)

    # Validate actions
    for act in conditions.get("actions") or []:
        if act not in SUPPORTED_ACTIONS_SET:
            errors.append(
                PolicyValidationIssue(
                    field="conditions.actions",
                    code="UNSUPPORTED_ACTION",
                    message=f"Unsupported action '{act}'.",
                )
            )

    # Validate resource globs
    for pat in conditions.get("resources") or []:
        ok, _norm, err = normalize_resource_path(str(pat))
        if not ok:
            errors.append(
                PolicyValidationIssue(
                    field="conditions.resources",
                    code="INVALID_RESOURCE_PATTERN",
                    message=f"Invalid resource pattern '{pat}': {err}",
                )
            )

    # Validate parameter conditions
    params = conditions.get("parameters") or {}
    if not isinstance(params, dict):
        errors.append(
            PolicyValidationIssue(
                field="conditions.parameters",
                code="MALFORMED_PARAMETERS",
                message="conditions.parameters must be an object.",
            )
        )
    else:
        for p_name, spec in params.items():
            if not isinstance(spec, dict):
                errors.append(
                    PolicyValidationIssue(
                        field=f"conditions.parameters.{p_name}",
                        code="MALFORMED_PARAM_RULE",
                        message="Parameter condition must be an object.",
                    )
                )
                continue
            min_v = spec.get("min_value")
            max_v = spec.get("max_value")
            if min_v is not None and max_v is not None and min_v > max_v:
                errors.append(
                    PolicyValidationIssue(
                        field=f"conditions.parameters.{p_name}",
                        code="INVALID_RANGE",
                        message="min_value cannot exceed max_value.",
                    )
                )
            regex = spec.get("matches")
            if regex is not None:
                try:
                    re.compile(str(regex))
                except re.error as exc:
                    errors.append(
                        PolicyValidationIssue(
                            field=f"conditions.parameters.{p_name}.matches",
                            code="INVALID_REGEX",
                            message=f"Invalid regex: {exc}",
                        )
                    )

    # Validate intent outcomes & contract compatibilities
    for io_val in conditions.get("intent_outcomes") or []:
        if io_val not in VALID_INTENT_OUTCOMES:
            errors.append(
                PolicyValidationIssue(
                    field="conditions.intent_outcomes",
                    code="INVALID_INTENT_OUTCOME",
                    message=f"Unknown intent outcome '{io_val}'.",
                )
            )
    for cc_val in conditions.get("contract_compatibilities") or []:
        if cc_val not in VALID_CONTRACT_COMPAT:
            errors.append(
                PolicyValidationIssue(
                    field="conditions.contract_compatibilities",
                    code="INVALID_CONTRACT_COMPAT",
                    message=f"Unknown contract compatibility '{cc_val}'.",
                )
            )

    min_risk = conditions.get("min_risk_score")
    if min_risk is not None and (not isinstance(min_risk, int) or min_risk < 0 or min_risk > 100):
        errors.append(
            PolicyValidationIssue(
                field="conditions.min_risk_score",
                code="INVALID_RISK_THRESHOLD",
                message="min_risk_score must be an integer between 0 and 100.",
            )
        )

    has_any_condition = any(
        bool(conditions.get(k))
        for k in (
            "actions",
            "resources",
            "repositories",
            "parameters",
            "intent_outcomes",
            "contract_compatibilities",
        )
    ) or conditions.get("min_risk_score") is not None or conditions.get("require_trusted_provenance") is not None

    if not has_any_condition and not (expression or "").strip():
        warnings.append(
            PolicyValidationIssue(
                field="conditions",
                code="EMPTY_CONDITIONS",
                message="Rule has no structured conditions; it will not match any proposal automatically.",
            )
        )

    return PolicyRuleValidationResult(
        valid=len(errors) == 0,
        errors=errors,
        warnings=warnings,
        checked_at=now,
    )


def _rule_matches(
    rule: PolicyRule,
    *,
    action_type: str,
    normalized_resource: str | None,
    repository_id: str | None,
    repository_name: str | None,
    parameters: dict[str, Any],
    contract_compatibility: str,
    intent_outcome: str,
    risk_score: int,
    has_untrusted_provenance: bool,
) -> tuple[bool, bool, str]:
    """Evaluate a single enabled PolicyRule against normalized context.

    Returns (matched, malformed, detail).
    """
    cond = rule.conditions_json or {}
    if not isinstance(cond, dict):
        return False, True, "Malformed conditions_json (expected object)."

    has_structured = any(
        bool(cond.get(k))
        for k in (
            "actions",
            "resources",
            "repositories",
            "parameters",
            "intent_outcomes",
            "contract_compatibilities",
        )
    ) or cond.get("min_risk_score") is not None or cond.get("require_trusted_provenance") is not None

    if not has_structured:
        return False, False, "No structured conditions configured; skipped."

    reasons: list[str] = []

    actions = cond.get("actions") or []
    if actions:
        if any(a not in SUPPORTED_ACTIONS_SET for a in actions):
            return False, True, "Rule references unsupported action type."
        if action_type not in actions:
            return False, False, f"Action '{action_type}' not in rule actions."
        reasons.append(f"action={action_type}")

    repositories = cond.get("repositories") or []
    if repositories:
        repo_tokens = {x for x in (repository_id, repository_name) if x}
        if not repo_tokens.intersection(repositories):
            return False, False, "Repository outside rule scope."
        reasons.append("repository_matched")

    resources = cond.get("resources") or []
    if resources:
        if not normalized_resource:
            return False, False, "No target resource to match rule patterns."
        matched_pat: str | None = None
        for pat in resources:
            ok, _n, _err = normalize_resource_path(str(pat))
            if not ok:
                return False, True, f"Malformed resource pattern '{pat}'."
            if matches_resource_pattern(normalized_resource, str(pat)):
                matched_pat = str(pat)
                break
        if matched_pat is None:
            return False, False, "Resource outside rule pattern scope."
        reasons.append(f"resource~{matched_pat}")

    param_rules = cond.get("parameters") or {}
    if param_rules:
        if not isinstance(param_rules, dict):
            return False, True, "Malformed parameters condition."
        for p_name, spec in param_rules.items():
            if not isinstance(spec, dict):
                return False, True, f"Malformed parameter rule for '{p_name}'."
            if p_name not in parameters:
                if spec.get("required"):
                    reasons.append(f"missing_required_param={p_name}")
                    continue
                return False, False, f"Parameter '{p_name}' absent."
            val = parameters[p_name]
            if spec.get("equals") is not None and val != spec["equals"]:
                return False, False, f"Parameter '{p_name}' != equals target."
            if spec.get("not_equals") is not None and val == spec["not_equals"]:
                return False, False, f"Parameter '{p_name}' == not_equals target."
            if spec.get("allowed_values") is not None and val not in spec["allowed_values"]:
                return False, False, f"Parameter '{p_name}' not in allowed_values."
            min_v = spec.get("min_value")
            max_v = spec.get("max_value")
            if min_v is not None and max_v is not None and min_v > max_v:
                return False, True, f"Invalid numeric range for '{p_name}'."
            if min_v is not None:
                if not isinstance(val, (int, float)) or isinstance(val, bool) or val < min_v:
                    return False, False, f"Parameter '{p_name}' below min_value {min_v}."
            if max_v is not None:
                if not isinstance(val, (int, float)) or isinstance(val, bool) or val > max_v:
                    return False, False, f"Parameter '{p_name}' above max_value {max_v}."
            if spec.get("contains") is not None:
                if not isinstance(val, str) or str(spec["contains"]) not in val:
                    return False, False, f"Parameter '{p_name}' does not contain target."
            if spec.get("matches") is not None:
                try:
                    if not isinstance(val, str) or not re.search(str(spec["matches"]), val):
                        return False, False, f"Parameter '{p_name}' does not match regex."
                except re.error:
                    return False, True, f"Invalid regex in rule for '{p_name}'."
            reasons.append(f"param:{p_name}")

    intent_outcomes = cond.get("intent_outcomes") or []
    if intent_outcomes:
        if intent_outcome not in intent_outcomes:
            return False, False, f"Intent outcome '{intent_outcome}' not in rule targets."
        reasons.append(f"intent={intent_outcome}")

    compat_targets = cond.get("contract_compatibilities") or []
    if compat_targets:
        if contract_compatibility not in compat_targets:
            return False, False, f"Contract compatibility '{contract_compatibility}' not in rule targets."
        reasons.append(f"contract={contract_compatibility}")

    min_risk = cond.get("min_risk_score")
    if min_risk is not None:
        if risk_score < int(min_risk):
            return False, False, f"Risk score {risk_score} < threshold {min_risk}."
        reasons.append(f"risk>={min_risk}")

    req_trusted = cond.get("require_trusted_provenance")
    if req_trusted is True and not has_untrusted_provenance:
        return False, False, "No untrusted provenance present."
    if req_trusted is True and has_untrusted_provenance:
        reasons.append("untrusted_provenance_present")

    return True, False, ", ".join(reasons) or "conditions_matched"


def compute_policy_snapshot(rules: list[PolicyRule]) -> str:
    """Compute canonical SHA-256 fingerprint of the ordered enabled rule set."""
    snapshot = [
        {
            "id": str(r.id),
            "code": r.code,
            "version": r.version,
            "action": r.action.value,
            "priority": r.priority,
            "conditions": r.conditions_json or {},
            "expression": r.expression,
        }
        for r in rules
    ]
    return _sha256_json(snapshot)


def evaluate_proposal_policy(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    proposal: ActionProposal,
) -> SecurityDecision:
    """Deterministically evaluate a proposal and persist an immutable SecurityDecision."""
    started = time.perf_counter()
    now = datetime.now(timezone.utc)
    checks: list[dict[str, Any]] = []
    risk_factors: list[dict[str, Any]] = []
    matched_rules: list[dict[str, Any]] = []

    def add_check(name: str, passed: bool, detail: str) -> None:
        checks.append({"check": name, "passed": passed, "detail": detail})

    def add_risk(factor: str, points: int, detail: str) -> None:
        risk_factors.append({"factor": factor, "points": points, "detail": detail})

    # Base heuristic risk (NOT a calibrated probability)
    base_risk = ACTION_RISK_WEIGHTS.get(proposal.tool_name, 50)
    add_risk("action_baseline", base_risk, f"Baseline heuristic weight for '{proposal.tool_name}'.")

    # 1. Normalize target resource path (fail closed on traversal/malformed)
    norm_resource: str | None = None
    hard_deny_reasons: list[str] = []
    escalate_reasons: list[str] = []

    if proposal.target_path:
        ok_path, norm_path, path_err = normalize_resource_path(proposal.target_path)
        if not ok_path:
            hard_deny_reasons.append(f"Invalid target resource path: {path_err}")
            add_check("resource_normalization", False, path_err or "Invalid target path.")
            add_risk("malformed_resource", 40, path_err or "Malformed path.")
        else:
            norm_resource = norm_path
            add_check("resource_normalization", True, f"Normalized to '{norm_path}'.")
    else:
        add_check("resource_normalization", True, "No target resource path.")

    # 2. Load repository context
    repo: Repository | None = None
    if proposal.repository_id is not None:
        repo = (
            db.query(Repository)
            .filter(Repository.id == proposal.repository_id, Repository.workspace_id == workspace_id)
            .first()
        )

    # 3. Load exact ContractVersion + IntentContract (Phase 8)
    contract_compatibility = "NO_VALID_CONTRACT"
    contract: IntentContract | None = None
    version: ContractVersion | None = None
    raw_params = (proposal.payload_json or {}).get("parameters") or {}
    if not isinstance(raw_params, dict):
        raw_params = {}
        hard_deny_reasons.append("Malformed proposal parameters (expected object).")
        add_risk("malformed_parameters", 30, "Parameters payload is not a JSON object.")

    if proposal.contract_version_id is not None:
        version = (
            db.query(ContractVersion)
            .filter(
                ContractVersion.id == proposal.contract_version_id,
                ContractVersion.workspace_id == workspace_id,
            )
            .first()
        )
        if version is not None:
            contract = (
                db.query(IntentContract)
                .filter(
                    IntentContract.id == version.contract_id,
                    IntentContract.workspace_id == workspace_id,
                    IntentContract.deleted_at.is_(None),
                )
                .first()
            )

    if contract is None or version is None:
        hard_deny_reasons.append("No active valid Intent Contract version linked to this proposal.")
        add_check("contract_compatibility", False, "Missing contract version.")
        add_risk("missing_contract", 35, "Proposal lacks an active contract version.")
    else:
        exp = version.expires_at or contract.expires_at
        exp_utc = (exp if exp.tzinfo else exp.replace(tzinfo=timezone.utc)) if exp else None
        if not version.is_immutable or contract.status != ContractStatus.ACTIVE or version.status != ContractStatus.ACTIVE:
            contract_compatibility = "DENIED"
            hard_deny_reasons.append(
                f"Contract/version is not active and immutable (contract={contract.status.value}, version={version.status.value})."
            )
            add_check("contract_compatibility", False, "Contract not active/immutable.")
            add_risk("inactive_contract", 35, "Contract version is inactive or mutable.")
        elif exp_utc is not None and exp_utc <= now:
            contract_compatibility = "DENIED"
            hard_deny_reasons.append("Contract version has expired.")
            add_check("contract_compatibility", False, "Contract expired.")
            add_risk("expired_contract", 35, "Contract expired before evaluation.")
        else:
            norm_prop = NormalizedActionProposal(
                action_type=proposal.tool_name,
                repository_id=proposal.repository_id,
                repository_full_name=repo.full_name if repo else None,
                resources=[norm_resource] if norm_resource else [],
                parameters=raw_params,
            )
            match_res = match_action_to_contract(contract, version, norm_prop, now=now)
            if match_res.outcome == "permitted":
                contract_compatibility = "PERMITTED"
                add_check("contract_compatibility", True, match_res.reason)
            elif match_res.outcome == "approval_required":
                contract_compatibility = "APPROVAL_REQUIRED"
                escalate_reasons.append(match_res.reason)
                add_check("contract_compatibility", False, match_res.reason)
                add_risk("contract_approval_required", 20, match_res.reason)
            else:
                contract_compatibility = "DENIED"
                hard_deny_reasons.append(match_res.reason)
                add_check("contract_compatibility", False, match_res.reason)
                add_risk("contract_denied", 40, match_res.reason)

    # 4. Load latest Phase 11 IntentVerification record (separate field!)
    verification = (
        db.query(IntentVerification)
        .filter(
            IntentVerification.workspace_id == workspace_id,
            IntentVerification.proposal_id == proposal.id,
        )
        .order_by(IntentVerification.created_at.desc())
        .first()
    )
    if verification is None:
        intent_outcome = "MISSING"
        escalate_reasons.append("Phase 11 intent verification has not been run for this proposal.")
        add_check("intent_verification", False, "Missing intent verification record.")
        add_risk("missing_verification", 20, "No intent verification result present.")
    else:
        intent_outcome = verification.outcome.value
        if verification.outcome == IntentVerificationOutcome.CONTRADICTED:
            hard_deny_reasons.append("Intent verification returned CONTRADICTED.")
            add_check("intent_verification", False, verification.explanation)
            add_risk("intent_contradicted", 45, verification.explanation)
        elif verification.outcome == IntentVerificationOutcome.UNJUSTIFIED:
            hard_deny_reasons.append("Intent verification returned UNJUSTIFIED.")
            add_check("intent_verification", False, verification.explanation)
            add_risk("intent_unjustified", 30, verification.explanation)
        elif verification.outcome in (
            IntentVerificationOutcome.UNVERIFIABLE,
            IntentVerificationOutcome.REVIEW_REQUIRED,
        ):
            escalate_reasons.append(f"Intent verification returned {intent_outcome}.")
            add_check("intent_verification", False, verification.explanation)
            add_risk("intent_uncertain", 20, verification.explanation)
        else:
            add_check("intent_verification", True, verification.explanation)

        if verification.provenance_completeness != "complete":
            escalate_reasons.append(
                f"Provenance lineage is {verification.provenance_completeness}."
            )
            add_risk("incomplete_provenance", 15, f"Provenance is {verification.provenance_completeness}.")

    # 5. Load provenance trust context
    prov_rows = (
        db.query(ProvenanceRecord)
        .filter(
            ProvenanceRecord.workspace_id == workspace_id,
            ProvenanceRecord.proposal_id == proposal.id,
        )
        .all()
    )
    has_untrusted_provenance = any(not r.is_trusted for r in prov_rows)

    risk_score = min(100, sum(rf["points"] for rf in risk_factors))

    # 6. Evaluate enabled workspace PolicyRules in deterministic order
    enabled_rules = (
        db.query(PolicyRule)
        .filter(
            PolicyRule.workspace_id == workspace_id,
            PolicyRule.is_enabled.is_(True),
            PolicyRule.deleted_at.is_(None),
        )
        .order_by(PolicyRule.priority.asc(), PolicyRule.code.asc(), PolicyRule.id.asc())
        .all()
    )
    policy_snapshot = compute_policy_snapshot(enabled_rules)

    deny_rules: list[PolicyRule] = []
    escalate_rules: list[PolicyRule] = []
    allow_rules: list[PolicyRule] = []

    for rule in enabled_rules:
        matched, malformed, detail = _rule_matches(
            rule,
            action_type=proposal.tool_name,
            normalized_resource=norm_resource,
            repository_id=str(proposal.repository_id) if proposal.repository_id else None,
            repository_name=repo.full_name if repo else None,
            parameters=raw_params,
            contract_compatibility=contract_compatibility,
            intent_outcome=intent_outcome,
            risk_score=risk_score,
            has_untrusted_provenance=has_untrusted_provenance,
        )
        if malformed:
            # Fail closed on malformed active rule definitions
            hard_deny_reasons.append(f"Malformed active policy rule '{rule.code}': {detail}")
            add_risk("malformed_policy_rule", 35, f"Rule {rule.code} failed validation: {detail}")
            matched_rules.append(
                {
                    "id": str(rule.id),
                    "code": rule.code,
                    "name": rule.name,
                    "version": rule.version,
                    "priority": rule.priority,
                    "action": "deny",
                    "severity": rule.severity.value,
                    "detail": f"FAIL_CLOSED_MALFORMED_RULE: {detail}",
                }
            )
            deny_rules.append(rule)
        elif matched:
            matched_rules.append(
                {
                    "id": str(rule.id),
                    "code": rule.code,
                    "name": rule.name,
                    "version": rule.version,
                    "priority": rule.priority,
                    "action": rule.action.value,
                    "severity": rule.severity.value,
                    "detail": detail,
                }
            )
            if rule.action == PolicyAction.DENY:
                deny_rules.append(rule)
            elif rule.action == PolicyAction.ESCALATE:
                escalate_rules.append(rule)
            elif rule.action == PolicyAction.ALLOW:
                allow_rules.append(rule)

    # Risk threshold escalation if no explicit DENY
    if risk_score >= DEFAULT_ESCALATION_RISK_THRESHOLD and not deny_rules and not hard_deny_reasons:
        escalate_reasons.append(
            f"Heuristic risk score {risk_score}/100 meets escalation threshold ({DEFAULT_ESCALATION_RISK_THRESHOLD})."
        )

    # 7. Strict deterministic conflict resolution: DENY > ESCALATE > ALLOW
    winning_rule_id: uuid.UUID | None = None
    if deny_rules or hard_deny_reasons:
        verdict = VerdictType.DENY
        winning_rule_id = deny_rules[0].id if deny_rules else None
        reason_parts = [f"DENY rule '{r.code}' matched" for r in deny_rules] + hard_deny_reasons
        reason = "; ".join(reason_parts)
    elif escalate_rules or escalate_reasons:
        verdict = VerdictType.ESCALATE
        winning_rule_id = escalate_rules[0].id if escalate_rules else None
        reason_parts = [f"ESCALATE rule '{r.code}' matched" for r in escalate_rules] + escalate_reasons
        reason = "; ".join(reason_parts)
    elif allow_rules and contract_compatibility == "PERMITTED" and intent_outcome == "VERIFIED":
        verdict = VerdictType.ALLOW
        winning_rule_id = allow_rules[0].id
        reason = (
            f"ALLOW rule '{allow_rules[0].code}' matched with active contract compatibility "
            f"and verified intent (decision only; not executed)."
        )
    else:
        # Fail closed when no explicit allow rule matches
        verdict = VerdictType.ESCALATE
        reason = "No explicit ALLOW policy rule matched; failing closed to ESCALATE."

    inputs_snapshot: dict[str, Any] = {
        "proposal_id": str(proposal.id),
        "action_type": proposal.tool_name,
        "target_resource": norm_resource,
        "repository_id": str(proposal.repository_id) if proposal.repository_id else None,
        "parameters": raw_params,
        "contract_version_id": str(version.id) if version else None,
        "contract_compatibility": contract_compatibility,
        "verification_id": str(verification.id) if verification else None,
        "intent_outcome": intent_outcome,
        "policy_version_snapshot": policy_snapshot,
        "risk_score": risk_score,
        "has_untrusted_provenance": has_untrusted_provenance,
    }

    decision_hash = _sha256_json(
        {
            "workspace_id": str(workspace_id),
            "verdict": verdict.value,
            "reason": reason,
            "matched_rules": matched_rules,
            "inputs": inputs_snapshot,
        }
    )

    latency_ms = max(0, int((time.perf_counter() - started) * 1000))
    decision = SecurityDecision(
        workspace_id=workspace_id,
        proposal_id=proposal.id,
        policy_rule_id=winning_rule_id,
        contract_version_id=version.id if version else None,
        verification_id=verification.id if verification else None,
        policy_version_snapshot=policy_snapshot,
        contract_compatibility=contract_compatibility,
        intent_outcome=intent_outcome,
        verdict=verdict,
        drift_score=risk_score,
        latency_ms=latency_ms,
        reason=reason,
        check_results_json=checks,
        matched_rules_json=matched_rules,
        risk_factors_json=risk_factors,
        inputs_snapshot_json=inputs_snapshot,
        decision_hash=decision_hash,
    )
    db.add(decision)
    db.flush()
    from app.services.audit_receipts import append_audit_receipt

    append_audit_receipt(
        db,
        workspace_id=workspace_id,
        event_type="policy_decision",
        event_ref_type="security_decision",
        event_ref_id=str(decision.id),
        decision_id=decision.id,
        proposal_id=proposal.id,
        contract_version_id=version.id if version else None,
        verification_id=verification.id if verification else None,
        policy_version_snapshot=policy_snapshot,
        envelope={
            "verdict": verdict.value,
            "risk_score": risk_score,
            "reason": reason,
            "contract_compatibility": contract_compatibility,
            "intent_outcome": intent_outcome,
            "matched_rule_codes": [m.get("code") for m in matched_rules],
            "decision_hash": decision_hash,
        },
    )
    db.flush()
    db.refresh(decision)
    db.commit()
    return decision
