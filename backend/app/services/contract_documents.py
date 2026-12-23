"""Intent contracts as YAML documents: strict import, export and starter templates."""

from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.models.governance import ContractVersion, IntentContract
from app.schemas.contracts import (
    ApprovalRequirement,
    ContractVersionSpec,
    ParameterConstraint,
    RiskLimits,
)

MAX_YAML_CHARS = 20_000
TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "contract_templates"


class ContractDocumentError(ValueError):
    """The YAML text is not a valid contract. The message is safe to show."""


# The API ignores unknown fields. In a hand-written file that would hide a typo
# such as "denied_action" and silently drop a protection, so YAML is stricter.
class _StrictConstraint(ParameterConstraint):
    model_config = ConfigDict(extra="forbid")


class _StrictApproval(ApprovalRequirement):
    model_config = ConfigDict(extra="forbid")


class _StrictRiskLimits(RiskLimits):
    model_config = ConfigDict(extra="forbid")


def _as_utc(value: datetime | None) -> datetime | None:
    return value.replace(tzinfo=timezone.utc) if value and value.tzinfo is None else value


class StrictContractSpec(ContractVersionSpec):
    model_config = ConfigDict(extra="forbid")

    parameter_constraints: dict[str, _StrictConstraint] = Field(default_factory=dict)
    approval_requirements: _StrictApproval = Field(default_factory=_StrictApproval)
    risk_limits: _StrictRiskLimits = Field(default_factory=_StrictRiskLimits)

    _expires_utc = field_validator("expires_at")(_as_utc)


class ContractDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=2, max_length=40)
    title: str = Field(min_length=2, max_length=240)
    description: str | None = None
    task_statement: str = Field(min_length=5, max_length=4000)
    repository: str | None = Field(default=None, pattern=r"^[^/\s]+/[^/\s]+$", max_length=255)
    max_drift_score: int = Field(default=25, ge=0, le=100)
    expires_at: datetime | None = None
    spec: StrictContractSpec

    _expires_utc = field_validator("expires_at")(_as_utc)


class _StrictLoader(yaml.SafeLoader):
    """Safe loader that also rejects aliases (expansion attacks) and duplicate keys."""

    def compose_node(self, parent: Any, index: Any) -> Any:
        if self.check_event(yaml.AliasEvent):
            raise ContractDocumentError("YAML aliases (*name) are not allowed in contracts.")
        return super().compose_node(parent, index)

    def construct_mapping(self, node: Any, deep: bool = False) -> dict[Any, Any]:
        keys = [k.value for k, _ in node.value if isinstance(k, yaml.ScalarNode)]
        repeated = {k for k in keys if keys.count(k) > 1}
        if repeated:
            raise ContractDocumentError(f"Duplicate field: {sorted(repeated)[0]}.")
        return super().construct_mapping(node, deep=deep)


def parse_contract_yaml(text: str) -> ContractDocument:
    if len(text) > MAX_YAML_CHARS:
        raise ContractDocumentError(f"Contract YAML is longer than {MAX_YAML_CHARS} characters.")
    try:
        raw = yaml.load(text, Loader=_StrictLoader)  # noqa: S506 - subclass of SafeLoader
    except ContractDocumentError:
        raise
    except yaml.MarkedYAMLError as exc:
        line = f" on line {exc.problem_mark.line + 1}" if exc.problem_mark else ""
        raise ContractDocumentError(f"Invalid YAML{line}: {exc.problem}.") from exc
    except (yaml.YAMLError, RecursionError, ValueError, TypeError) as exc:
        raise ContractDocumentError("Invalid YAML.") from exc
    if not isinstance(raw, dict):
        raise ContractDocumentError("Contract YAML must be a list of named fields.")
    try:
        return ContractDocument.model_validate(raw)
    except ValidationError as exc:
        problems = [
            f"{'.'.join(str(p) for p in e['loc']) or 'contract'}: {e['msg']}" for e in exc.errors()[:5]
        ]
        raise ContractDocumentError("; ".join(problems)) from exc


def dump_contract_yaml(document: ContractDocument) -> str:
    data = document.model_dump(mode="json", exclude_defaults=True)
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=100)


def export_contract_yaml(
    contract: IntentContract, version: ContractVersion, repository_name: str | None
) -> str:
    scope = version.scope_constraints or {}
    return dump_contract_yaml(
        ContractDocument(
            code=contract.code,
            title=contract.title,
            description=contract.description,
            task_statement=contract.task_statement,
            repository=repository_name,
            max_drift_score=contract.max_drift_score,
            expires_at=version.expires_at or contract.expires_at,
            spec=StrictContractSpec(
                allowed_actions=version.allowed_actions or [],
                denied_actions=version.denied_actions or [],
                allowed_resources=version.allowed_resources or [],
                restricted_resources=version.restricted_resources or [],
                parameter_constraints=version.parameter_constraints or {},
                allow_unexpected_parameters=bool(scope.get("allow_unexpected_parameters", False)),
                approval_requirements=version.approval_requirements or {},
                risk_limits=version.risk_limits or {},
            ),
        )
    )


@lru_cache(maxsize=1)
def list_templates() -> tuple[dict[str, str], ...]:
    templates = []
    for path in sorted(TEMPLATE_DIR.glob("*.yaml")):
        text = path.read_text(encoding="utf-8")
        templates.append({"id": path.stem, "title": parse_contract_yaml(text).title, "yaml": text})
    return tuple(templates)
