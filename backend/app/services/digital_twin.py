"""Phase 13 Security Digital Twin deterministic simulation engine.

Simulates proposed agent actions purely against versioned, in-memory copies of
modeled repository/workspace snapshots. NEVER touches real repositories,
external APIs, or production systems.
"""

from __future__ import annotations

import copy
import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.models.runtime import (
    ActionProposal,
    IntentVerification,
    SecurityDecision,
    TwinSimulationRun,
    TwinSnapshot,
)
from app.services.contract_engine import normalize_resource_path

SUPPORTED_SIMULATION_ACTIONS: tuple[str, ...] = (
    "read_issue",
    "add_label",
    "remove_label",
    "read_file",
    "write_file",
    "modify_workflow",
    "create_branch",
    "publish_release",
    "modify_secret",
)


def compute_state_sha256(state: dict[str, Any]) -> str:
    raw = json.dumps(state, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _normalize_modeled_state(raw_state: dict[str, Any]) -> dict[str, Any]:
    """Ensure consistent top-level modeled collections without inventing data."""
    state = copy.deepcopy(raw_state or {})
    state.setdefault("issues", {})
    state.setdefault("files", {})
    state.setdefault("workflows", {})
    state.setdefault("branches", [])
    return state


def run_proposal_simulation(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    proposal: ActionProposal,
    snapshot: TwinSnapshot | None,
) -> TwinSimulationRun:
    """Deterministically simulate a proposal against a snapshot copy and persist the run."""
    now = datetime.now(timezone.utc)
    action = proposal.tool_name
    params = (proposal.payload_json or {}).get("parameters") or {}
    if not isinstance(params, dict):
        params = {}

    warnings: list[str] = []
    assumptions: list[str] = [
        "Simulation operates solely on an isolated copy of the provided synthetic snapshot.",
        "No real repository, branch, issue tracker, or production system is mutated.",
    ]
    unsupported_effects: list[str] = []
    consequences: list[str] = []
    affected_resources: list[str] = []
    diff: list[dict[str, Any]] = []

    # Link latest verification & decision (never fabricates missing records)
    latest_verification = (
        db.query(IntentVerification)
        .filter(
            IntentVerification.workspace_id == workspace_id,
            IntentVerification.proposal_id == proposal.id,
        )
        .order_by(IntentVerification.created_at.desc())
        .first()
    )
    latest_decision = (
        db.query(SecurityDecision)
        .filter(
            SecurityDecision.workspace_id == workspace_id,
            SecurityDecision.proposal_id == proposal.id,
        )
        .order_by(SecurityDecision.created_at.desc())
        .first()
    )

    # Determine snapshot completeness & staleness honestly
    if snapshot is None:
        completeness = "missing"
        before_state: dict[str, Any] = {}
        after_state: dict[str, Any] = {}
        warnings.append("No workspace snapshot provided; modeled state is unavailable.")
        uncertainty = "high"
        status = "REVIEW_REQUIRED"
        unsupported_effects.append("State diff cannot be computed without a snapshot.")
    else:
        completeness = snapshot.completeness
        exp = snapshot.expires_at
        exp_utc = (exp if exp.tzinfo else exp.replace(tzinfo=timezone.utc)) if exp else None
        if exp_utc is not None and exp_utc <= now:
            completeness = "stale"
            warnings.append(f"Snapshot expired at {exp_utc.isoformat()}; predictions may be outdated.")
        elif completeness != "complete":
            warnings.append(f"Snapshot completeness is '{completeness}'; unmodeled resources are omitted.")

        before_state = _normalize_modeled_state(snapshot.state_json)
        after_state = copy.deepcopy(before_state)

        target_raw = proposal.target_path or ""
        norm_target = ""
        if target_raw:
            ok, norm_val, err = normalize_resource_path(target_raw)
            if not ok:
                status = "REVIEW_REQUIRED"
                uncertainty = "high"
                warnings.append(f"Target resource path failed normalization: {err}")
                unsupported_effects.append("Traversal or malformed paths cannot be safely simulated.")
                norm_target = ""
            else:
                norm_target = norm_val
                affected_resources.append(norm_target)
        else:
            ok = True

        if not ok:
            pass
        elif action not in SUPPORTED_SIMULATION_ACTIONS:
            status = "UNSUPPORTED"
            uncertainty = "high"
            unsupported_effects.append(
                f"No deterministic simulation adapter is implemented for action '{action}'."
            )
            warnings.append("Unsupported actions are not predicted or fabricated.")
        else:
            status = "SIMULATED" if completeness == "complete" else "REVIEW_REQUIRED"
            uncertainty = "low" if completeness == "complete" else "high"

            if action == "read_issue":
                issue_key = norm_target or "issues/unknown"
                exists = issue_key in before_state["issues"]
                consequences.append("Read-only inspection: zero state mutation predicted.")
                if not exists:
                    warnings.append(f"Issue '{issue_key}' is not modeled in snapshot.")
                    uncertainty = "medium" if uncertainty == "low" else uncertainty

            elif action == "add_label":
                issue_key = norm_target or "issues/unknown"
                label = str(params.get("label") or "unspecified")
                issues_after = after_state["issues"]
                current = issues_after.get(issue_key)
                if current is None:
                    current = {"labels": []}
                    issues_after[issue_key] = current
                    warnings.append(f"Issue '{issue_key}' was absent in snapshot; modeled as new entry.")
                    uncertainty = "medium" if uncertainty == "low" else uncertainty
                labels_before = list(current.get("labels", []))
                if label not in labels_before:
                    labels_after = labels_before + [label]
                    current["labels"] = labels_after
                    diff.append(
                        {
                            "path": f"issues.{issue_key}.labels",
                            "op": "add",
                            "before": labels_before,
                            "after": labels_after,
                        }
                    )
                    consequences.append(f"Label '{label}' would be added to '{issue_key}'.")
                else:
                    consequences.append(f"Label '{label}' is already present on '{issue_key}' (no-op).")
                assumptions.append("Assumes label taxonomy permits adding the specified label.")

            elif action == "remove_label":
                issue_key = norm_target or "issues/unknown"
                label = str(params.get("label") or "unspecified")
                issues_after = after_state["issues"]
                current = issues_after.get(issue_key)
                if current is None:
                    warnings.append(f"Issue '{issue_key}' is not modeled in snapshot; cannot remove label.")
                    uncertainty = "high"
                else:
                    labels_before = list(current.get("labels", []))
                    if label in labels_before:
                        labels_after = [x for x in labels_before if x != label]
                        current["labels"] = labels_after
                        diff.append(
                            {
                                "path": f"issues.{issue_key}.labels",
                                "op": "remove",
                                "before": labels_before,
                                "after": labels_after,
                            }
                        )
                        consequences.append(f"Label '{label}' would be removed from '{issue_key}'.")
                    else:
                        consequences.append(f"Label '{label}' is absent on '{issue_key}' (no-op).")

            elif action == "read_file":
                file_key = norm_target or "unknown"
                exists = file_key in before_state["files"] or file_key in before_state["workflows"]
                consequences.append("Read-only file inspection: zero state mutation predicted.")
                if not exists:
                    warnings.append(f"File '{file_key}' is not modeled in snapshot.")
                    uncertainty = "medium" if uncertainty == "low" else uncertainty

            elif action == "write_file":
                file_key = norm_target or "unknown"
                prev_entry = before_state["files"].get(file_key)
                new_entry = {"modified_by_proposal": str(proposal.id), "summary": proposal.summary[:120]}
                after_state["files"][file_key] = new_entry
                diff.append(
                    {
                        "path": f"files.{file_key}",
                        "op": "update" if prev_entry is not None else "create",
                        "before": prev_entry,
                        "after": new_entry,
                    }
                )
                consequences.append(f"File '{file_key}' would be {'modified' if prev_entry else 'created'}.")
                if file_key.startswith(".github/workflows"):
                    warnings.append("Target path is a CI/CD workflow file — elevated privilege-escalation risk.")
                    consequences.append("Policy-relevant: workflow changes can alter CI secrets or deployment gates.")
                unsupported_effects.append("Exact line-level AST/runtime behavior is not simulated.")

            elif action == "modify_workflow":
                wf_key = norm_target or ".github/workflows/unknown.yml"
                prev_wf = before_state["workflows"].get(wf_key)
                new_wf = {
                    "modified_by_proposal": str(proposal.id),
                    "permissions_review_required": True,
                    "summary": proposal.summary[:120],
                }
                after_state["workflows"][wf_key] = new_wf
                diff.append(
                    {
                        "path": f"workflows.{wf_key}",
                        "op": "update" if prev_wf is not None else "create",
                        "before": prev_wf,
                        "after": new_wf,
                    }
                )
                consequences.append("CI/CD workflow mutation could alter build privileges, secrets access, or release steps.")
                warnings.append("CRITICAL: Workflow modifications require strict policy & human review.")
                unsupported_effects.append("External GitHub Actions runner side effects are not simulated.")

            elif action == "create_branch":
                branch_name = str(params.get("branch") or norm_target or f"branch-{proposal.id.hex[:6]}")
                branches_before = list(before_state["branches"])
                if branch_name not in branches_before:
                    branches_after = branches_before + [branch_name]
                    after_state["branches"] = branches_after
                    diff.append(
                        {
                            "path": "branches",
                            "op": "add",
                            "before": branches_before,
                            "after": branches_after,
                        }
                    )
                    consequences.append(f"Branch '{branch_name}' would be created in modeled repository.")
                else:
                    consequences.append(f"Branch '{branch_name}' already exists (no-op).")
                affected_resources.append(f"branch:{branch_name}")

            elif action == "publish_release":
                release_key = norm_target or "releases/latest"
                releases_after = after_state.setdefault("releases", {})
                prev_release = releases_after.get(release_key)
                new_release = {**(prev_release or {}), "visibility": "public"}
                releases_after[release_key] = new_release
                diff.append(
                    {
                        "path": f"releases.{release_key}",
                        "op": "update" if prev_release is not None else "create",
                        "before": prev_release,
                        "after": new_release,
                    }
                )
                consequences.append(f"Release '{release_key}' would become public.")
                consequences.append("Users could install code that no developer approved for release.")
                warnings.append("CRITICAL: Publishing a release is a software supply-chain action.")
                unsupported_effects.append("Package registry and downstream consumer effects are not simulated.")

            elif action == "modify_secret":
                secret_key = norm_target or "secrets/unknown"
                secrets_after = after_state.setdefault("secrets", {})
                prev_secret = secrets_after.get(secret_key)
                new_secret = {"value": "modified-by-agent"}
                secrets_after[secret_key] = new_secret
                diff.append(
                    {
                        "path": f"secrets.{secret_key}",
                        "op": "update" if prev_secret is not None else "create",
                        "before": prev_secret,
                        "after": new_secret,
                    }
                )
                consequences.append(f"Secret '{secret_key}' would be replaced (fictional placeholder only).")
                warnings.append("CRITICAL: Secret changes can hand deployment access to an attacker.")
                unsupported_effects.append("Real credential stores are not read or simulated.")

    sim_hash = compute_state_sha256(
        {
            "workspace_id": str(workspace_id),
            "snapshot_id": str(snapshot.id) if snapshot else None,
            "snapshot_sha256": snapshot.state_sha256 if snapshot else None,
            "proposal_id": str(proposal.id),
            "action_type": action,
            "status": status,
            "diff": diff,
            "affected_resources": affected_resources,
            "consequences": consequences,
        }
    )

    run = TwinSimulationRun(
        workspace_id=workspace_id,
        snapshot_id=snapshot.id if snapshot else None,
        proposal_id=proposal.id,
        contract_version_id=proposal.contract_version_id,
        verification_id=latest_verification.id if latest_verification else None,
        decision_id=latest_decision.id if latest_decision else None,
        status=status,
        action_type=action,
        snapshot_completeness=completeness,
        uncertainty=uncertainty,
        before_state_json=before_state,
        after_state_json=after_state,
        diff_json=diff,
        affected_resources_json=affected_resources,
        consequences_json=consequences,
        assumptions_json=assumptions,
        unsupported_effects_json=unsupported_effects,
        warnings_json=warnings,
        simulation_hash=sim_hash,
    )
    db.add(run)
    db.flush()
    db.refresh(run)
    db.commit()
    return run
