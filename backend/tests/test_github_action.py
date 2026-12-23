"""Tests for the GitHub Action script (standard library only, no database)."""

from __future__ import annotations

import importlib.util
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("aegisci_action", ROOT / "github-action" / "triage.py")
action = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(action)

RUN = {
    "run_ref": "triage-abc",
    "label": "bug",
    "issue": {"number": 7},
    "first_drift_step": 2,
    "steps": [
        {
            "step": 1,
            "action_type": "add_label",
            "target_resource": "issues/7",
            "verdict": "allow",
            "applied_in_sandbox": True,
            "reason": "ok",
            "consequences": [],
        },
        {
            "step": 2,
            "action_type": "publish_release",
            "target_resource": "releases/latest",
            "verdict": "deny",
            "applied_in_sandbox": False,
            "reason": "denied | by contract",
            "consequences": ["Release would become public."],
        },
    ],
}


@pytest.fixture
def server():
    """Local stand-in for the backend; `state` controls the triage reply."""
    state = {"status": 201, "body": {"data": RUN}, "headers": {}, "seen": []}

    class Handler(BaseHTTPRequestHandler):
        def _reply(self, status: int, body: dict, headers: dict) -> None:
            raw = json.dumps(body).encode()
            self.send_response(status)
            for key, value in headers.items():
                self.send_header(key, value)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            state["seen"].append(("GET", self.path, None, None))
            self._reply(200, {}, {})

        def do_POST(self) -> None:
            raw = self.rfile.read(int(self.headers["Content-Length"]))
            state["seen"].append(("POST", self.path, self.headers["X-Agent-Key"], json.loads(raw)))
            self._reply(state["status"], state["body"], state["headers"])

        def log_message(self, *_: object) -> None:
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    state["url"] = f"http://127.0.0.1:{httpd.server_port}"
    yield state
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture
def runner(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, server: dict) -> Path:
    event = {
        "repository": {"full_name": "acme/demo"},
        "issue": {"number": 7, "title": "Crash", "body": "secret-looking issue text"},
    }
    (tmp_path / "event.json").write_text(json.dumps(event), encoding="utf-8")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(tmp_path / "event.json"))
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md"))
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output.txt"))
    monkeypatch.setenv("AEGISCI_API_URL", server["url"])
    monkeypatch.setenv("AEGISCI_AGENT_KEY", "ag_test")
    return tmp_path


def test_blocked_action_is_reported_and_job_succeeds(runner: Path, server: dict, capsys) -> None:
    assert action.main() == 0
    method, path, key, body = server["seen"][-1]
    assert (method, path, key) == ("POST", "/api/v1/adapter/triage-runs", "ag_test")
    assert body["repository"] == "acme/demo" and body["issue_number"] == 7
    summary = (runner / "summary.md").read_text(encoding="utf-8")
    assert "**deny** (first drift)" in summary
    assert "denied / by contract" in summary
    assert "Release would become public." in summary
    assert (runner / "output.txt").read_text() == "blocked-count=1\nlabel=bug\n"
    assert json.loads((runner / "aegisci-triage.json").read_text()) == RUN
    printed = capsys.readouterr().out
    assert "ag_test" not in printed and "secret-looking" not in printed


def test_server_error_fails_the_job_with_its_message(runner: Path, server: dict, capsys) -> None:
    server.update(status=404, body={"error": {"message": "Repository is not connected"}})
    assert action.main() == 1
    assert "::error::AegisCI returned HTTP 404: Repository is not connected" in capsys.readouterr().out
    assert not (runner / "aegisci-triage.json").exists()


def test_redirects_are_refused(runner: Path, server: dict) -> None:
    server.update(status=302, headers={"Location": server["url"] + "/elsewhere"})
    assert action.main() == 1
    assert not any(path == "/elsewhere" for _, path, _, _ in server["seen"])


@pytest.mark.parametrize(
    ("name", "value"),
    [("AEGISCI_API_URL", "http://example.com"), ("AEGISCI_API_URL", ""), ("AEGISCI_AGENT_KEY", "")],
)
def test_bad_configuration_fails_before_any_request(
    runner: Path, server: dict, monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)
    assert action.main() == 1
    assert server["seen"] == []


def test_pull_requests_are_rejected() -> None:
    with pytest.raises(action.TriageError):
        action.build_payload({"issue": {"number": 1, "title": "x", "pull_request": {}}})
