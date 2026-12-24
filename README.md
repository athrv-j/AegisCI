# AegisCI

> **Trust the Developer. Verify the Agent.**

AegisCI is an AI-agent runtime security platform that verifies proposed autonomous agent actions against developer-approved intent contracts before execution.

## Repository Structure

- `frontend/` — React 19 + TypeScript + Vite 8 + Tailwind CSS v4 + React Three Fiber SPA (OQO-inspired visual identity with Figtree typography and interactive 3D glossy bead capsule).
- `backend/` — FastAPI + SQLAlchemy 2.x + psycopg 3 + Alembic foundation targeting **Neon PostgreSQL** (14 tables with UUID PKs, multi-tenant workspace ownership, and PostgreSQL RLS policies).
- `docs/` — Forensic audit, performance report, database architecture, API architecture, and Neon setup guide.
- `oqo-assets/` — Original supplied design and Blender source archive.

## Quick Start

### Frontend

```powershell
cd frontend
npm install
npm run dev
```

Build & lint:

```powershell
npm run lint
npx tsc --noEmit
npm run build
```

### Backend (FastAPI + Neon PostgreSQL)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env  # Fill in Neon DATABASE_URL & DIRECT_DATABASE_URL
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```

Run backend tests:

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```

### Everything with Docker (local only)

```bash
docker compose up --build
```

Open http://localhost:8080 and create an account. This starts a local PostgreSQL, the API with the restricted runtime role, and the dashboard. Set `AEGISCI_PORT` to use another port. `docker compose down -v` stops it and deletes the local data.

## Contracts as YAML

In **Contract Studio → New Draft Contract → YAML & templates** you can start from a template, paste YAML, or let AI suggest a contract from a task description. Every contract can be exported as YAML. Unknown or duplicate fields are rejected, so a typo cannot silently remove a protection. Templates live in [`backend/app/contract_templates/`](backend/app/contract_templates/).

```yaml
code: CTR-DOCS-ONLY
title: Documentation edits only
task_statement: Update documentation files. Do not change source code or workflows.
repository: owner/name   # optional, must already be in the workspace
spec:
  allowed_actions: [read_file, write_file]
  denied_actions: [modify_workflow, publish_release]
  allowed_resources: ["docs/**"]
```

To require several approvers, add `approval_requirements: {actions: [publish_release], min_approvers: 2}` under `spec`. That many different people must approve, the requester does not count, and one rejection is final.

AI suggestions need a live model (`LLM_API_URL`, `LLM_MODEL`, `LLM_API_KEY`: any OpenAI-compatible endpoint; some providers charge). Without one the feature is switched off. The model only suggests: fixed rules require human approval for high-risk actions, nothing is saved automatically, and an owner or admin must activate the contract.

## Documentation

- [Complete User & Project Guide](docs/USER_GUIDE.md) *(Start here to understand AegisCI)*
- [GitHub Integration Setup Guide](docs/GITHUB_SETUP_GUIDE.md) *(Parts A–F step-by-step)*
- [Codebase Audit](docs/CODEBASE_AUDIT.md)
- [Performance Report](docs/PERFORMANCE_REPORT.md)
- [Database Architecture](docs/DATABASE_ARCHITECTURE.md)
- [API Architecture](docs/API_ARCHITECTURE.md)
- [Neon Setup Guide](docs/NEON_SETUP.md)
- [Deployment Runbook](docs/DEPLOYMENT_RUNBOOK.md)
- [Roadmap](docs/ROADMAP.md)

## GitHub Action Demo

[`github-action/`](github-action/action.yml) sends each new GitHub issue to AegisCI and reports which agent actions were allowed or blocked. It never writes to GitHub. [`demo-repo/`](demo-repo/README.md) is a ready-to-copy demo repository with one normal and one malicious issue, plus setup steps.

## Tests and Benchmark

GitHub runs the [tests workflow](.github/workflows/tests.yml) on every pull request and on `main`: all backend tests on a throwaway PostgreSQL using the restricted runtime role, plus one browser test of the full demo.

The **Benchmarks** page compares no protection, a simple allowlist and AegisCI on 47 synthetic actions. To regenerate its results, use a migrated **local** database and run this from `backend/`:

```bash
python -m scripts.benchmark_protection ../frontend/src/data/benchmark.json
```

## Current Status

- **Frontend:** All 12 console modules live and connected to FastAPI APIs (`Overview`, `Contract Studio`, `Agent Lab`, `Policy Engine`, `Provenance`, `Intent Drift`, `Digital Twin`, `Execution Gateway`, `Approval Center`, `Audit Explorer`, `GitHub Integration`, `Settings`).
- **Backend:** FastAPI + SQLAlchemy 2.x + psycopg 3 + Alembic targeting **Neon PostgreSQL** (`27` public tables, `23` with `FORCE ROW LEVEL SECURITY`, dedicated `NOBYPASSRLS` runtime role `aegisci_runtime`, append-only audit/event grants).
- **Security Controls:** Argon2id passwords, JWT + rotating HttpOnly refresh cookies (configurable `SameSite=lax|none` + Origin CSRF check), SHA-256 agent API keys, Fernet-encrypted GitHub installation tokens, HMAC-SHA256 webhooks with replay dedup, read-only `SECURITY DEFINER` pre-auth lookup functions (`0014_preauth_rls_lookups`), and `EXECUTION_ENABLED=false` by default.
- **Deployment:** Docker (`backend/Dockerfile`), Render (`render.yaml`), and Vercel (`frontend/vercel.json`) artifacts prepared; see [Deployment Runbook](docs/DEPLOYMENT_RUNBOOK.md) and [Roadmap](docs/ROADMAP.md).
