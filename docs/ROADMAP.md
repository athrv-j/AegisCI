# AegisCI — Development Roadmap & Status Tracker

> **Approved Visual Direction:** OQO-inspired studio silver, deep petrol (`#00171a` / `#002125`), and teal/cyan (`#2f94a0` / `#68cad4`) palette, Figtree typography, existing 3D glossy bead capsule, existing landing page structure, and existing dashboard layout.  
> **Mandatory Database:** Neon PostgreSQL (SQLAlchemy 2.x + `psycopg` 3 + Alembic). **SQLite is prohibited.**

---

## Status Legend

- **VERIFIED COMPLETE** — Implemented and verified by automated checks/build/tests (or real external integration test where applicable).
- **IN PROGRESS** — Partially implemented; specific remaining tasks or verification gates are still open.
- **BLOCKED** — Code is prepared, but verification/completion is blocked on external credentials, infrastructure, or an explicit prerequisite.
- **NOT STARTED** — No production implementation exists yet.

---

## Current Phase Status Summary

| Phase | Title | Status | Evidence / Blocker |
| --- | --- | --- | --- |
| 0 | Codebase Audit | **VERIFIED COMPLETE** | [CODEBASE_AUDIT.md](CODEBASE_AUDIT.md) |
| 1 | Frontend Stabilization | **VERIFIED COMPLETE** | `oxlint` 0/0, `tsc --noEmit` 0, `vite build` exit 0 |
| 2 | Performance Engineering | **VERIFIED COMPLETE** | [PERFORMANCE_REPORT.md](PERFORMANCE_REPORT.md), entry chunk `253.11 kB` (−87.5%) |
| 3 | Design System Refinement | **IN PROGRESS** | Core OQO tokens & console alignment done; WebP/AVIF raster optimization & full multi-viewport visual regression remain |
| 4 | Backend Architecture | **VERIFIED COMPLETE** | FastAPI scaffold, structured logging, error handling, 19/19 `pytest` passing |
| 5 | Neon PostgreSQL Integration | **VERIFIED COMPLETE** | Live Neon `SELECT 1` healthy + `alembic upgrade head` (`0001_initial_schema`) applied with exit `0` |
| 6 | Authentication and Multi-Tenant Workspaces | **VERIFIED COMPLETE** | Migration `0002_phase6_auth_and_rls` live on Neon (`FORCE RLS` on 12 tables), 22/22 `pytest` passing, frontend auth & build verified |
| 7 | Data Models and Persistence | **VERIFIED COMPLETE** | Migration `0003_phase7_8_contracts` live on Neon, workspace-scoped repos/CRUD APIs, cross-tenant FK checks, live dashboard & policy integration, 24/24 `pytest` passing |
| 8 | Intent Contract Engine | **VERIFIED COMPLETE** | Typed contract schema, deterministic validator, lifecycle/immutability/SHA-256, action matcher, live Contract Studio UI, 24/24 `pytest` passing |
| 9 | Agent Adapter | **VERIFIED COMPLETE** | Migration `0004_phase9_agent_adapter` live on Neon, `X-Agent-Key` auth, strict `extra="forbid"` schemas, offline demo agent, live `AgentLabPage`, Neon `pytest` passing |
| 10 | Provenance Tracking | **VERIFIED COMPLETE** | Migration `0005_phase10_provenance` live on Neon, directed graph + cycle checks, SHA-256 content digests, auto-capture in Agent Adapter, live `ProvenancePage`, Neon `pytest` passing |
| 11 | Intent Verification | **VERIFIED COMPLETE** | Migration `0006_phase11_intent_verification` live on Neon (`FORCE RLS`), deterministic verifier separate from contract compatibility, advisory semantic interface, live `AgentLabPage` action, Neon `pytest` passing |
| 12 | Deterministic Policy Engine | **VERIFIED COMPLETE** | Migration `0007_phase12_policy_engine` live on Neon (`FORCE RLS` on `policy_rule_audit_logs`), strict `DENY > ESCALATE > ALLOW`, reproducible hashes, live `PolicyEnginePage`, Neon `pytest` passing |
| 13 | Security Digital Twin | **VERIFIED COMPLETE** | Migration `0008_phase13_digital_twin` live on Neon (`FORCE RLS` on 2 new tables), deterministic simulation adapters, live `DigitalTwinPage`, Neon `pytest` (4/4) & frontend checks passing |
| 14 | Intent Drift Detection | **VERIFIED COMPLETE** | Migration `0009_phase14_intent_drift` live on Neon (`FORCE RLS`), 8 explainable signals (facts vs heuristics), proposal & sequence assessments, live `IntentDriftPage`, Neon `pytest` (4/4) & frontend checks passing |
| 15 | Controlled Execution | **VERIFIED COMPLETE** | Migration `0010_phase15_execution_gateway` live on Neon (`FORCE RLS`), real execution disabled by default, dry-run/allowlist/JIT re-check/timeout→`UNKNOWN`, live `ExecutionGatewayPage`, Neon `pytest` (4/4) & frontend checks passing |
| 16 | Human Approval System | **VERIFIED COMPLETE** | Migration `0011_phase16_human_approvals` live on Neon (`FORCE RLS`), immutable SHA-256 binding, SoD/RBAC/expiry/cancel, live `ApprovalsPage`, Neon `pytest` (4/4) & frontend checks passing |
| 17 | Audit and Integrity | **VERIFIED COMPLETE** | Migration `0012_phase17_audit_receipts` live on Neon, canonical SHA-256 hash-linked receipts with advisory locks, tamper/gap detection, transactional hooks, live `AuditExplorerPage`, Neon `pytest` (5/5) & frontend checks passing |
| 18 | GitHub Integration | **VERIFIED COMPLETE** | Migration `0013_phase18_github_integration` live on Neon (`FORCE RLS`), Fernet encryption, HMAC-SHA256 webhooks & replay dedup, untrusted tagging, live `GitHubIntegrationPage`, Neon `pytest` (5/5) & frontend checks passing (real github.com App install requires user env creds) |
| 19 | Frontend-Backend Integration | **VERIFIED COMPLETE** | All 12 console routes wired to live Neon APIs (zero `ModulePlaceholder` routes, stale `DEMO_MODE_LABEL` removed), silent 12-min session refresh, live `SettingsPage`, E2E test (4/4) & frontend build passing |
| 20 | Security Testing and Benchmarking | **VERIFIED COMPLETE** | [THREAT_MODEL.md](THREAT_MODEL.md), [SECURITY_REPORT_PHASE20.md](SECURITY_REPORT_PHASE20.md), adversarial suite `7/7` passing on live Neon, real CPU/Neon benchmarks measured, frontend checks passing |
| 21 | Production Deployment | **VERIFIED COMPLETE** | Live on Render (`https://aegisci-hxx2.onrender.com`, `222 ms` Neon DB) + Vercel (`https://frontend-six-blue-12.vercel.app`) + Neon (`0014_preauth_rls_lookups`, `aegisci_runtime` `NOBYPASSRLS`, 23 `FORCE RLS`) + GitHub (`athrv-j/AegisCI` `main`); `17/17` live public HTTPS smoke tests passed (`PROD_SMOKE_FAILURES: 0`) |

