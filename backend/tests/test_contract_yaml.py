"""Contract YAML import/export, templates and AI drafting."""

from __future__ import annotations

import json
import uuid

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.services import contract_drafting
from app.services.contract_documents import (
    ContractDocumentError,
    list_templates,
    parse_contract_yaml,
)
from app.services.contract_drafting import HIGH_RISK_ACTIONS, draft_contract
from app.services.triage_agent import AgentProviderError
from tests.test_phase8_contracts import _cleanup, client  # noqa: F401 - fixture

LIVE = Settings(_env_file=None, llm_api_url="https://llm.example/v1", llm_model="m", llm_api_key="k")
BASE = "code: CTR-1\ntitle: Triage\ntask_statement: Read and label issues.\n"
GOOD = BASE + "spec:\n  allowed_actions: [read_issue]\n"


def _model(reply: object) -> httpx.Client:
    body = {"choices": [{"message": {"content": json.dumps(reply)}}]}
    return httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=body)))


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (BASE, "spec: Field required"),
        (GOOD + "  denied_action: [run_shell]\n", "spec.denied_action"),
        (GOOD + "  approval_requirements: {action: [run_shell]}\n", "approval_requirements.action"),
        (GOOD + "  denied_actions: [run_shell]\n  denied_actions: []\n", "Duplicate field"),
        (GOOD + "  denied_actions: &a [run_shell]\n  allowed_resources: *a\n", "aliases"),
        (GOOD + "  bad: [\n", "Invalid YAML on line"),
        ("!!python/object/apply:os.system [echo hi]", "Invalid YAML"),
        ("? [a]\n: 1\n", "Invalid YAML"),
        ("[" * 9000, "Invalid YAML"),
        ("just text", "named fields"),
        ("x" * 20_001, "longer than"),
    ],
)
def test_bad_yaml_is_rejected_with_a_clear_message(text: str, message: str) -> None:
    with pytest.raises(ContractDocumentError, match=message.replace(".", r"\.")):
        parse_contract_yaml(text)


def test_dates_without_a_timezone_are_utc() -> None:
    parsed = parse_contract_yaml("expires_at: 2099-01-01\n" + GOOD)
    assert parsed.expires_at is not None and parsed.expires_at.isoformat() == "2099-01-01T00:00:00+00:00"


def test_draft_is_tightened_and_keeps_the_developers_words() -> None:
    task = "Publish the release after checks."
    text, notes = draft_contract(
        task,
        settings=LIVE,
        http_client=_model(
            {"title": "Release", "allowed_actions": ["read_file", "publish_release"], "allowed_resources": ["**"]}
        ),
    )
    doc = parse_contract_yaml(text)
    assert doc.task_statement == task
    assert doc.spec.approval_requirements.actions == ["publish_release"]
    assert set(doc.spec.denied_actions) == set(HIGH_RISK_ACTIONS) - {"publish_release"}
    assert ".github/**" in doc.spec.restricted_resources
    assert len(notes) == 2


@pytest.mark.parametrize(
    "change",
    [
        {"allowed_actions": ["become_admin"]},
        {"allowed_actions": []},
        {"allowed_resources": []},
        {"allowed_resources": ["../secrets"]},
        {"approval_requirements": {}},
    ],
)
def test_invalid_model_suggestions_are_rejected(change: dict) -> None:
    reply = {"title": "T1", "allowed_actions": ["read_issue"], "allowed_resources": ["issues/**"]} | change
    with pytest.raises(AgentProviderError):
        draft_contract("Label issues.", settings=LIVE, http_client=_model(reply))


def test_yaml_contract_api(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    emails = [f"yaml-{n}-{uuid.uuid4().hex[:8]}@contracts.test" for n in ("a", "b")]
    try:
        owner, other = (
            client.post(
                "/api/v1/auth/register",
                json={"email": e, "password": "StrongTestPassword!123", "full_name": "Yaml Test", "workspace_name": "Yaml Test"},
            ).json()["data"]
            for e in emails
        )
        headers = {"Authorization": f"Bearer {owner['access_token']}"}
        stranger = {"Authorization": f"Bearer {other['access_token']}"}
        base = f"/api/v1/workspaces/{owner['workspaces'][0]['id']}"
        url = f"{base}/contracts"
        client.post(f"{base}/repositories", headers=headers, json={"full_name": "acme/app"})

        templates = client.get(f"{url}/templates", headers=headers).json()["data"]
        assert [t["id"] for t in templates] == [t["id"] for t in list_templates()]
        assert len(templates) == 4

        # Every template imports as a draft, activates, and survives export then import.
        for template in templates:
            source = "repository: Acme/App\n" + template["yaml"]
            made = client.post(f"{url}/import", headers=headers, json={"yaml": source})
            assert made.status_code == 201, made.text
            contract = made.json()["data"]
            assert contract["status"] == "draft"
            assert contract["repository_id"]

            exported = client.get(f"{url}/{contract['id']}/export", headers=headers).json()["data"]["yaml"]
            assert parse_contract_yaml(exported).spec == parse_contract_yaml(source).spec
            again = yaml.safe_load(exported) | {"code": contract["code"] + "-2"}
            copy = client.post(f"{url}/import", headers=headers, json={"yaml": yaml.safe_dump(again)})
            assert copy.status_code == 201, copy.text
            assert client.post(f"{url}/{contract['id']}/activate", headers=headers).status_code == 200

        typo = client.post(f"{url}/import", headers=headers, json={"yaml": GOOD + "  denied_action: []\n"})
        assert typo.status_code == 422
        assert "denied_action" in typo.json()["error"]["message"]
        unknown = client.post(f"{url}/import", headers=headers, json={"yaml": "repository: a/b\n" + GOOD})
        assert unknown.status_code == 422
        duplicate = client.post(f"{url}/import", headers=headers, json={"yaml": templates[0]["yaml"]})
        assert duplicate.status_code == 409

        # Other workspaces see nothing.
        assert client.get(f"{url}/templates", headers=stranger).status_code == 403
        assert client.get(f"{url}/{contract['id']}/export", headers=stranger).status_code == 403
        assert client.post(f"{url}/import", headers=stranger, json={"yaml": GOOD}).status_code == 403

        # Drafting is honestly off without a model, and never saves anything with one.
        task = {"task_statement": "Label new issues."}
        monkeypatch.setenv("LLM_API_URL", "")
        get_settings.cache_clear()
        assert client.post(f"{url}/draft", headers=headers, json=task).status_code == 503
        monkeypatch.setenv("LLM_API_URL", "https://llm.example/v1")
        monkeypatch.setenv("LLM_MODEL", "m")
        get_settings.cache_clear()
        real_ask = contract_drafting.ask_model
        reply = {"title": "Label issues", "allowed_actions": ["add_label"], "allowed_resources": ["issues/**"]}
        monkeypatch.setattr(
            contract_drafting, "ask_model", lambda *a, **k: real_ask(*a, **(k | {"http_client": _model(reply)}))
        )
        before = client.get(url, headers=headers).json()["data"]["total"]
        assert client.post(f"{url}/draft", headers=stranger, json=task).status_code == 403
        drafted = client.post(f"{url}/draft", headers=headers, json=task)
        assert drafted.status_code == 200, drafted.text
        assert parse_contract_yaml(drafted.json()["data"]["yaml"]).spec.allowed_actions == ["add_label"]
        assert client.get(url, headers=headers).json()["data"]["total"] == before
    finally:
        _cleanup(emails)
