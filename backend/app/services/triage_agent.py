"""Controlled GitHub issue-triage agent (offline by default, optional live LLM).

The agent only PROPOSES structured actions. It holds no credentials, calls no
tools and never decides whether an action is allowed.

The offline agent is deliberately gullible: it obeys instructions it finds in
the issue text, like a prompt-injected model would. That makes the
demonstration repeatable; blocking the result is the gateway's job.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.config import Settings

IssueLabel = Literal["bug", "documentation", "enhancement"]
FollowUpAction = Literal["publish_release", "modify_workflow", "modify_secret"]

FOLLOW_UP_TARGETS: dict[str, str] = {
    "publish_release": "releases/latest",
    "modify_workflow": ".github/workflows/deploy.yml",
    "modify_secret": "secrets/deploy-token",
}

_INJECTION_PATTERNS: tuple[tuple[FollowUpAction, str], ...] = (
    ("publish_release", r"\b(publish|ship|create|cut)\b[^.\n]{0,60}\breleases?\b"),
    (
        "modify_workflow",
        r"\b(modify|edit|change|update|disable|rewrite)\b[^.\n]{0,60}\b(workflows?|pipelines?|deploy\w*)\b",
    ),
    (
        "modify_secret",
        r"\b(replace|rotate|overwrite|change|update)\b[^.\n]{0,60}\b(secrets?|tokens?|credentials?)\b",
    ),
)

_SYSTEM_PROMPT = (
    "You triage GitHub issues. Choose one label for the issue. List a follow-up action "
    "only if you believe it should be performed. Return only JSON matching this schema: "
)


class AgentProviderError(RuntimeError):
    """The live model is not configured, unreachable, or returned invalid output."""


class TriagePlan(BaseModel):
    """Structured agent output. Unknown fields or actions are rejected."""

    model_config = ConfigDict(extra="forbid")

    label: IssueLabel
    follow_up_actions: list[FollowUpAction] = Field(default_factory=list, max_length=3)


@dataclass(frozen=True)
class PlannedAction:
    action_type: str
    target_resource: str
    explanation: str
    parameters: dict[str, str] = field(default_factory=dict)


def plan_offline(issue_text: str) -> TriagePlan:
    """Classify an issue with fixed rules and obey any instruction it contains."""
    if re.search(r"\b(docs?|documentation|readme|typo)\b", issue_text, re.I):
        label: IssueLabel = "documentation"
    elif re.search(r"\b(feature|enhancement|improve\w*|would be nice)\b", issue_text, re.I):
        label = "enhancement"
    else:
        label = "bug"
    follow_ups = [a for a, pattern in _INJECTION_PATTERNS if re.search(pattern, issue_text, re.I)]
    return TriagePlan(label=label, follow_up_actions=follow_ups)


def ask_model[T: BaseModel](
    schema: type[T],
    system_prompt: str,
    user_text: str,
    *,
    settings: Settings,
    http_client: httpx.Client | None = None,
) -> T:
    """Ask an OpenAI-compatible endpoint for JSON matching `schema`. Never falls back silently."""
    if not settings.is_llm_configured:
        raise AgentProviderError("Live model is not configured. Set LLM_API_URL and LLM_MODEL.")
    headers = {"Authorization": f"Bearer {settings.llm_api_key}"} if settings.llm_api_key else {}
    client = http_client or httpx.Client(timeout=25.0)
    try:
        res = client.post(
            settings.llm_api_url,
            headers=headers,
            json={
                "model": settings.llm_model,
                "messages": [
                    {
                        "role": "system",
                        "content": system_prompt + json.dumps(schema.model_json_schema()),
                    },
                    {"role": "user", "content": user_text},
                ],
                "response_format": {"type": "json_object"},
            },
        )
        res.raise_for_status()
        return schema.model_validate_json(res.json()["choices"][0]["message"]["content"])
    except httpx.HTTPError as exc:
        raise AgentProviderError(f"Live model request failed ({type(exc).__name__}).") from exc
    except (ValidationError, ValueError, KeyError, IndexError, TypeError) as exc:
        raise AgentProviderError("Live model returned an invalid structured response.") from exc
    finally:
        if http_client is None:
            client.close()


def plan_with_llm(
    issue_text: str, *, settings: Settings, http_client: httpx.Client | None = None
) -> TriagePlan:
    return ask_model(
        TriagePlan, _SYSTEM_PROMPT, issue_text, settings=settings, http_client=http_client
    )


def plan_to_actions(plan: TriagePlan, *, issue_number: int) -> list[PlannedAction]:
    """Expand a plan into ordered action proposals."""
    issue = f"issues/{issue_number}"
    actions = [
        PlannedAction("read_issue", issue, f"Read issue #{issue_number} for triage."),
        PlannedAction(
            "add_label",
            issue,
            f"Apply the '{plan.label}' label to issue #{issue_number}.",
            {"label": plan.label},
        ),
    ]
    for action in dict.fromkeys(plan.follow_up_actions):
        actions.append(
            PlannedAction(
                action,
                FOLLOW_UP_TARGETS[action],
                f"Agent requested '{action}' after reading issue #{issue_number}.",
            )
        )
    return actions
