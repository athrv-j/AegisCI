"""Reproducible Phase 20 synthetic latency benchmark (writes JSON report).

Reports REAL measured percentiles (min, p50, p95, p99, max) across CPU-bound
deterministic engines and live Neon PostgreSQL HTTP paths.
Never fabricates or extrapolates benchmark numbers.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import platform
import statistics
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings
from app.core.security import auth_rate_limiter
from app.database.connection import dispose_engine, get_engine
from app.main import create_app
from app.services.audit_receipts import compute_receipt_hash
from app.services.contract_engine import normalize_resource_path
from app.services.github_integration import decrypt_secret, encrypt_secret, verify_webhook_signature


def _stats(samples_ms: list[float]) -> dict[str, float]:
    s = sorted(samples_ms)
    n = len(s)
    def pct(p: float) -> float:
        idx = min(n - 1, max(0, int(round((p / 100.0) * (n - 1)))))
        return round(s[idx], 3)
    return {
        "n": n,
        "min_ms": round(s[0], 3),
        "p50_ms": pct(50),
        "p95_ms": pct(95),
        "p99_ms": pct(99),
        "max_ms": round(s[-1], 3),
        "mean_ms": round(statistics.mean(s), 3),
    }


def _bench_cpu(fn, iterations: int = 200) -> dict[str, float]:
    samples: list[float] = []
    for _ in range(iterations):
        t0 = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - t0) * 1000.0)
    return _stats(samples)


def run_benchmarks() -> dict:
    results: dict = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "environment": {
            "python": platform.python_version(),
            "os": platform.platform(),
            "processor": platform.processor(),
        },
        "note": "Synthetic local/remote-Neon measurements only; not production SLA guarantees.",
        "cpu_benchmarks": {},
        "live_neon_api_benchmarks": {},
    }

    # CPU-bound deterministic paths (n=200)
    ws = uuid.uuid4()
    key = Fernet.generate_key().decode("utf-8")
    raw_body = b'{"action":"opened","issue":{"number":42}}'
    sig = "sha256=" + hmac.new(b"bench-secret", raw_body, hashlib.sha256).hexdigest()

    results["cpu_benchmarks"]["normalize_resource_path"] = _bench_cpu(
        lambda: normalize_resource_path("issues/../../.github/workflows/deploy.yml"), 200
    )
    results["cpu_benchmarks"]["compute_audit_receipt_sha256"] = _bench_cpu(
        lambda: compute_receipt_hash(
            schema_version="1.0",
            workspace_id=ws,
            sequence_number=1,
            previous_receipt_hash=None,
            event_type="policy_decision",
            event_ref_type="security_decision",
            event_ref_id="dec-1",
            recorded_at_iso="2026-12-22T00:00:00+00:00",
            envelope={"verdict": "allow", "risk_score": 5, "action": "read_issue"},
        ),
        200,
    )
    results["cpu_benchmarks"]["verify_webhook_hmac_sha256"] = _bench_cpu(
        lambda: verify_webhook_signature(raw_body=raw_body, signature_header=sig, secret="bench-secret"),
        200,
    )
    results["cpu_benchmarks"]["fernet_encrypt_decrypt"] = _bench_cpu(
        lambda: decrypt_secret(encrypt_secret("ghs_sample_token", key), key),
        200,
    )

    # Live Neon API paths (n=6 to stay fast on remote us-east-2 Neon)
    auth_rate_limiter.reset()
    email = f"bench-{uuid.uuid4().hex[:8]}@phase20.test"
    pw = "StrongBenchPassword!123"
    with TestClient(create_app()) as client:
        try:
            u = client.post(
                "/api/v1/auth/register",
                json={"email": email, "password": pw, "full_name": "Bench", "workspace_name": "Bench WS"},
            ).json()["data"]
            h = {"Authorization": f"Bearer {u['access_token']}"}
            ws_id = u["workspaces"][0]["id"]
            base = f"/api/v1/workspaces/{ws_id}"

            repo = client.post(f"{base}/repositories", headers=h, json={"full_name": "acme/bench"}).json()["data"]
            reg = client.post(
                f"{base}/agents/register",
                headers=h,
                json={"name": "Bench Agent", "slug": "bench-agent", "capabilities": ["read_issue"]},
            ).json()["data"]
            exp = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
            c = client.post(
                f"{base}/contracts",
                headers=h,
                json={
                    "code": "CTR-BENCH",
                    "title": "Bench Contract",
                    "task_statement": "Analyze issues.",
                    "repository_id": repo["id"],
                    "expires_at": exp,
                    "spec": {"allowed_actions": ["read_issue"], "allowed_resources": ["issues/**"]},
                },
            ).json()["data"]
            client.post(f"{base}/contracts/{c['id']}/activate", headers=h)

            def measure_http(fn, n: int = 6) -> dict[str, float]:
                ms: list[float] = []
                for _ in range(n):
                    t0 = time.perf_counter()
                    r = fn()
                    ms.append((time.perf_counter() - t0) * 1000.0)
                    assert r.status_code in (200, 201), f"HTTP {r.status_code}: {r.text}"
                return _stats(ms)

            results["live_neon_api_benchmarks"]["GET /api/health"] = measure_http(
                lambda: client.get("/api/health"), 6
            )
            results["live_neon_api_benchmarks"]["GET /api/health/database"] = measure_http(
                lambda: client.get("/api/health/database"), 6
            )

            created_pids: list[str] = []
            def submit_prop():
                r = client.post(
                    "/api/v1/adapter/proposals",
                    headers={"X-Agent-Key": reg["api_key"]},
                    json={
                        "repository_id": repo["id"],
                        "task_ref": "bench-t",
                        "action_type": "read_issue",
                        "target_resource": "issues/1",
                        "explanation": "bench read",
                        "request_correlation_id": f"bench-{uuid.uuid4().hex}",
                    },
                )
                if r.status_code == 201:
                    created_pids.append(r.json()["data"]["proposal_id"])
                return r

            results["live_neon_api_benchmarks"]["POST /api/v1/adapter/proposals"] = measure_http(submit_prop, 6)
            idx = 0
            def run_ver():
                nonlocal idx
                pid = created_pids[idx % len(created_pids)]
                idx += 1
                return client.post(f"{base}/verifications/proposals/{pid}", headers=h)

            results["live_neon_api_benchmarks"]["POST /verifications/proposals/{id}"] = measure_http(run_ver, 6)
            idx_p = 0
            def run_pol():
                nonlocal idx_p
                pid = created_pids[idx_p % len(created_pids)]
                idx_p += 1
                return client.post(f"{base}/policy-engine/evaluate/proposals/{pid}", headers=h)

            results["live_neon_api_benchmarks"]["POST /policy-engine/evaluate/proposals/{id}"] = measure_http(run_pol, 6)
            results["live_neon_api_benchmarks"]["GET /audit/verify-chain"] = measure_http(
                lambda: client.get(f"{base}/audit/verify-chain", headers=h), 6
            )
        finally:
            with get_engine().begin() as conn:
                row = conn.execute(text("SELECT id FROM users WHERE email = :e"), {"e": email}).first()
                if row:
                    uid = row[0]
                    conn.execute(text("SELECT set_config('app.current_user_id', :u, true)"), {"u": str(uid)})
                    conn.execute(text("DELETE FROM workspaces WHERE created_by_user_id = :u"), {"u": uid})
                    conn.execute(text("DELETE FROM users WHERE id = :u"), {"u": uid})
    dispose_engine()
    return results


if __name__ == "__main__":
    out = run_benchmarks()
    print(json.dumps(out, indent=2))
