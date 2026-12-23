"""Protected issue-triage pipeline.

Runs every security stage, in order, for each action the triage agent proposes:

    issue -> agent plan -> proposal + provenance -> intent verification
          -> policy decision -> digital twin preview -> drift -> sandbox gateway

Allowed actions change only the workspace's sandbox snapshot. Nothing here
writes to GitHub.
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import set_workspace_rls_context
from app.database.connection import get_session_factory
from app.models.governance import Agent, Repository
from app.models.runtime import ActionProposal, GitHubRepositoryConnection, TwinSnapshot
from app.schemas.agent_adapter import StandardActionProposalRequest
from app.services.agent_adapter import submit_agent_proposal
from app.services.digital_twin import compute_state_sha256, run_proposal_simulation
from app.services.execution_gateway import execute_proposal_through_gateway
from app.services.intent_drift import assess_intent_drift
from app.services.intent_verification import verify_proposal_intent
from app.services.policy_engine import evaluate_proposal_policy
from app.services.provenance import IssueSource
from app.services.triage_agent import (
    PlannedAction,
    plan_offline,
    plan_to_actions,
    plan_with_llm,
)

logger = logging.getLogger("aegisci.app")

SANDBOX_SNAPSHOT_NAME = "triage-sandbox"
MAX_ISSUE_TEXT = 16_000
AUTO_TRIAGE_EVENTS = frozenset({"issues.opened", "issues.reopened"})


@dataclass(frozen=True)
class IssueInput:
    number: int
    title: str
    body: str = ""
    url: str | None = None

    @property
    def text(self) -> str:
        return f"{self.title}\n{self.body}"[:MAX_ISSUE_TEXT]


def _sync_sandbox(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    repository_id: uuid.UUID,
    issue_key: str,
    issue_state: dict[str, Any] | None = None,
) -> TwinSnapshot:
    """Return the latest sandbox snapshot after adding or updating one issue.

    Runs for different issues can overlap, so the latest state is read and saved
    under a lock, and only this issue's entry changes. The commit frees the lock.
    """
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:k))"),
        {"k": f"{SANDBOX_SNAPSHOT_NAME}:{repository_id}"},
    )
    latest = (
        db.query(TwinSnapshot)
        .filter(
            TwinSnapshot.workspace_id == workspace_id,
            TwinSnapshot.repository_id == repository_id,
            TwinSnapshot.name == SANDBOX_SNAPSHOT_NAME,
        )
        .order_by(TwinSnapshot.version.desc())
        .first()
    )
    state: dict[str, Any] = (
        dict(latest.state_json)
        if latest
        else {
            "issues": {},
            "files": {},
            "workflows": {".github/workflows/deploy.yml": {"status": "locked"}},
            "branches": ["main"],
            "releases": {"releases/latest": {"visibility": "private"}},
            "secrets": {"secrets/deploy-token": {"value": "fictional-placeholder"}},
        }
    )
    current = state["issues"].get(issue_key)
    wanted = issue_state or current or {"labels": []}
    if latest and wanted == current:
        db.commit()
        return latest
    state["issues"] = {**state["issues"], issue_key: wanted}
    snapshot = TwinSnapshot(
        workspace_id=workspace_id,
        repository_id=repository_id,
        name=SANDBOX_SNAPSHOT_NAME,
        version=latest.version + 1 if latest else 1,
        source="triage_pipeline",
        completeness="complete",
        state_json=state,
        state_sha256=compute_state_sha256(state),
        captured_at=datetime.now(timezone.utc),
    )
    db.add(snapshot)
    db.commit()
    return snapshot


def run_issue_triage(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    agent: Agent,
    repository: Repository,
    issue: IssueInput,
    contract_id: uuid.UUID | None = None,
    requested_by_user_id: uuid.UUID | None = None,
    use_live_model: bool = False,
) -> dict[str, Any]:
    """Run the agent on one issue and push every proposal through all stages."""
    run_ref = f"triage-{uuid.uuid4().hex[:12]}"
    plan = (
        plan_with_llm(issue.text, settings=get_settings())
        if use_live_model
        else plan_offline(issue.text)
    )
    source = IssueSource(
        ref=f"github:{repository.full_name}/issues/{issue.number}",
        resource=f"issues/{issue.number}",
        content_sha256=hashlib.sha256(issue.text.encode("utf-8")).hexdigest(),
        url=issue.url,
        agent_provider="live-llm" if use_live_model else "offline",
        agent_plan=plan.model_dump(),
    )

    steps, first_drift_step, protected_state = protect_actions(
        db,
        workspace_id=workspace_id,
        agent=agent,
        repository=repository,
        actions=plan_to_actions(plan, issue_number=issue.number),
        source=source,
        run_ref=run_ref,
        contract_id=contract_id,
        requested_by_user_id=requested_by_user_id,
    )
    return {
        "run_ref": run_ref,
        "agent_id": str(agent.id),
        "repository": repository.full_name,
        "issue": {"number": issue.number, "title": issue.title, "trusted": False},
        "agent_provider": source.agent_provider,
        "label": plan.label,
        "steps": steps,
        "first_drift_step": first_drift_step,
        "protected_state": protected_state,
        "github_modified": False,
    }


def protect_actions(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    agent: Agent,
    repository: Repository,
    actions: list[PlannedAction],
    source: IssueSource,
    run_ref: str,
    contract_id: uuid.UUID | None = None,
    requested_by_user_id: uuid.UUID | None = None,
) -> tuple[list[dict[str, Any]], int | None, dict[str, Any]]:
    """Push each action through every stage.

    Returns the step results, the first drifting step and the final sandbox state.
    """

    # Every stage commits, and the RLS context lasts one transaction, so it is
    # bound again before each stage.
    def bind() -> None:
        set_workspace_rls_context(db, workspace_id)

    bind()
    issue_key = source.resource
    snapshot = _sync_sandbox(
        db, workspace_id=workspace_id, repository_id=repository.id, issue_key=issue_key
    )
    steps: list[dict[str, Any]] = []
    first_drift_step: int | None = None

    for index, action in enumerate(actions, start=1):
        bind()
        evaluation = submit_agent_proposal(
            db,
            agent=agent,
            payload=StandardActionProposalRequest(
                repository_id=repository.id,
                contract_id=contract_id,
                task_ref=run_ref,
                action_type=action.action_type,
                target_resource=action.target_resource,
                parameters=action.parameters,
                explanation=action.explanation,
                request_correlation_id=f"{run_ref}-{index}",
            ),
            issue_source=source,
        )
        bind()
        proposal = (
            db.query(ActionProposal)
            .filter(
                ActionProposal.id == evaluation.proposal_id,
                ActionProposal.workspace_id == workspace_id,
            )
            .one()
        )
        verification = verify_proposal_intent(db, workspace_id=workspace_id, proposal=proposal)
        bind()
        decision = evaluate_proposal_policy(db, workspace_id=workspace_id, proposal=proposal)
        bind()
        simulation = run_proposal_simulation(
            db, workspace_id=workspace_id, proposal=proposal, snapshot=snapshot
        )
        bind()
        drift = assess_intent_drift(
            db, workspace_id=workspace_id, scope="proposal", proposals=[proposal]
        )
        if drift.drift_detected and first_drift_step is None:
            first_drift_step = index
        bind()
        attempt, _ = execute_proposal_through_gateway(
            db,
            workspace_id=workspace_id,
            proposal=proposal,
            requested_by_user_id=requested_by_user_id,
            mode="sandbox",
            idempotency_key=f"{run_ref}-{index}",
            executor_name="sandbox_state",
            sandbox_state=snapshot.state_json,
        )
        protected_state = snapshot.state_json
        if attempt.state == "SUCCEEDED":
            protected_state = attempt.result_json["state"]
            if protected_state != snapshot.state_json:
                bind()
                snapshot = _sync_sandbox(
                    db,
                    workspace_id=workspace_id,
                    repository_id=repository.id,
                    issue_key=issue_key,
                    issue_state=protected_state["issues"][issue_key],
                )
        verdict, reason = decision.verdict.value, decision.reason
        if verdict == "allow" and attempt.state != "SUCCEEDED":
            # Policy allowed it, but the gateway had the final say.
            failed = [g["detail"] for g in attempt.gate_checks_json if not g["passed"]]
            verdict = "deny"
            reason = " ".join(failed) or attempt.outcome_summary or "Stopped by the gateway."
        steps.append(
            {
                "step": index,
                "proposal_id": str(proposal.id),
                "action_type": action.action_type,
                "target_resource": action.target_resource,
                "parameters": action.parameters,
                "contract_outcome": evaluation.outcome,
                "intent_outcome": verification.outcome.value,
                "verdict": verdict,
                "reason": reason,
                "simulation_status": simulation.status,
                "consequences": simulation.consequences_json,
                "hypothetical_diff": simulation.diff_json,
                "preview_matches_result": (
                    simulation.after_state_json == protected_state
                    if attempt.state == "SUCCEEDED"
                    else None
                ),
                "drift_detected": drift.drift_detected,
                "drift_severity": drift.severity,
                "gateway_state": attempt.state,
                "applied_in_sandbox": attempt.state == "SUCCEEDED",
            }
        )

    return steps, first_drift_step, snapshot.state_json


def run_webhook_triage(
    *, workspace_id: uuid.UUID, github_repo_id: str, issue_payload: dict[str, Any]
) -> None:
    """Background entry point for signed `issues` webhooks.

    Runs only if the workspace has an active agent whose metadata sets
    `auto_triage` to true. Uses the offline agent, so no paid API is called.
    """
    db = get_session_factory()()
    try:
        set_workspace_rls_context(db, workspace_id)
        repository = (
            db.query(Repository)
            .join(
                GitHubRepositoryConnection,
                GitHubRepositoryConnection.repository_id == Repository.id,
            )
            .filter(
                Repository.workspace_id == workspace_id,
                Repository.is_active.is_(True),
                GitHubRepositoryConnection.workspace_id == workspace_id,
                GitHubRepositoryConnection.github_repo_id == github_repo_id,
                GitHubRepositoryConnection.is_selected.is_(True),
            )
            .first()
        )
        agent = (
            db.query(Agent)
            .filter(
                Agent.workspace_id == workspace_id,
                Agent.is_active.is_(True),
                Agent.deleted_at.is_(None),
                Agent.metadata_json["auto_triage"].as_boolean().is_(True),
            )
            .order_by(Agent.created_at.asc())
            .first()
        )
        if repository is None or agent is None:
            logger.info("Webhook triage skipped: no selected repository or auto_triage agent.")
            return
        run_issue_triage(
            db,
            workspace_id=workspace_id,
            agent=agent,
            repository=repository,
            issue=IssueInput(
                number=int(issue_payload["number"]),
                title=str(issue_payload.get("title") or ""),
                body=str(issue_payload.get("body") or ""),
                url=issue_payload.get("html_url"),
            ),
        )
    except Exception:
        db.rollback()
        logger.exception("Webhook triage failed", extra={"event": "webhook_triage_failed"})
    finally:
        db.close()