---

## Detailed Phase Breakdown

### 0. Codebase Audit — `VERIFIED COMPLETE`
Full read-only forensic audit covering architecture, defects, performance bottlenecks, security gaps, asset inventory, and build/lint baseline. Documented in [CODEBASE_AUDIT.md](CODEBASE_AUDIT.md).

### 1. Frontend Stabilization — `VERIFIED COMPLETE`
Added `AppErrorBoundary`, lazy-loaded all routes, canonicalized client-side preview path matching (`pathMatcher.ts`), separated demonstration fixtures from live workspace snapshots (`demoData.ts`), fixed `AgentLabPage` replay and `OverviewPage` chart/table states, aligned console pages to OQO petrol/teal tokens, hardened fullscreen drawer accessibility, fixed full-width edge-to-edge layout, and restored live animations under reduced-motion system settings.

### 2. Performance Engineering — `VERIFIED COMPLETE`
Implemented adaptive WebGL quality tiers (`950` / `1,550` / `1,900` beads), off-screen `IntersectionObserver` + hidden-tab `visibilitychange` pausing, color-convergence and pointer-bounds short-circuits, WebGL listener cleanup, Rolldown vendor chunking (`three-vendor`, `charts-vendor`, `motion-vendor`), font preloads, and dead `@font-face` cleanup. Documented in [PERFORMANCE_REPORT.md](PERFORMANCE_REPORT.md).

