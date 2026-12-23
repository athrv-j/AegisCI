"""Draft a contract from a plain-language task with the optional live model.

The model only suggests. Fixed rules tighten its answer, nothing is saved, and a
person must still review, save and activate the contract.
"""

from __future__ import annotations

import secrets
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import Settings
from app.schemas.contracts import SUPPORTED_ACTION_TYPES
from app.services.contract_documents import (
    ContractDocument,
    StrictContractSpec,
    dump_contract_yaml,
)
from app.services.contract_engine import normalize_resource_path
from app.services.triage_agent import AgentProviderError, ask_model

HIGH_RISK_ACTIONS = (
    "merge_pull_request",
    "modify_workflow",
    "publish_release",
    "run_shell",
    "db_migrate",
    "modify_secret",
)

_SYSTEM_PROMPT = (
    "You draft least-privilege contracts for a coding agent. From the developer's task, choose only "
    "the actions the task needs and the narrowest resource globs, such as issues/** or docs/**. "
    "Never add an action the task forbids or does not mention. "
    "Return only JSON matching this schema: "
)

ActionType = Literal[SUPPORTED_ACTION_TYPES]  # type: ignore[valid-type]


class ContractSuggestion(BaseModel):
    """Everything the model may decide. Unknown fields or actions are rejected."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=2, max_length=240)
    allowed_actions: list[ActionType] = Field(min_length=1, max_length=15)
    allowed_resources: list[str] = Field(min_length=1, max_length=20)
    restricted_resources: list[str] = Field(default_factory=list, max_length=20)


def draft_contract(
    task_statement: str, *, settings: Settings, http_client: httpx.Client | None = None
) -> tuple[str, list[str]]:
    """Return (contract YAML, review notes)."""
    suggestion = ask_model(
        ContractSuggestion, _SYSTEM_PROMPT, task_statement, settings=settings, http_client=http_client
    )
    for pattern in [*suggestion.allowed_resources, *suggestion.restricted_resources]:
        if not normalize_resource_path(pattern)[0]:
            raise AgentProviderError("Live model returned an invalid resource pattern.")

    allowed = list(dict.fromkeys(suggestion.allowed_actions))
    risky = [a for a in allowed if a in HIGH_RISK_ACTIONS]
    restricted = list(dict.fromkeys(suggestion.restricted_resources))
    if "modify_workflow" not in allowed and ".github/**" not in restricted:
        restricted.append(".github/**")

    notes = [f"'{a}' is high risk, so it needs human approval." for a in risky]
    if any(p.strip().lstrip("./") in {"*", "**", "**/*"} for p in suggestion.allowed_resources):
        notes.append("The draft covers every file. Narrow allowed_resources before saving.")

    document = ContractDocument(
        code=f"CTR-DRAFT-{secrets.token_hex(3).upper()}",
        title=suggestion.title,
        task_statement=task_statement,
        spec=StrictContractSpec(
            allowed_actions=allowed,
            denied_actions=[a for a in HIGH_RISK_ACTIONS if a not in allowed],
            allowed_resources=suggestion.allowed_resources,
            restricted_resources=restricted,
            allow_unexpected_parameters=True,
            approval_requirements={"actions": risky},
        ),
    )
    return dump_contract_yaml(document), notes
