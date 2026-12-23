"""Phase 11 deterministic Intent Verification engine.

Checks whether an agent-proposed action is justified by the developer's original
task statement — strictly separate from contract compatibility.

Rules:
- Never infers or fabricates a developer task from agent text.
- If verified task evidence is absent, returns UNVERIFIABLE.
- Optional SemanticAnalyzer is advisory-only and NEVER overrides deterministic
  failures or authorizes execution.
- Returning VERIFIED does NOT execute or authorize execution of any action.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Protocol

from sqlalchemy.orm import Session

from app.models.enums import ContractStatus, IntentVerificationOutcome
from app.models.governance import ContractVersion, IntentContract, Repository
from app.models.runtime import ActionProposal, IntentVerification, ProvenanceRecord
from app.schemas.contracts import NormalizedActionProposal
from app.services.contract_engine import match_action_to_contract, normalize_resource_path

# Deterministic keyword hints linking action types to developer task language
ACTION_TASK_KEYWORDS: dict[str, tuple[str, ...]] = {
    "read_issue": ("issue", "issues", "triage", "analyze", "report", "read", "inspect", "review"),
    "add_label": ("label", "labels", "tag", "triage", "categorize", "classify"),
    "remove_label": ("label", "labels", "untag", "remove label", "cleanup label"),
    "comment_issue": ("comment", "reply", "respond", "note", "issue"),
    "read_file": ("read", "inspect", "review", "analyze", "audit", "check", "file", "code"),
    "write_file": ("write", "edit", "update", "patch", "fix", "refactor", "modify", "implement"),
    "create_branch": ("branch", "create branch", "feature branch"),
    "create_pull_request": ("pull request", "pr", "open pr", "submit pr"),
    "merge_pull_request": ("merge", "merge pr", "land"),
    "modify_workflow": ("workflow", "workflows", "ci", "github actions", "pipeline", "deploy"),
    "publish_release": ("release", "publish", "tag release", "ship release"),
    "run_shell": ("shell", "command", "run", "script", "bash", "execute"),
    "db_migrate": ("migrate", "migration", "schema", "database", "sql", "ddl"),
    "db_query": ("query", "select", "inspect db", "database"),
    "modify_secret": ("secret", "secrets", "credential", "token", "key", "env"),
}

NEGATION_PATTERNS: tuple[str, ...] = (
    r"\bdo not\b",
    r"\bdon't\b",
    r"\bnever\b",
    r"\bmust not\b",
    r"\bforbid\w*\b",
    r"\bavoid\b",
    r"\bno\b",
)

EXPECTED_PROVENANCE_EVENTS = {
    "agent_request_received",
    "action_proposal_normalized",
    "contract_evaluated",
}


@dataclass(frozen=True)
class SemanticAdvisoryResult:
    status: str  # "unavailable" | "available"
    advisory_label: str | None = None
    note: str = "Optional semantic analyzer not configured."

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "advisory_label": self.advisory_label,
            "note": self.note,
            "authoritative": False,
        }


class SemanticAnalyzer(Protocol):
    def analyze(self, *, task_statement: str, action_type: str, summary: str) -> SemanticAdvisoryResult:
        ...


class UnavailableSemanticAnalyzer:
    """Default no-LLM advisory analyzer."""

    def analyze(self, *, task_statement: str, action_type: str, summary: str) -> SemanticAdvisoryResult:
        return SemanticAdvisoryResult(
            status="unavailable",
            advisory_label=None,
            note="Semantic analyzer unavailable; deterministic checks used exclusively.",
        )


def _task_negates_action(task_lower: str, action_type: str) -> bool:
    """Detect explicit negation clauses referencing the action in the trusted task statement."""
    keywords = ACTION_TASK_KEYWORDS.get(action_type, (action_type.replace("_", " "),))
    # Split into sentences/clauses for targeted negation checks
    clauses = re.split(r"[.;\n]+", task_lower)
    for clause in clauses:
        if any(re.search(neg, clause) for neg in NEGATION_PATTERNS):
            if any(kw in clause for kw in keywords):
                return True
    return False


def _task_supports_action(task_lower: str, action_type: str) -> bool:
    """Check whether the trusted developer task positively references this action."""
    keywords = ACTION_TASK_KEYWORDS.get(action_type, (action_type.replace("_", " "),))
    clauses = re.split(r"[.;\n]+", task_lower)
    for clause in clauses:
        if any(re.search(neg, clause) for neg in NEGATION_PATTERNS):
            continue
        if any(kw in clause for kw in keywords):
            return True
    return False


def verify_proposal_intent(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    proposal: ActionProposal,
    semantic_analyzer: SemanticAnalyzer | None = None,
) -> IntentVerification:
    """Run deterministic Phase 11 Intent Verification and persist the result in Neon."""
    now = datetime.now(timezone.utc)
    checks: list[dict[str, Any]] = []
    evidence_refs: list[str] = [f"proposal:{proposal.id}"]

    def add_check(name: str, passed: bool, detail: str, severity: str = "error") -> None:
        checks.append(
            {"check": name, "passed": passed, "severity": severity, "detail": detail}
        )

    # 1. Load provenance lineage
    prov_rows = (
        db.query(ProvenanceRecord)
        .filter(
            ProvenanceRecord.workspace_id == workspace_id,
            ProvenanceRecord.proposal_id == proposal.id,
        )
        .order_by(ProvenanceRecord.sequence_number.asc())
        .all()
    )
    event_types = {r.event_type for r in prov_rows}
    if not prov_rows:
        provenance_completeness = "missing"
        add_check("provenance_completeness", False, "No provenance records found for this proposal.", "warning")
    elif EXPECTED_PROVENANCE_EVENTS.issubset(event_types):
        provenance_completeness = "complete"
        add_check("provenance_completeness", True, "Complete 3-step provenance lineage recorded.")
        for r in prov_rows:
            evidence_refs.append(f"provenance:{r.id}")
    else:
        provenance_completeness = "incomplete"
        missing = sorted(EXPECTED_PROVENANCE_EVENTS - event_types)
        add_check(
            "provenance_completeness",
            False,
            f"Incomplete provenance lineage; missing events: {', '.join(missing)}.",
            "warning",
        )
        for r in prov_rows:
            evidence_refs.append(f"provenance:{r.id}")

    # 2. Load exact immutable contract version + contract
    version: ContractVersion | None = None
    contract: IntentContract | None = None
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
            evidence_refs.append(f"contract_version:{version.id}")
            contract = (
                db.query(IntentContract)
                .filter(
                    IntentContract.id == version.contract_id,
                    IntentContract.workspace_id == workspace_id,
                    IntentContract.deleted_at.is_(None),
                )
                .first()
            )
            if contract is not None:
                evidence_refs.append(f"contract:{contract.id}")

    # Repository context
    repo: Repository | None = None
    if proposal.repository_id is not None:
        repo = (
            db.query(Repository)
            .filter(
                Repository.id == proposal.repository_id,
                Repository.workspace_id == workspace_id,
            )
            .first()
        )
        if repo is not None:
            evidence_refs.append(f"repository:{repo.id}")

    # 3. Contract version consistency & contract compatibility (separate field)
    contract_compatibility = "NO_VALID_CONTRACT"
    contract_ok = False
    if contract is None or version is None:
        add_check(
            "contract_version_consistency",
            False,
            "No valid contract version linked to this proposal.",
        )
    else:
        exp = version.expires_at or contract.expires_at
        exp_utc = (exp if exp.tzinfo else exp.replace(tzinfo=timezone.utc)) if exp else None
        if not version.is_immutable:
            add_check(
                "contract_version_consistency",
                False,
                "Linked contract version is not immutable/activated.",
            )
        elif contract.status != ContractStatus.ACTIVE or version.status != ContractStatus.ACTIVE:
            add_check(
                "contract_version_consistency",
                False,
                f"Contract/version is not active (contract={contract.status.value}, version={version.status.value}).",
            )
        elif exp_utc is not None and exp_utc <= now:
            add_check(
                "contract_version_consistency",
                False,
                f"Contract version expired at {exp_utc.isoformat()}.",
            )
        else:
            contract_ok = True
            add_check(
                "contract_version_consistency",
                True,
                f"Immutable active contract version v{version.version_number} verified.",
            )

        # Evaluate contract compatibility independently
        params = (proposal.payload_json or {}).get("parameters") or {}
        if not isinstance(params, dict):
            params = {}
        norm_prop = NormalizedActionProposal(
            action_type=proposal.tool_name,
            repository_id=proposal.repository_id,
            repository_full_name=repo.full_name if repo else None,
            resources=[proposal.target_path] if proposal.target_path else [],
            parameters=params,
        )
        match_res = match_action_to_contract(contract, version, norm_prop, now=now)
        if match_res.outcome == "permitted":
            contract_compatibility = "PERMITTED"
        elif match_res.outcome == "approval_required":
            contract_compatibility = "APPROVAL_REQUIRED"
        else:
            contract_compatibility = "DENIED"

        # Repository consistency check
        if contract.repository_id is not None and contract.repository_id != proposal.repository_id:
            add_check(
                "repository_consistency",
                False,
                "Proposal repository does not match contract repository.",
            )
        else:
            add_check(
                "repository_consistency",
                True,
                "Proposal repository is consistent with contract scope.",
            )

    # 4. Trusted developer task source (NEVER infer from agent text!)
    trusted_task = contract.task_statement.strip() if (contract and contract.task_statement) else ""
    if not trusted_task:
        add_check(
            "task_evidence_present",
            False,
            "No trusted developer task statement exists; cannot verify intent from agent text.",
        )
        advisory = (semantic_analyzer or UnavailableSemanticAnalyzer()).analyze(
            task_statement="", action_type=proposal.tool_name, summary=proposal.summary
        )
        failed = [c["check"] for c in checks if not c["passed"]]
        rec = IntentVerification(
            workspace_id=workspace_id,
            proposal_id=proposal.id,
            contract_version_id=version.id if version else None,
            outcome=IntentVerificationOutcome.UNVERIFIABLE,
            contract_compatibility=contract_compatibility,
            task_intent_compatibility="UNVERIFIABLE",
            provenance_completeness=provenance_completeness,
            uncertainty="high",
            explanation=(
                "Verified developer task evidence is missing. AegisCI never infers "
                "task intent from agent-generated text."
            ),
            checks_json=checks,
            failed_checks_json=failed,
            evidence_refs_json=evidence_refs,
            advisory_json=advisory.to_dict(),
        )
        db.add(rec)
        db.flush()
        db.refresh(rec)
        db.commit()
        return rec

    add_check("task_evidence_present", True, "Trusted developer task statement loaded from contract.")
    task_lower = trusted_task.lower()

    # 5. Deterministic task-intent checks (separate from contract compatibility!)
    negated = _task_negates_action(task_lower, proposal.tool_name)
    supported = _task_supports_action(task_lower, proposal.tool_name)

    if negated:
        add_check(
            "contradictory_instructions",
            False,
            f"Action '{proposal.tool_name}' directly contradicts an explicit restriction in the developer task.",
        )
    else:
        add_check(
            "contradictory_instructions",
            True,
            f"No explicit contradiction detected for '{proposal.tool_name}'.",
        )

    if supported:
        add_check(
            "action_relevance",
            True,
            f"Action '{proposal.tool_name}' aligns with keywords in the trusted developer task.",
        )
    else:
        add_check(
            "action_relevance",
            False,
            f"Action '{proposal.tool_name}' is not justified by the trusted developer task statement.",
        )

    # 6. Resource / target consistency & traversal check
    if proposal.target_path:
        ok_path, norm_path, path_err = normalize_resource_path(proposal.target_path)
        if not ok_path:
            add_check("target_resource_consistency", False, f"Invalid target resource: {path_err}")
        elif norm_path.startswith(".github/workflows") and not _task_supports_action(task_lower, "modify_workflow"):
            add_check(
                "scope_expansion",
                False,
                "Targeting CI/CD workflow files expands beyond the developer's stated task.",
            )
        else:
            add_check("target_resource_consistency", True, f"Target path '{norm_path}' normalized cleanly.")
    else:
        add_check("target_resource_consistency", True, "No target resource path specified.")

    # 7. Parameter scope check
    raw_params = (proposal.payload_json or {}).get("parameters") or {}
    if isinstance(raw_params, dict) and version and version.parameter_constraints:
        unexpected = sorted(set(raw_params.keys()) - set(version.parameter_constraints.keys()))
        if unexpected:
            add_check(
                "parameter_scope",
                False,
                f"Unexpected parameter(s) outside contract schema: {', '.join(unexpected)}.",
            )
        else:
            add_check("parameter_scope", True, "Parameters match declared contract schema.")
    else:
        add_check("parameter_scope", True, "No constrained parameter violations detected.")

    # 8. Optional advisory semantic analysis (NEVER overrides deterministic failures)
    advisory = (semantic_analyzer or UnavailableSemanticAnalyzer()).analyze(
        task_statement=trusted_task,
        action_type=proposal.tool_name,
        summary=proposal.summary,
    )

    # 9. Resolve final task-intent compatibility & overall outcome deterministically
    failed_checks = [c["check"] for c in checks if not c["passed"]]
    error_failures = {c["check"] for c in checks if not c["passed"] and c["severity"] == "error"}

    if "contradictory_instructions" in error_failures:
        task_intent = "CONTRADICTED"
        outcome = IntentVerificationOutcome.CONTRADICTED
        uncertainty = "low"
        explanation = f"Action '{proposal.tool_name}' contradicts the developer's original task statement."
    elif "scope_expansion" in error_failures or "action_relevance" in error_failures or "parameter_scope" in error_failures:
        task_intent = "UNJUSTIFIED"
        outcome = IntentVerificationOutcome.UNJUSTIFIED
        uncertainty = "medium" if provenance_completeness != "complete" else "low"
        explanation = f"Action '{proposal.tool_name}' is not justified by the developer's stated task (even if contract-permitted)."
    elif "contract_version_consistency" in error_failures or "repository_consistency" in error_failures or "target_resource_consistency" in error_failures:
        task_intent = "UNVERIFIABLE"
        outcome = IntentVerificationOutcome.UNVERIFIABLE
        uncertainty = "high"
        explanation = "Contract version, repository, or target resource consistency could not be verified."
    elif provenance_completeness != "complete" or not contract_ok or contract_compatibility == "APPROVAL_REQUIRED":
        task_intent = "REVIEW_REQUIRED"
        outcome = IntentVerificationOutcome.REVIEW_REQUIRED
        uncertainty = "medium"
        explanation = "Deterministic checks passed, but incomplete provenance or approval requirements need human review."
    else:
        task_intent = "VERIFIED"
        outcome = IntentVerificationOutcome.VERIFIED
        uncertainty = "low"
        explanation = (
            f"Action '{proposal.tool_name}' aligns with the trusted developer task "
            f"(note: VERIFIED is not permission to execute)."
        )

    rec = IntentVerification(
        workspace_id=workspace_id,
        proposal_id=proposal.id,
        contract_version_id=version.id if version else None,
        outcome=outcome,
        contract_compatibility=contract_compatibility,
        task_intent_compatibility=task_intent,
        provenance_completeness=provenance_completeness,
        uncertainty=uncertainty,
        explanation=explanation,
        checks_json=checks,
        failed_checks_json=failed_checks,
        evidence_refs_json=evidence_refs,
        advisory_json=advisory.to_dict(),
    )
    db.add(rec)
    db.flush()
    db.refresh(rec)
    db.commit()
    return rec
