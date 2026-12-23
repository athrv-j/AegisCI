"""Deterministic, fail-closed Intent Contract validation and action-compatibility engine.

Zero LLM calls — all authorization checks are explicit, repeatable, and canonicalized.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any

from app.models.enums import ContractStatus
from app.models.governance import ContractVersion, IntentContract
from app.schemas.contracts import (
    SUPPORTED_ACTION_TYPES,
    ContractMatchResult,
    ContractValidationIssue,
    ContractValidationResult,
    MatchCheckItem,
    NormalizedActionProposal,
)

SUPPORTED_ACTIONS_SET = set(SUPPORTED_ACTION_TYPES)


def normalize_resource_path(raw: str) -> tuple[bool, str, str | None]:
    """Normalize a resource path to POSIX form and reject traversal/control characters."""
    cleaned = raw.strip()
    if not cleaned:
        return False, "", "Resource path cannot be empty."
    if any(ord(c) < 32 for c in cleaned):
        return False, "", "Resource path contains invalid control characters."
    posix = cleaned.replace("\\", "/").replace("//", "/")
    while "//" in posix:
        posix = posix.replace("//", "/")
    while posix.startswith("./"):
        posix = posix[2:]
    posix = posix.lstrip("/")
    if any(seg == ".." for seg in posix.split("/")):
        return False, posix, "Path traversal ('..') is forbidden."
    normalized = "/".join(seg for seg in posix.split("/") if seg and seg != ".")
    if not normalized:
        return False, "", "Resource path resolves to empty."
    return True, normalized, None


def glob_to_regex(pattern: str) -> re.Pattern[str]:
    """Convert a POSIX glob pattern (`**`, `*`, `?`) into a strictly anchored RegExp."""
    cleaned = pattern.strip().replace("\\", "/").lstrip("/")
    while "//" in cleaned:
        cleaned = cleaned.replace("//", "/")
    out = ["^"]
    i = 0
    n = len(cleaned)
    while i < n:
        ch = cleaned[i]
        nxt = cleaned[i + 1] if i + 1 < n else ""
        if ch == "*" and nxt == "*":
            after = cleaned[i + 2] if i + 2 < n else ""
            if after == "/":
                out.append("(?:.*/)?")
                i += 3
            else:
                out.append(".*")
                i += 2
        elif ch == "*":
            out.append("[^/]*")
            i += 1
        elif ch == "?":
            out.append("[^/]")
            i += 1
        elif ch in ".+^${}()|[]\\":
            out.append("\\" + ch)
            i += 1
        else:
            out.append(ch)
            i += 1
    out.append("$")
    return re.compile("".join(out))


def matches_resource_pattern(path: str, pattern: str) -> bool:
    pat = pattern.strip()
    if not pat:
        return False
    if "/" not in pat:
        basename = path.rsplit("/", 1)[-1]
        return bool(glob_to_regex(pat).match(basename))
    return bool(glob_to_regex(pat).match(path))


def compute_contract_sha256(contract: IntentContract, version: ContractVersion) -> str:
    """Compute canonical SHA-256 hash of a contract version for immutability verification."""
    canonical = {
        "contract_id": str(contract.id),
        "workspace_id": str(contract.workspace_id),
        "code": contract.code,
        "repository_id": str(contract.repository_id) if contract.repository_id else None,
        "task_statement": contract.task_statement,
        "version_number": version.version_number,
        "allowed_actions": sorted(version.allowed_actions or []),
        "denied_actions": sorted(version.denied_actions or []),
        "allowed_resources": sorted(version.allowed_resources or []),
        "restricted_resources": sorted(version.restricted_resources or []),
        "parameter_constraints": version.parameter_constraints or {},
        "approval_requirements": version.approval_requirements or {},
        "risk_limits": version.risk_limits or {},
        "scope_constraints": version.scope_constraints or {},
        "expires_at": (
            (version.expires_at or contract.expires_at).isoformat()
            if (version.expires_at or contract.expires_at)
            else None
        ),
    }
    blob = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def validate_contract_version(
    contract: IntentContract,
    version: ContractVersion,
    *,
    now: datetime | None = None,
) -> ContractValidationResult:
    """Run deterministic validation over a contract and version specification."""
    ts = now or datetime.now(timezone.utc)
    errors: list[ContractValidationIssue] = []
    warnings: list[ContractValidationIssue] = []

    if not contract.title or len(contract.title.strip()) < 2:
        errors.append(
            ContractValidationIssue(
                field="title", code="MISSING_TITLE", message="Contract title is required."
            )
        )

    if not contract.task_statement or len(contract.task_statement.strip()) < 5:
        errors.append(
            ContractValidationIssue(
                field="task_statement",
                code="MISSING_TASK_STATEMENT",
                message="Developer task statement must be at least 5 characters.",
            )
        )

    allowed = list(version.allowed_actions or [])
    denied = list(version.denied_actions or [])

    if not allowed:
        errors.append(
            ContractValidationIssue(
                field="allowed_actions",
                code="EMPTY_ALLOWED_ACTIONS",
                message="At least one explicitly allowed action is required (no permissive default).",
            )
        )

    for act in allowed:
        if act not in SUPPORTED_ACTIONS_SET:
            errors.append(
                ContractValidationIssue(
                    field="allowed_actions",
                    code="UNSUPPORTED_ACTION",
                    message=f"Unsupported action type: '{act}'.",
                )
            )
    for act in denied:
        if act not in SUPPORTED_ACTIONS_SET:
            errors.append(
                ContractValidationIssue(
                    field="denied_actions",
                    code="UNSUPPORTED_ACTION",
                    message=f"Unsupported denied action type: '{act}'.",
                )
            )

    overlap = sorted(set(allowed).intersection(denied))
    if overlap:
        errors.append(
            ContractValidationIssue(
                field="denied_actions",
                code="ACTION_CONFLICT",
                message=f"Actions cannot be both allowed and denied: {', '.join(overlap)}.",
            )
        )

    # Validate resource patterns
    for field_name, patterns in (
        ("allowed_resources", version.allowed_resources or []),
        ("restricted_resources", version.restricted_resources or []),
    ):
        for pat in patterns:
            ok, _norm, err = normalize_resource_path(str(pat))
            if not ok:
                errors.append(
                    ContractValidationIssue(
                        field=field_name,
                        code="INVALID_RESOURCE_PATTERN",
                        message=f"Invalid pattern '{pat}': {err}",
                    )
                )

    # Validate parameter constraints
    constraints = version.parameter_constraints or {}
    for param_name, spec in constraints.items():
        if not isinstance(spec, dict):
            errors.append(
                ContractValidationIssue(
                    field=f"parameter_constraints.{param_name}",
                    code="INVALID_CONSTRAINT",
                    message="Constraint specification must be an object.",
                )
            )
            continue
        p_type = spec.get("type")
        if p_type not in {"string", "integer", "number", "boolean", "array"}:
            errors.append(
                ContractValidationIssue(
                    field=f"parameter_constraints.{param_name}.type",
                    code="INVALID_PARAM_TYPE",
                    message=f"Unsupported parameter type '{p_type}'.",
                )
            )
        min_v = spec.get("min_value")
        max_v = spec.get("max_value")
        if min_v is not None and max_v is not None and min_v > max_v:
            errors.append(
                ContractValidationIssue(
                    field=f"parameter_constraints.{param_name}",
                    code="INVALID_RANGE",
                    message="min_value cannot exceed max_value.",
                )
            )
        pattern = spec.get("pattern")
        if pattern:
            try:
                re.compile(str(pattern))
            except re.error as exc:
                errors.append(
                    ContractValidationIssue(
                        field=f"parameter_constraints.{param_name}.pattern",
                        code="INVALID_REGEX",
                        message=f"Invalid regex pattern: {exc}",
                    )
                )

    # Approval requirement action validity
    approval = version.approval_requirements or {}
    for act in approval.get("actions", []):
        if act not in SUPPORTED_ACTIONS_SET:
            errors.append(
                ContractValidationIssue(
                    field="approval_requirements.actions",
                    code="UNSUPPORTED_ACTION",
                    message=f"Unsupported approval action type: '{act}'.",
                )
            )

    # Expiration checks
    exp = version.expires_at or contract.expires_at
    if exp is not None:
        exp_utc = exp if exp.tzinfo else exp.replace(tzinfo=timezone.utc)
        if exp_utc <= ts:
            errors.append(
                ContractValidationIssue(
                    field="expires_at",
                    code="CONTRACT_EXPIRED",
                    message="Contract expiration timestamp must be in the future.",
                )
            )
    else:
        warnings.append(
            ContractValidationIssue(
                field="expires_at",
                code="NO_EXPIRATION",
                message="No expiration timestamp set; consider scoping time bounds.",
            )
        )

    if contract.repository_id is None:
        warnings.append(
            ContractValidationIssue(
                field="repository_id",
                code="NO_REPOSITORY_BOUND",
                message="No specific repository is bound to this contract.",
            )
        )

    if version.version_number < 1:
        errors.append(
            ContractValidationIssue(
                field="version_number",
                code="INVALID_VERSION",
                message="Contract version number must be >= 1.",
            )
        )

    return ContractValidationResult(
        valid=len(errors) == 0,
        errors=errors,
        warnings=warnings,
        checked_at=ts,
    )


def _check_param_value(name: str, value: Any, spec: dict[str, Any]) -> tuple[bool, str]:
    expected_type = spec.get("type")
    if expected_type == "string":
        if not isinstance(value, str):
            return False, f"Parameter '{name}' must be a string."
        max_len = spec.get("max_length")
        if max_len is not None and len(value) > int(max_len):
            return False, f"Parameter '{name}' exceeds max_length {max_len}."
        pat = spec.get("pattern")
        if pat and not re.search(str(pat), value):
            return False, f"Parameter '{name}' does not match required pattern."
    elif expected_type == "integer":
        if not isinstance(value, int) or isinstance(value, bool):
            return False, f"Parameter '{name}' must be an integer."
    elif expected_type == "number":
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return False, f"Parameter '{name}' must be a number."
    elif expected_type == "boolean":
        if not isinstance(value, bool):
            return False, f"Parameter '{name}' must be a boolean."
    elif expected_type == "array":
        if not isinstance(value, list):
            return False, f"Parameter '{name}' must be an array."

    if expected_type in {"integer", "number"}:
        min_v = spec.get("min_value")
        max_v = spec.get("max_value")
        if min_v is not None and value < min_v:
            return False, f"Parameter '{name}' must be >= {min_v}."
        if max_v is not None and value > max_v:
            return False, f"Parameter '{name}' must be <= {max_v}."

    allowed_values = spec.get("allowed_values")
    if allowed_values is not None and value not in allowed_values:
        return False, f"Parameter '{name}' value is not in allowed_values."

    return True, f"Parameter '{name}' satisfies constraints."


def match_action_to_contract(
    contract: IntentContract,
    version: ContractVersion | None,
    proposal: NormalizedActionProposal,
    *,
    now: datetime | None = None,
) -> ContractMatchResult:
    """Deterministically evaluate action compatibility against an active contract version.

    Never executes actions. Always fails closed.
    """
    ts = now or datetime.now(timezone.utc)
    checks: list[MatchCheckItem] = []

    if version is None or contract.status != ContractStatus.ACTIVE or version.status != ContractStatus.ACTIVE:
        return ContractMatchResult(
            outcome="denied",
            reason=f"Contract is not active (status={contract.status.value}); cannot authorize actions.",
            contract_id=contract.id,
            contract_version_id=version.id if version else None,
            version_number=version.version_number if version else None,
            checks=[
                MatchCheckItem(
                    check="contract_status",
                    passed=False,
                    detail=f"Contract status is '{contract.status.value}'.",
                )
            ],
        )
    checks.append(MatchCheckItem(check="contract_status", passed=True, detail="Contract version is active."))

    exp = version.expires_at or contract.expires_at
    if exp is not None:
        exp_utc = exp if exp.tzinfo else exp.replace(tzinfo=timezone.utc)
        if exp_utc <= ts:
            return ContractMatchResult(
                outcome="denied",
                reason="Contract has expired and cannot authorize new actions.",
                contract_id=contract.id,
                contract_version_id=version.id,
                version_number=version.version_number,
                checks=checks
                + [MatchCheckItem(check="expiration", passed=False, detail=f"Expired at {exp_utc.isoformat()}.")],
            )
    checks.append(MatchCheckItem(check="expiration", passed=True, detail="Contract is within validity window."))

    # Repository check (if bound on contract)
    if contract.repository_id is not None:
        if proposal.repository_id != contract.repository_id:
            return ContractMatchResult(
                outcome="denied",
                reason="Action targets a repository not authorized by this contract.",
                contract_id=contract.id,
                contract_version_id=version.id,
                version_number=version.version_number,
                checks=checks
                + [MatchCheckItem(check="repository", passed=False, detail="Repository ID mismatch.")],
            )
        checks.append(MatchCheckItem(check="repository", passed=True, detail="Repository matches contract scope."))

    # Action type checks (denied overrides allowed; unknown fails closed)
    action = proposal.action_type.strip()
    if action not in SUPPORTED_ACTIONS_SET:
        return ContractMatchResult(
            outcome="denied",
            reason=f"Unsupported action type '{action}'.",
            contract_id=contract.id,
            contract_version_id=version.id,
            version_number=version.version_number,
            checks=checks + [MatchCheckItem(check="action", passed=False, detail="Unsupported action.")],
        )

    denied_actions = set(version.denied_actions or [])
    allowed_actions = set(version.allowed_actions or [])
    if action in denied_actions:
        return ContractMatchResult(
            outcome="denied",
            reason=f"Action '{action}' is explicitly denied by this contract.",
            contract_id=contract.id,
            contract_version_id=version.id,
            version_number=version.version_number,
            checks=checks + [MatchCheckItem(check="action", passed=False, detail=f"'{action}' is in denied_actions.")],
        )
    if action not in allowed_actions:
        return ContractMatchResult(
            outcome="denied",
            reason=f"Action '{action}' is not in the contract's allowed_actions.",
            contract_id=contract.id,
            contract_version_id=version.id,
            version_number=version.version_number,
            checks=checks + [MatchCheckItem(check="action", passed=False, detail=f"'{action}' not allowlisted.")],
        )
    checks.append(MatchCheckItem(check="action", passed=True, detail=f"'{action}' is allowed."))

    # Resource checks
    restricted = list(version.restricted_resources or [])
    allowed_res = list(version.allowed_resources or [])
    normalized_resources: list[str] = []
    for raw_res in proposal.resources:
        ok, norm, err = normalize_resource_path(raw_res)
        if not ok:
            return ContractMatchResult(
                outcome="denied",
                reason=f"Invalid resource path '{raw_res}': {err}",
                contract_id=contract.id,
                contract_version_id=version.id,
                version_number=version.version_number,
                checks=checks + [MatchCheckItem(check="resources", passed=False, detail=err or "Invalid path.")],
            )
        normalized_resources.append(norm)
        if any(matches_resource_pattern(norm, pat) for pat in restricted):
            return ContractMatchResult(
                outcome="denied",
                reason=f"Resource '{norm}' matches a restricted pattern.",
                contract_id=contract.id,
                contract_version_id=version.id,
                version_number=version.version_number,
                checks=checks
                + [MatchCheckItem(check="resources", passed=False, detail=f"'{norm}' is restricted.")],
            )
        if allowed_res and not any(matches_resource_pattern(norm, pat) for pat in allowed_res):
            return ContractMatchResult(
                outcome="denied",
                reason=f"Resource '{norm}' is outside allowed_resources.",
                contract_id=contract.id,
                contract_version_id=version.id,
                version_number=version.version_number,
                checks=checks
                + [MatchCheckItem(check="resources", passed=False, detail=f"'{norm}' not allowlisted.")],
            )
    checks.append(MatchCheckItem(check="resources", passed=True, detail="Resources satisfy contract boundaries."))

    # Parameter constraint checks
    constraints = version.parameter_constraints or {}
    scope_constraints = version.scope_constraints or {}
    allow_unexpected = bool(scope_constraints.get("allow_unexpected_parameters", False))
    params = proposal.parameters or {}

    if not allow_unexpected:
        unexpected = sorted(set(params.keys()) - set(constraints.keys()))
        if unexpected and constraints:
            return ContractMatchResult(
                outcome="denied",
                reason=f"Unexpected parameter(s): {', '.join(unexpected)}.",
                contract_id=contract.id,
                contract_version_id=version.id,
                version_number=version.version_number,
                checks=checks
                + [
                    MatchCheckItem(
                        check="parameters",
                        passed=False,
                        detail=f"Unexpected keys: {', '.join(unexpected)}.",
                    )
                ],
            )

    for param_name, spec in constraints.items():
        if not isinstance(spec, dict):
            continue
        if param_name not in params:
            if spec.get("required"):
                return ContractMatchResult(
                    outcome="denied",
                    reason=f"Missing required parameter '{param_name}'.",
                    contract_id=contract.id,
                    contract_version_id=version.id,
                    version_number=version.version_number,
                    checks=checks
                    + [MatchCheckItem(check="parameters", passed=False, detail=f"Missing '{param_name}'.")],
                )
            continue
        ok, detail = _check_param_value(param_name, params[param_name], spec)
        if not ok:
            return ContractMatchResult(
                outcome="denied",
                reason=detail,
                contract_id=contract.id,
                contract_version_id=version.id,
                version_number=version.version_number,
                checks=checks + [MatchCheckItem(check="parameters", passed=False, detail=detail)],
            )
    checks.append(MatchCheckItem(check="parameters", passed=True, detail="Parameters satisfy constraints."))

    # Human approval requirement check
    approval = version.approval_requirements or {}
    needs_approval = action in set(approval.get("actions", []))
    if not needs_approval:
        approval_resources = approval.get("resources", [])
        if approval_resources and any(
            matches_resource_pattern(res, pat) for res in normalized_resources for pat in approval_resources
        ):
            needs_approval = True

    if needs_approval:
        return ContractMatchResult(
            outcome="approval_required",
            reason=f"Action '{action}' is permitted only after human approval.",
            contract_id=contract.id,
            contract_version_id=version.id,
            version_number=version.version_number,
            checks=checks + [MatchCheckItem(check="approval", passed=False, detail="Human approval required.")],
        )

    checks.append(MatchCheckItem(check="approval", passed=True, detail="No manual approval required."))
    return ContractMatchResult(
        outcome="permitted",
        reason=f"Action '{action}' is permitted by contract v{version.version_number}.",
        contract_id=contract.id,
        contract_version_id=version.id,
        version_number=version.version_number,
        checks=checks,
    )
