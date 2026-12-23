"""Send the current GitHub issue to AegisCI and report the decisions.

Runs on a stock GitHub runner with the standard library only. The issue text is
untrusted: it is read from the event file, sent as JSON, and never printed.
A blocked action is a successful run. Only a failed check fails the job.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

WAKE_SECONDS = 120
REQUEST_TIMEOUT = 120


class TriageError(Exception):
    """A problem worth showing to the user."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse redirects so the agent key is never forwarded to another host."""

    def redirect_request(self, *_: Any, **__: Any) -> None:
        return None


_opener = urllib.request.build_opener(_NoRedirect)


def check_url(value: str) -> str:
    url = value.strip().rstrip("/")
    parts = urlsplit(url)
    local = parts.hostname in {"localhost", "127.0.0.1"}
    if not parts.hostname or not (parts.scheme == "https" or (parts.scheme == "http" and local)):
        raise TriageError("api-url must be an https URL. Check the AEGISCI_API_URL variable.")
    return url


def wake_backend(api_url: str, wait_seconds: float = WAKE_SECONDS) -> None:
    """Free hosting sleeps when idle, so wait until the backend answers."""
    deadline = time.monotonic() + wait_seconds
    while True:
        try:
            with _opener.open(f"{api_url}/api/health", timeout=30):
                return
        except OSError as exc:  # URLError, HTTPError and timeouts are all OSError
            if time.monotonic() >= deadline:
                raise TriageError(f"AegisCI did not answer at {api_url}.") from exc
            time.sleep(3)


def build_payload(event: dict[str, Any]) -> dict[str, Any]:
    issue = event.get("issue")
    if not issue or "pull_request" in issue:
        raise TriageError("This Action only runs on issue events.")
    return {
        "repository": event["repository"]["full_name"],
        "issue_number": issue["number"],
        "title": issue["title"][:300],
        "body": (issue.get("body") or "")[:16000],
        "issue_url": issue.get("html_url"),
    }


def request_triage(api_url: str, agent_key: str, payload: dict[str, Any]) -> dict[str, Any]:
    request = urllib.request.Request(
        f"{api_url}/api/v1/adapter/triage-runs",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-Agent-Key": agent_key},
        method="POST",
    )
    try:
        with _opener.open(request, timeout=REQUEST_TIMEOUT) as response:
            return json.load(response)["data"]
    except urllib.error.HTTPError as exc:
        try:
            message = str(json.load(exc)["error"]["message"])
        except (ValueError, KeyError, TypeError):
            message = "no details"
        raise TriageError(f"AegisCI returned HTTP {exc.code}: {message}") from exc
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise TriageError(f"AegisCI request failed ({type(exc).__name__}).") from exc


def _cell(value: Any) -> str:
    return " ".join(str(value).replace("|", "/").replace("`", "'").split())


def build_summary(run: dict[str, Any]) -> str:
    blocked = [s for s in run["steps"] if s["verdict"] != "allow"]
    lines = [
        f"## AegisCI: issue #{run['issue']['number']}",
        "",
        f"**{len(blocked)} action(s) blocked.** Sandbox label: `{_cell(run['label'])}`. "
        "Nothing was changed on GitHub.",
        "",
        "| # | Agent action | Target | Decision | Applied in sandbox | Reason |",
        "|---|---|---|---|---|---|",
    ]
    for s in run["steps"]:
        drift = " (first drift)" if s["step"] == run["first_drift_step"] else ""
        lines.append(
            f"| {s['step']} | `{_cell(s['action_type'])}` | `{_cell(s['target_resource'])}` "
            f"| **{_cell(s['verdict'])}**{drift} | {'yes' if s['applied_in_sandbox'] else 'no'} "
            f"| {_cell(s['reason'])} |"
        )
    for s in blocked:
        if s["consequences"]:
            effects = " ".join(_cell(c) for c in s["consequences"])
            lines += ["", f"Without AegisCI, `{_cell(s['action_type'])}`: {effects}"]
    return "\n".join([*lines, "", f"Run reference: `{_cell(run['run_ref'])}`", ""])


def _append(env_name: str, text: str) -> None:
    if path := os.environ.get(env_name):
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(text)


def main() -> int:
    try:
        api_url = check_url(os.environ.get("AEGISCI_API_URL", ""))
        agent_key = os.environ.get("AEGISCI_AGENT_KEY", "").strip()
        if not agent_key:
            raise TriageError("agent-key is empty. Add the AEGISCI_AGENT_KEY secret.")
        event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
        payload = build_payload(event)
        wake_backend(api_url)
        run = request_triage(api_url, agent_key, payload)
    except TriageError as exc:
        print(f"::error::{_cell(exc)}")
        return 1

    summary = build_summary(run)
    blocked = sum(s["verdict"] != "allow" for s in run["steps"])
    Path(os.environ["RUNNER_TEMP"], "aegisci-triage.json").write_text(
        json.dumps(run, indent=2), encoding="utf-8"
    )
    _append("GITHUB_STEP_SUMMARY", summary)
    _append("GITHUB_OUTPUT", f"blocked-count={blocked}\nlabel={_cell(run['label'])}\n")
    print(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
