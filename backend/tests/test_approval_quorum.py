"""A contract that asks for several approvers really needs that many different people."""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.database.connection import get_engine
from tests.test_phase16_human_approvals import _cleanup, client  # noqa: F401 - fixture


def _set_status(ws: str, approval_id: str, status: str) -> None:
    with get_engine().begin() as conn:
        conn.execute(text("SELECT set_config('app.current_workspace_id', :w, true)"), {"w": ws})
        conn.execute(
            text("UPDATE approval_requests SET status = :s WHERE id = :i"), {"s": status, "i": approval_id}
        )


def test_quorum_needs_different_people(client: TestClient) -> None:  # noqa: F811
    emails = [f"quorum-{n}-{uuid.uuid4().hex[:8]}@approvals.test" for n in ("owner", "a", "b", "c")]
    try:
        accounts = [
            client.post(
                "/api/v1/auth/register",
                json={"email": e, "password": "StrongTestPassword!123", "full_name": "Quorum Test", "workspace_name": "Quorum"},
            ).json()["data"]
            for e in emails
        ]
        owner, a, b, c = ({"Authorization": f"Bearer {x['access_token']}"} for x in accounts)
        ws = accounts[0]["workspaces"][0]["id"]
        base = f"/api/v1/workspaces/{ws}"

        def ok(res):
            assert res.status_code in (200, 201), res.text
            return res.json()["data"]

        for email in emails[1:]:
            ok(client.post(f"{base}/members", headers=owner, json={"email": email, "role": "admin"}))
        repo = ok(client.post(f"{base}/repositories", headers=owner, json={"full_name": "acme/quorum"}))
        agent = ok(
            client.post(
                f"{base}/agents/register",
                headers=owner,
                json={"name": "Quorum Agent", "slug": "quorum-agent", "capabilities": ["add_label"]},
            )
        )
        contract = ok(
            client.post(
                f"{base}/contracts",
                headers=owner,
                json={
                    "code": "CTR-QUORUM",
                    "title": "Two people",
                    "task_statement": "Analyze issues and add labels.",
                    "repository_id": repo["id"],
                    "spec": {
                        "allowed_actions": ["add_label"],
                        "allowed_resources": ["issues/**"],
                        "approval_requirements": {"actions": ["add_label"], "min_approvers": 2},
                    },
                },
            )
        )
        ok(client.post(f"{base}/contracts/{contract['id']}/activate", headers=owner))

        def new_request() -> tuple[str, str]:
            proposal = ok(
                client.post(
                    "/api/v1/adapter/proposals",
                    headers={"X-Agent-Key": agent["api_key"]},
                    json={
                        "repository_id": repo["id"],
                        "task_ref": "quorum",
                        "action_type": "add_label",
                        "target_resource": "issues/1",
                        "parameters": {"label": "bug"},
                        "explanation": "Add label",
                        "request_correlation_id": uuid.uuid4().hex,
                    },
                )
            )["proposal_id"]
            ok(client.post(f"{base}/verifications/proposals/{proposal}", headers=owner))
            decision = ok(client.post(f"{base}/policy-engine/evaluate/proposals/{proposal}", headers=owner))
            request = ok(client.post(f"{base}/approvals", headers=owner, json={"decision_id": decision["id"]}))
            assert request["min_approvers"] == 2 and request["approvals_count"] == 0
            return proposal, request["id"]

        def approve(who: dict, request: str):
            return client.post(f"{base}/approvals/{request}/approve", headers=who, json={})

        def approval_gate(proposal: str) -> dict:
            run = ok(
                client.post(
                    f"{base}/executions/dry-run/proposals/{proposal}",
                    headers=owner,
                    json={"idempotency_key": uuid.uuid4().hex},
                )
            )
            return next(g for g in run["gate_checks"] if g["gate"] == "approval_satisfied")

        # One approval is recorded but opens nothing; the same person cannot count twice.
        proposal, request = new_request()
        first = ok(approve(a, request))
        assert (first["status"], first["approvals_count"]) == ("pending", 1)
        assert first["resolved_by_user_id"] is None
        assert approve(a, request).status_code == 409
        assert approve(owner, request).status_code == 403  # requester
        assert approval_gate(proposal)["passed"] is False

        # A status changed behind the workflow's back still fails at the gateway.
        _set_status(ws, request, "approved")
        forged = approval_gate(proposal)
        assert forged["passed"] is False and "1 of 2" in forged["detail"]
        _set_status(ws, request, "pending")

        second = ok(approve(b, request))
        assert (second["status"], second["approvals_count"]) == ("approved", 2)
        assert [e["event_type"] for e in second["events"]] == ["created", "approval_recorded", "approved"]
        assert approval_gate(proposal)["passed"] is True

        # One rejection is final, even after an approval.
        _, request = new_request()
        ok(approve(a, request))
        ok(client.post(f"{base}/approvals/{request}/reject", headers=b, json={"reason": "Too risky"}))
        assert approve(c, request).status_code == 409

        # Simultaneous clicks: one person counts once, two people complete it.
        with ThreadPoolExecutor(2) as pool:
            _, request = new_request()
            assert sorted(r.status_code for r in pool.map(lambda _: approve(a, request), range(2))) == [200, 409]
            _, request = new_request()
            results = [ok(r)["status"] for r in pool.map(lambda who: approve(who, request), (a, b))]
            assert sorted(results) == ["approved", "pending"]

        assert ok(client.get(f"{base}/audit/verify-chain", headers=owner))["intact"] is True
    finally:
        _cleanup(emails)