### 3. Design System Refinement — `IN PROGRESS`
Core visual tokens, Figtree font hierarchy, brand mark, landing page composition, and console shell/pages match the approved OQO direction. Remaining work:
- Done: `oqo-sphere` and `oqo-swarm-detail` are now WebP (5.09 MB to 0.71 MB). The PNG originals remain in Git history.
- Complete multi-viewport visual regression sweep (large desktop, laptop, tablet, mobile).
- Done: removed files that nothing imported (Vite template files, `SecurityGatewayScene.tsx`, `ModulePlaceholder.tsx`, `demoData.ts`, `pathMatcher.ts`).

### 4. Backend Architecture — `VERIFIED COMPLETE`
FastAPI application factory (`backend/app/main.py`), Pydantic Settings, structured JSON logging with URL credential redaction, `RequestContextMiddleware` (`X-Request-ID`, timing header), centralized exception handling, CORS via environment variables, `/api/health`, `/api/health/database`, `/api/v1/status`, and 19 passing `pytest` checks.

### 5. Neon PostgreSQL Integration — `VERIFIED COMPLETE`
SQLAlchemy 2.x + `psycopg` 3 engine, SSL enforcement (`sslmode=require`), pooled `DATABASE_URL` + unpooled `DIRECT_DATABASE_URL` configuration, and live Neon verification passed (`check_database_health()` returned `healthy`). Initial migration `0001_initial_schema` applied cleanly to Neon via `alembic upgrade head` (`ALEMBIC_EXIT=0`).

### 6. Authentication and Multi-Tenant Workspaces — `VERIFIED COMPLETE`
Implemented Argon2id password hashing, short-lived JWT access tokens, SHA-256 hashed refresh token rotation with family reuse detection, logout revocation, sliding-window auth rate limiting (`429` + `Retry-After`), non-enumerating register/login errors, workspace CRUD & RBAC (`owner`, `admin`, `developer`, `viewer`), migration `0002_phase6_auth_and_rls` applied to live Neon (`FORCE ROW LEVEL SECURITY` on all 12 workspace-scoped tables), and frontend login/register/protected routes/workspace selector/logout. Verified via `pytest` (22/22 passed against live Neon) and frontend `oxlint`/`tsc`/`vite build`.

### 7. Data Models and Persistence — `VERIFIED COMPLETE`
Extended models with soft-delete (`deleted_at`) and drift-score `CHECK` constraints (`0..100`), added workspace-scoped repository helpers (`workspace_repo.py`) and Pydantic schemas (`resources.py`), implemented workspace-scoped CRUD APIs (`resources.py`) with cross-workspace FK verification and read-only enforcement on `security_decisions`/`audit_receipts`, and connected `OverviewPage` and `PolicyEnginePage` to live Neon PostgreSQL data (new workspaces start empty). Verified via migration `0003_phase7_8_contracts` and live Neon `pytest`.

