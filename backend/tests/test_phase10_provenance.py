"""Phase 10 Provenance Tracking tests against live Neon PostgreSQL."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import get_settings
from app.core.security import auth_rate_limiter, set_workspace_rls_context
from app.database.connection import dispose_engine, get_engine, get_session_factory
from app.main import create_app
from app.models.enums import ProvenanceSourceType
from app.models.runtime import ProvenanceRecord
from app.services.provenance import (
    compute_provenance_digest,
    validate_parent_reference,
    verify_provenance_digest,
)


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    dispose_engine()
    get_settings.cache_clear()
    auth_rate_limiter.reset()
    if not get_settings().is_database_configured:
        pytest.skip("Neon DATABASE_URL not configured")
    monkeypatch.setenv("AUTH_RATE_LIMIT_MAX", "200")
    get_settings.cache_clear()
    with TestClient(create_app()) as tc:
        yield tc
    dispose_engine()
    get_settings.cache_clear()


def _cleanup(emails: list[str]) -> None:
    with get_engine().begin() as conn:
        for email in emails:
            row = conn.execute(text("SELECT id FROM users WHERE email = :e"), {"e": email}).first()
            if row:
                uid = row[0]
                conn.execute(text("SELECT set_config('app.current_user_id', :u, true)"), {"u": str(uid)})
                conn.execute(text("DELETE FROM workspaces WHERE created_by_user_id = :u"), {"u": uid})
                conn.execute(text("DELETE FROM users WHERE id = :u"), {"u": uid})


def test_deterministic_sha256_hashing() -> None:
    wid = uuid.uuid4()
    pid = uuid.uuid4()
    aid = uuid.uuid4()
    d1 = compute_provenance_digest(
        workspace_id=wid,
        proposal_id=pid,
        agent_id=aid,
        source_type=ProvenanceSourceType.AGENT_INPUT,
        source_ref="task:1",
        event_type="agent_request_received",
        sequence_number=1,
        correlation_id="c1",
        parent_record_id=None,
        attributes_json={"b": 2, "a": 1},
    )
    d2 = compute_provenance_digest(
        workspace_id=wid,
        proposal_id=pid,
        agent_id=aid,
        source_type=ProvenanceSourceType.AGENT_INPUT,
        source_ref="task:1",
        event_type="agent_request_received",
        sequence_number=1,
        correlation_id="c1",
        parent_record_id=None,
        attributes_json={"a": 1, "b": 2},
    )
    assert d1 == d2
    assert len(d1) == 64


def test_phase10_auto_capture_trace_verify_tamper_and_isolation(client: TestClient) -> None:
    e1 = f"p10-a-{uuid.uuid4().hex[:8]}@phase10.test"
    e2 = f"p10-b-{uuid.uuid4().hex[:8]}@phase10.test"
    pw = "StrongTestPassword!123"
    try:
        a = client.post("/api/v1/auth/register", json={"email": e1, "password": pw, "full_name": "P10 A", "workspace_name": "P10 WS A"}).json()["data"]
        b = client.post("/api/v1/auth/register", json={"email": e2, "password": pw, "full_name": "P10 B", "workspace_name": "P10 WS B"}).json()["data"]
        ha = {"Authorization": f"Bearer {a['access_token']}"}
        hb = {"Authorization": f"Bearer {b['access_token']}"}
        wa = a["workspaces"][0]["id"]

        repo = client.post(f"/api/v1/workspaces/{wa}/repositories", headers=ha, json={"full_name": "acme/p10"}).json()["data"]
        reg = client.post(
            f"/api/v1/workspaces/{wa}/agents/register",
            headers=ha,
            json={"name": "Prov Agent", "slug": "prov-agent", "capabilities": ["read_issue"]},
        ).json()["data"]
        api_key = reg["api_key"]

        exp = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        c = client.post(
            f"/api/v1/workspaces/{wa}/contracts",
            headers=ha,
            json={
                "code": "CTR-P10",
                "title": "P10 Contract",
                "task_statement": "Read issues only.",
                "repository_id": repo["id"],
                "expires_at": exp,
                "spec": {"allowed_actions": ["read_issue"], "denied_actions": []},
            },
        ).json()["data"]
        assert client.post(f"/api/v1/workspaces/{wa}/contracts/{c['id']}/activate", headers=ha).status_code == 200

        corr = f"corr-p10-{uuid.uuid4().hex[:8]}"
        res = client.post(
            "/api/v1/adapter/proposals",
            headers={"X-Agent-Key": api_key},
            json={
                "repository_id": repo["id"],
                "task_ref": "task-p10",
                "action_type": "read_issue",
                "target_resource": "issues/7",
                "explanation": "Capture provenance chain",
                "request_correlation_id": corr,
            },
        )
        assert res.status_code == 201
        proposal_id = res.json()["data"]["proposal_id"]

        # Proposal provenance has 3 ordered nodes
        chain = client.get(f"/api/v1/workspaces/{wa}/provenance/proposals/{proposal_id}", headers=ha).json()["data"]
        assert len(chain) == 3
        assert [n["sequence_number"] for n in chain] == [1, 2, 3]
        assert [n["event_type"] for n in chain] == [
            "agent_request_received",
            "action_proposal_normalized",
            "contract_evaluated",
        ]
        root_id = chain[0]["root_record_id"]
        assert root_id == chain[0]["id"]
        assert chain[1]["parent_record_id"] == chain[0]["id"]
        assert chain[2]["parent_record_id"] == chain[1]["id"]

        # Root trace & lineage endpoints
        trace = client.get(f"/api/v1/workspaces/{wa}/provenance/traces/{root_id}", headers=ha).json()["data"]
        assert len(trace) == 3
        lineage = client.get(f"/api/v1/workspaces/{wa}/provenance/{chain[1]['id']}/lineage", headers=ha).json()["data"]
        assert lineage["parent"]["id"] == chain[0]["id"]
        assert lineage["children"][0]["id"] == chain[2]["id"]

        # Verify digest passes
        ver = client.post(f"/api/v1/workspaces/{wa}/provenance/{chain[0]['id']}/verify", headers=ha).json()["data"]
        assert ver["matches"] is True
        assert ver["integrity_status"] == "verified"

        # Cross-workspace access denied (403)
        assert client.get(f"/api/v1/workspaces/{wa}/provenance/traces/{root_id}", headers=hb).status_code == 403

        # Self-reference rejected
        db = get_session_factory()()
        try:
            set_workspace_rls_context(db, uuid.UUID(wa))
            with pytest.raises(HTTPException) as exc:
                validate_parent_reference(
                    db,
                    workspace_id=uuid.UUID(wa),
                    record_id=uuid.UUID(chain[0]["id"]),
                    parent_record_id=uuid.UUID(chain[0]["id"]),
                )
            assert exc.value.status_code == 400

            # Tamper detection on modified payload
            node = db.query(ProvenanceRecord).filter(ProvenanceRecord.id == uuid.UUID(chain[0]["id"])).first()
            assert node is not None
            node.attributes_json = {"tampered": True}
            tamper_res = verify_provenance_digest(node)
            assert tamper_res["matches"] is False
            assert tamper_res["integrity_status"] == "mismatch"
            db.rollback()
        finally:
            db.close()

        # Recorded provenance cannot be modified/deleted via API
        assert client.patch(f"/api/v1/workspaces/{wa}/provenance/{chain[0]['id']}", headers=ha, json={}).status_code in (404, 405)
        assert client.delete(f"/api/v1/workspaces/{wa}/provenance/{chain[0]['id']}", headers=ha).status_code in (404, 405)
    finally:
        _cleanup([e1, e2])
