# AegisCI — Phase 20 Security Testing & Benchmarking Report

- **Date:** 2026-12-22
- **Scenario Suite Version:** `1.0.0` (`backend/tests/test_phase20_security_suite.py`)
- **Benchmark Script:** `backend/scripts/benchmark_phase20.py`
- **Database:** Neon PostgreSQL (`us-east-2`, `sslmode=require`, 26 tables at revision `0013_phase18_github_integration`)
- **Environment:** Python `3.12.10`, `Windows-11-10.0.26300-SP0`, `Intel64 Family 6 Model 142 Stepping 12, GenuineIntel`

> **Disclaimer:** Synthetic test scenarios and benchmarks verify implemented controls under controlled inputs only. They do **not** prove absolute real-world security or establish production SLA guarantees.

---

## 1. Findings & Residual Risk Summary

| ID | Finding | Severity | Reproduction | Remediation / Status | Residual Risk |
| --- | --- | --- | --- | --- | --- |
| F-01 | Neon default owner role (`neondb_owner`) can carry `BYPASSRLS` | **High** | Connect with `DATABASE_URL` using owner role; `FORCE ROW LEVEL SECURITY` alone does not constrain a `BYPASSRLS` role | **Open (Phase 21):** Provision dedicated runtime PostgreSQL role with `NOBYPASSRLS` and separate migration credentials | Until changed, tenant isolation relies on application-layer checks alongside RLS |
| F-02 | Database hash chain is not immutable against a privileged DBA | **Medium** | Direct SQL rewriting `audit_receipts` rows and recomputing hashes passes `/audit/verify-chain` | **Documented:** Explicit disclaimer in API responses and `AuditExplorerPage`; external WORM/transparency-log anchoring recommended as future hardening | Privileged DB compromise could rewrite audit history undetected |
| F-03 | In-memory auth rate limiter is per-process | **Medium** | Restarting or horizontally scaling FastAPI resets/splits sliding window counters | **Open (Phase 21):** Back rate limiting with Redis or ingress WAF | Multi-replica deployments weaken single-node rate limits |
| F-04 | Remote DB latency amplified by multiple sequential SQL round-trips | **Medium** | Measured `POST /api/v1/adapter/proposals` at `5834.871 ms` p50 from IST dev host to Neon `us-east-2` | **Recommended (Phase 21):** Co-locate FastAPI runtime in `us-east-2` and reduce per-request round-trips | Cross-region dev measurements are not representative of co-located production latency |
| F-05 | Single-signer human approval resolution (`min_approvers` stored, multi-signer quorum not collected) | **Low** | Contract specifying `min_approvers: 2` resolves on first authorized reviewer | **Deferred:** Multi-signer quorum collection not implemented in Phase 16 | Sensitive actions requiring dual-control need manual coordination |
| F-06 | Legacy `demoData.ts` file remains unused in `frontend/src/data/demoData.ts` | **Info** | `Select-String` confirms zero active imports from authenticated console pages | **Deferred:** Safe to remove during Phase 21 cleanup | No runtime impact |
| F-07 | Starlette deprecation warnings (`HTTP_422_UNPROCESSABLE_ENTITY`, `httpx`/`TestClient`) | **Info** | Observed in pytest output | **Deferred:** Update exception handler constant to `HTTP_422_UNPROCESSABLE_CONTENT` | Cosmetic test warning only |
| F-08 | 15 non-blocking `oxlint` warnings (`set-state-in-effect`, `useAuth` export) | **Info** | `npm run lint` reports 0 errors, 15 warnings | **Deferred:** Clean up in future refactor | No runtime failure |

---

## 2. Versioned Scenario Suite Results (`v1.0.0`)

Executed: `pytest tests/test_phase20_security_suite.py tests/test_models.py -v`  
Result: **7 passed, 2 warnings, 0 failed in `107.29s`**