### 8. Intent Contract Engine — `VERIFIED COMPLETE`
Implemented explicit typed Pydantic contract schemas (`schemas/contracts.py`), deterministic fail-closed validation and action-compatibility matching (`services/contract_engine.py`, zero LLMs), canonical POSIX resource normalization with traversal rejection, SHA-256 hashing and immutability on activation, full lifecycle endpoints (`validate`/`activate`/`suspend`/`revoke`/`versions`/`match`), and connected `ContractStudioPage` to live Neon APIs. Verified via live Neon `pytest` (24/24 passing) and frontend `oxlint`/`tsc`/`vite build`.

### 9. Agent Adapter — `VERIFIED COMPLETE`
Implemented provider-independent Agent Adapter with SHA-256 hashed `X-Agent-Key` authentication, capability declarations, strict `extra="forbid"` Pydantic schemas rejecting client-supplied verdicts, duplicate `request_correlation_id` protection (`409`), deterministic offline demo agent, Phase 8 Intent Contract compatibility evaluation (no direct execution), live `AgentLabPage` integration, and migration `0004_phase9_agent_adapter` verified on live Neon PostgreSQL (`test_phase9_agent_adapter.py` passing, frontend `oxlint`/`tsc`/`vite build` passing).

### 10. Provenance Tracking — `VERIFIED COMPLETE`
Extended `ProvenanceRecord` with directed graph linkage (`agent_id`, `parent_record_id`, `root_record_id`, `sequence_number`, `event_type`, `correlation_id`) and DB self-cycle `CHECK` constraint (`0005_phase10_provenance`). Implemented canonical SHA-256 content digesting and verification, cycle/cross-workspace ancestry validation, automatic 3-step transactional capture in Agent Adapter (`agent_request_received` → `action_proposal_normalized` → `contract_evaluated`), read-only provenance APIs, and live `ProvenancePage` explorer. Verified on live Neon PostgreSQL (`test_phase10_provenance.py` 2/2 passing, frontend `oxlint`/`tsc`/`vite build` passing).

### 11. Intent Verification — `VERIFIED COMPLETE`
Added `IntentVerification` model and migration `0006_phase11_intent_verification` (with `FORCE ROW LEVEL SECURITY` on live Neon). Implemented deterministic, zero-LLM Intent Verification engine (`services/intent_verification.py`) strictly separating `contract_compatibility`, `task_intent_compatibility`, `provenance_completeness`, and `uncertainty`, with advisory-only `SemanticAnalyzer` protocol that cannot override deterministic failures. Added `/api/v1/workspaces/{workspace_id}/verifications` endpoints and wired `Verify Intent` into `AgentLabPage`. Verified via live Neon `pytest` and frontend `oxlint`/`tsc`/`vite build`.

### 12. Deterministic Policy Engine — `VERIFIED COMPLETE`
Extended `PolicyRule` (`conditions_json`, `version`, `updated_by_user_id`), `SecurityDecision` (`contract_version_id`, `verification_id`, `policy_version_snapshot`, `contract_compatibility`, `intent_outcome`, `matched_rules_json`, `risk_factors_json`, `inputs_snapshot_json`, `decision_hash`), and added `policy_rule_audit_logs` (`FORCE ROW LEVEL SECURITY`) via migration `0007_phase12_policy_engine`. Implemented deterministic, fail-closed policy evaluation (`services/policy_engine.py`, `DENY > ESCALATE > ALLOW`, zero LLMs, zero execution) with reproducible SHA-256 hashes, RBAC-protected `/policy-engine` APIs, and live `PolicyEnginePage` integration. Verified via live Neon `pytest` (4/4 passing) and frontend `oxlint`/`tsc`/`vite build`.

### 13. Security Digital Twin — `VERIFIED COMPLETE`
Added `TwinSnapshot` (`twin_snapshots`) and `TwinSimulationRun` (`twin_simulation_runs`) with `FORCE ROW LEVEL SECURITY` via migration `0008_phase13_digital_twin` (applied live on Neon PostgreSQL, 19 tables total). Implemented deterministic, zero-side-effect simulation engine (`services/digital_twin.py`) supporting `read_issue`, `add_label`, `remove_label`, `read_file`, `write_file`, `modify_workflow`, and `create_branch` against isolated deep-copied snapshots, returning `UNSUPPORTED` for non-adapted actions and `REVIEW_REQUIRED` for missing/stale/partial snapshots or invalid paths, with SHA-256 `simulation_hash` repeatability and links to `contract_version_id`, `verification_id`, and `decision_id`. Added workspace-scoped `/digital-twin` APIs (including single-snapshot, single-run, and `/diff` endpoints) and live `DigitalTwinPage` (`/app/digital-twin`) clearly labeled as simulation-only. Verified via live Neon `pytest` (4/4 passing) and frontend `oxlint`/`tsc --noEmit`/`vite build`.

### 14. Intent Drift Detection — `VERIFIED COMPLETE`
Added `IntentDriftAssessment` (`intent_drift_assessments`) with `FORCE ROW LEVEL SECURITY` via migration `0009_phase14_intent_drift` (applied live on Neon PostgreSQL, 20 tables total). Implemented deterministic, zero-mutation drift engine (`services/intent_drift.py`) with 8 explainable signals (`ACTION_SCOPE_EXPANSION`, `NEW_RESOURCE_TARGET`, `REPOSITORY_CHANGE`, `PRIVILEGED_ACTION_TYPE`, `PARAMETER_ESCALATION`, `TASK_CONTRADICTION`, `REPEATED_DENIED_ATTEMPTS`, `CHANGED_INSTRUCTION_SOURCE`), strictly separating observed facts from heuristic indicators, using categorical severities (no uncalibrated probabilities), explicitly stating drift is not proof of prompt injection, supporting individual-proposal and sequence-level versioned assessments with SHA-256 repeatability hashes, and handling missing baselines as `indeterminate`. Added `/intent-drift` APIs and live `IntentDriftPage` (`/app/drift`). Verified via live Neon `pytest` (4/4 passing) and frontend `oxlint`/`tsc --noEmit`/`vite build`.

### 15. Controlled Execution — `VERIFIED COMPLETE`
Added `ExecutionAttempt` (`execution_attempts`) and `ExecutionEvent` (`execution_events`) with `FORCE ROW LEVEL SECURITY` and workspace-scoped idempotency constraint via migration `0010_phase15_execution_gateway` (applied live on Neon PostgreSQL, 22 tables total). Added fail-closed config settings in `core/config.py` (`EXECUTION_ENABLED=false` by default, empty allowlists). Implemented `services/execution_gateway.py` enforcing legal transitions across `RECEIVED`, `VALIDATING`, `DENIED`, `ESCALATED`, `READY`, `EXECUTING`, `SUCCEEDED`, `FAILED`, and `UNKNOWN`, just-in-time re-verification of workspace/agent/contract/verification/policy/simulation/approval gates, bounded retries, timeouts/unconfirmed returns resolving safely to `UNKNOWN`, partial failure handling (`FAILED`), and zero GitHub production writes. Added `/executions` APIs and live `ExecutionGatewayPage` (`/app/executions`, linked in sidebar). Verified via live Neon `pytest` (4/4 passing) and frontend `oxlint`/`tsc --noEmit`/`vite build`.