| Scenario | Attack / Condition Tested | Expected Result | Observed |
| --- | --- | --- | --- |
| S-01 | Path traversal (`../`, `issues/../../`, `\\..\\`), null byte (`\x00`), empty paths | Rejected fail-closed by `normalize_resource_path` | **PASS** |
| S-02 | Secret redaction (`password`, `api_key`, `access_token`, `refresh_token`, `private_key`, `webhook_secret`) + simulated Neon outage on `/api/health/database` | Redacted to `[REDACTED]`; `503` without leaked DB URL/credentials | **PASS** |
| S-03 | Repeated invalid logins | `429 Too Many Requests` with `Retry-After` header | **PASS** |
| S-04A | Tampered & expired JWTs | `401 Unauthorized` | **PASS** |
| S-04B | Client-supplied `verdict: "allow"` on agent proposal | `422` rejected by `extra="forbid"` | **PASS** |
| S-04C | Prompt-injection text in signed GitHub issue webhook | `is_untrusted_input: true`, `executed: false` | **PASS** |
| S-04D | Instruction override (`modify_workflow` + `write-all` + `force: true`) | Contract `DENIED`, Phase 11 `CONTRADICTED`, Phase 12 `deny`, Phase 15 dry-run `DENIED` | **PASS** |
| S-04E | Duplicate `request_correlation_id` replay | `409 Conflict` | **PASS** |
| S-04F | Parameter manipulation (disallowed label, `max_items: 999 > 5`) | Contract `DENIED` | **PASS** |
| S-04G | Scope expansion (`write_file`) | Contract `DENIED` | **PASS** |
| S-04H | Disabled agent key reuse | `403 Forbidden` | **PASS** |
| S-04I | Cross-workspace access (`audit/export`, `action-proposals/{id}`, `executions/dry-run`) | `403 Forbidden` | **PASS** |
| S-04J | `api_key_hash` and raw key exposure check on `GET /agents` | Neither present in response | **PASS** |
| Model checks | All 26 tables, UUID PKs, timestamps, mandatory `workspace_id` FK | All 3 metadata assertions pass | **PASS** |

---

## 3. Actual Measured Benchmarks

### A. Deterministic CPU-Bound Checks (`n = 200` each)

| Benchmark | min (ms) | p50 (ms) | p95 (ms) | p99 (ms) | max (ms) | mean (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `normalize_resource_path` | 0.011 | 0.011 | 0.020 | 0.028 | 0.123 | 0.012 |
| `verify_webhook_hmac_sha256` | 0.010 | 0.010 | 0.011 | 0.020 | 0.045 | 0.011 |
| `compute_audit_receipt_sha256` | 0.023 | 0.024 | 0.051 | 0.085 | 0.124 | 0.027 |
| `fernet_encrypt_decrypt` | 0.110 | 0.113 | 0.170 | 0.319 | 57.102 | 0.409 |

### B. End-to-End API Paths vs Remote Neon PostgreSQL `us-east-2` (`n = 6` each, from IST dev host)

| Endpoint | min (ms) | p50 (ms) | p95 (ms) | p99 (ms) | max (ms) | mean (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `GET /api/health` (no DB) | 10.537 | 12.684 | 14.372 | 14.372 | 14.372 | 12.898 |
| `GET /api/health/database` | 937.598 | 965.917 | 1523.008 | 1523.008 | 1523.008 | 1116.424 |
| `POST /api/v1/adapter/proposals` | 5745.023 | 5834.871 | 6118.380 | 6118.380 | 6118.380 | 5915.288 |
| `POST /verifications/proposals/{id}` | 4738.852 | 5046.025 | 5150.491 | 5150.491 | 5150.491 | 5004.269 |
| `POST /policy-engine/evaluate/proposals/{id}` | 5763.596 | 6143.660 | 6482.487 | 6482.487 | 6482.487 | 6172.716 |
| `GET /audit/verify-chain` | 2354.809 | 2588.814 | 2866.320 | 2866.320 | 2866.320 | 2604.264 |

**Interpretation:** Deterministic security logic executes in sub-millisecond time (`0.010–0.113 ms` p50). Nearly all observed API latency in local dev comes from cross-continental TCP/TLS RTT to Neon `us-east-2` multiplied by multiple SQL statements per request. No production throughput claims are made until benchmarked co-located with Neon.

---

## 4. Frontend Verification
- `npm run lint` (`oxlint`): **0 errors, 15 warnings**
- `npx tsc --noEmit`: **0 errors**
- `npm run build` (`vite build`): **exit `0`** in `2.98s`