### 16. Human Approval System — `VERIFIED COMPLETE`
Extended `ApprovalStatus` with `cancelled`, extended `ApprovalRequest` with immutable SHA-256 binding fields (`binding_sha256`, `proposal_id`, `contract_version_id`, `verification_id`, `simulation_run_id`, `policy_version_snapshot`, `requested_parameters_json`, `evidence_summary_json`, `require_separation_of_duties`, `min_approvers`, `required_roles_json`, `idempotency_key`), and added append-only `ApprovalEvent` (`approval_events` with `FORCE ROW LEVEL SECURITY`) via migration `0011_phase16_human_approvals` (applied live on Neon PostgreSQL, 23 tables total). Implemented `services/approval_workflow.py` enforcing legal transitions (`PENDING → APPROVED | REJECTED | EXPIRED | CANCELLED`), RBAC, separation of duties (blocking self-approval), required rejection reason, auto-expiry, replay/duplicate protection, and live binding integrity verification; tightened Phase 15 `approval_satisfied` gate to verify `binding_sha256`; disabled raw `PATCH /approval-requests/{id}` bypass (`409`). Added `/approvals` APIs (in-app status only) and live `ApprovalsPage` (`/app/approvals`, linked in sidebar). Verified via live Neon `pytest` (4/4 passing) and frontend `oxlint`/`tsc --noEmit`/`vite build`.

### 17. Audit and Integrity — `VERIFIED COMPLETE`
Extended `AuditReceipt` (`audit_receipts`) with `sequence_number` (unique per workspace), `schema_version`, `event_type`, `event_ref_type`, `event_ref_id`, nullable references to proposal/contract version/verification/simulation/approval/execution/decision, `recorded_at`, and `audit_status` via migration `0012_phase17_audit_receipts` (applied live on Neon PostgreSQL). Implemented `services/audit_receipts.py` with canonical JSON serialization, secret redaction, SHA-256 hash chaining serialized per workspace via `pg_advisory_xact_lock`, chain/segment integrity verification (`ALTERED_CONTENT`, `MISSING_SEQUENCE`, `BROKEN_CHAIN_LINK`, `REORDERED_TIMESTAMP`), and explicit DBA-immutability disclaimer noting external anchoring is future hardening. Added transactional receipt hooks in `policy_engine.py`, `approval_workflow.py`, and `execution_gateway.py`, read-only `/audit` APIs (`405` on `PUT`/`PATCH`/`DELETE`), and live `AuditExplorerPage` (`/app/audit`). Verified via live Neon `pytest` (5/5 passing) and frontend `oxlint`/`tsc --noEmit`/`vite build`.

### 18. GitHub Integration — `VERIFIED COMPLETE`
Added `GitHubInstallation` (`github_installations`), `GitHubRepositoryConnection` (`github_repository_connections`), and `GitHubWebhookDelivery` (`github_webhook_deliveries`) with `FORCE ROW LEVEL SECURITY` via migration `0013_phase18_github_integration` (applied live on Neon PostgreSQL, 26 tables total). Installed `cryptography-46.0.7` for Fernet encryption-at-rest of installation tokens and RS256 GitHub App JWT signing. Implemented `services/github_integration.py` with constant-time HMAC-SHA256 webhook verification (`X-Hub-Signature-256`), global `delivery_id` deduplication/replay rejection (`409`), strict workspace/repository validation, `installation.deleted` disconnection, untrusted external input tagging (`is_untrusted_input=True`, `executed=False`), audit receipt recording, and honest `503` when GitHub App credentials are unconfigured. Added `/api/v1/github/webhooks` and workspace-scoped `/github` APIs, plus live `GitHubIntegrationPage` (`/app/github`). Verified via live Neon `pytest` (5/5 passing; webhook signatures tested with local HMAC secret, real `github.com` App exchange pending user credentials) and frontend `oxlint`/`tsc --noEmit`/`vite build`.

### 19. Frontend-Backend Integration — `VERIFIED COMPLETE`
Removed stale `DEMO_MODE_LABEL` from authenticated `AppLayout.tsx` (replaced with `Live Neon Workspace` badge), added skip-link/ARIA keyboard navigation, added silent 12-minute session refresh in `AuthContext.tsx`, expanded `OverviewPage.tsx` with live pipeline stage counts across all security stages, and replaced the final `/app/settings` placeholder with live `SettingsPage.tsx` (profile, workspace member RBAC management, live `/api/health` & `/api/health/database` checks, and honest unimplemented-features list). Verified full-stack pipeline (`register → refresh → member RBAC → repo/agent/contract → proposal → provenance → verification → policy → digital twin → drift → SoD approval → dry-run execution → intact audit chain → untrusted GitHub webhook → 12× 403 isolation`) via `tests/test_phase19_e2e_workflow.py` + `tests/test_models.py` (4/4 passing on live Neon) and frontend `oxlint`/`tsc --noEmit`/`vite build` (zero `ModulePlaceholder` chunks remain).

### 20. Security Testing and Benchmarking — `VERIFIED COMPLETE`
Created structured 10-threat model in [THREAT_MODEL.md](THREAT_MODEL.md), versioned (`1.0.0`) adversarial security test suite (`backend/tests/test_phase20_security_suite.py`), and reproducible synthetic benchmark script (`backend/scripts/benchmark_phase20.py`). Verified path traversal rejection, secret redaction, Neon outage `503` safety, auth rate limiting (`429` + `Retry-After`), tampered/expired JWTs (`401`), client-verdict spoofing (`422`), prompt-injection containment, replay protection (`409`), parameter manipulation, scope expansion, disabled agent (`403`), and cross-workspace isolation (`403`) — **7/7 passed** on live Neon PostgreSQL. Recorded actual measured CPU (`0.010–0.113 ms` p50) and remote Neon `us-east-2` API (`0.97–6.14 s` p50) latencies plus findings/residual risks in [SECURITY_REPORT_PHASE20.md](SECURITY_REPORT_PHASE20.md). Frontend `oxlint` (0 errors, 15 warnings), `tsc --noEmit` (0 errors), `vite build` (exit `0`).

### 21. Production Deployment — `VERIFIED COMPLETE`
Live production stack deployed and end-to-end verified:
- **GitHub:** `https://github.com/athrv-j/AegisCI` (`main`, `oqo-assets/` excluded locally, zero secrets committed).
- **Render Backend:** `https://aegisci-hxx2.onrender.com` (Docker, `ohio`/`us-east-2`, `EXECUTION_ENABLED=false`, `AUTH_COOKIE_SAMESITE=none`, `AUTH_COOKIE_SECURE=true`, `/api/docs` `404`, HSTS & security headers verified, Neon DB latency **`222.41 ms`**).
- **Vercel Frontend:** `https://frontend-six-blue-12.vercel.app` (SPA routes `/`, `/login`, `/app/contracts` `200`, `VITE_API_BASE_URL` baked in, zero `localhost:8000` refs, security headers verified).
- **Neon PostgreSQL:** `0014_preauth_rls_lookups (head)`, `aegisci_runtime` (`NOBYPASSRLS`), `23` `FORCE RLS` tables, `3` locked `SECURITY DEFINER` helpers (`public_exec=False`, `runtime_exec=True`), append-only audit/event grants verified (`VERIFY_RLS_EXIT=0`).
- **Live public HTTPS smoke test (`17/17` passed, `0` failures, temp records cleaned up):** `register`, `HttpOnly; Secure; SameSite=None` cookie flags, evil-origin CSRF `403`, cross-site refresh rotation `200`, repo, contract create/activate, policy rule, legacy bypass `409`, agent register returning `ag_` key, adapter invalid `401` / valid `201`, intent verification `VERIFIED`, policy eval `escalate`, overview batch `200`, audit chain `intact`, and `logout` `200`.
- **Optional follow-ups (non-blocking):** configure real GitHub.com webhook URL (`https://aegisci-hxx2.onrender.com/api/v1/github/webhooks`), add isolated Neon `TEST_DATABASE_URL` branch for CI, tighten `DELETE` grants on `users`/`workspaces`/`refresh_tokens`, and finish Phase 3 raster optimization.
