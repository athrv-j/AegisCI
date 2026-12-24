# AegisCI — Permanent Agent & Engineering Rules (`AGENTS.md`)

All contributors and AI agents working in this repository must follow these rules without exception.

---

## 1. Visual Design & Frontend Preservation

- **The existing frontend is the design source of truth.**
- **Never rebuild the frontend from scratch.**
- **Never replace the OQO-inspired visual identity** — preserve:
  - Studio silver (`#c8c9cb` / `#e4e6e7`), deep petrol (`#00171a` / `#002125`), and teal/cyan (`#2f94a0` / `#68cad4`) color system.
  - Figtree typography hierarchy.
  - Existing brand logo and wordmark.
  - Existing 3D glossy particle capsule (`OqoBeadCapsuleScene.tsx`).
  - Existing landing page editorial structure.
  - Existing dashboard console layout and component styling.
- **Preserve existing working functionality.** Make surgical, minimal changes rather than speculative rewrites.
- **Do not delete original design source assets** (`oqo-assets/`) or licensed font files without verifying usage and redistribution permissions.

## 2. Database & Backend Architecture

- **Neon PostgreSQL is the mandatory and only database.**
- **SQLite is strictly prohibited** (no SQLite fallback, no SQLite test DBs that bypass PostgreSQL behavior).
- Use SQLAlchemy 2.x, `psycopg` 3 (`postgresql+psycopg://`), SSL (`sslmode=require`), and Alembic migrations.
- Use Neon **pooled** URLs (`DATABASE_URL`) for application runtime and **direct** URLs (`DIRECT_DATABASE_URL`) for Alembic migrations.
- **Never hardcode credentials, print database URLs with passwords, or commit `.env` files.**

## 3. Data Honesty & User Feedback

- **No fake production data.** Keep demonstration fixtures explicitly separated and clearly labeled (`DEMO_MODE_LABEL`, `DEMO_MODE_NOTICE`).
- **Never display synthetic records as real customer activity** or invent production metrics/benchmarks.
- **No false success notifications.** Report real status from actual execution; never silently swallow API or database errors.
- **Do not claim an external integration (e.g., Neon, GitHub) works until a real connection check succeeds.**

## 4. Security & Multi-Tenancy

- **All security decisions must be backend-enforced.** Frontend checks are UX previews only and are never authoritative.
- **All protected data must be workspace-scoped** via mandatory `workspace_id` foreign keys, server-side membership checks (`require_workspace_membership`), and PostgreSQL Row Level Security (RLS).
- **Never trust a `workspace_id` or user identity supplied by the frontend without server-side verification.**
- Fail closed (`401` / `403`) on missing or invalid authentication/authorization.
- Never expose internal stack traces, SQL queries, or secrets in API responses or logs.

## 5. Performance & Verification

- **Performance must be measured, not guessed.** Record real bundle sizes, build output, and test results rather than fabricating FPS or latency numbers.
- **Every completed phase must pass verification** (frontend: `oxlint`, `tsc --noEmit`, `vite build`; backend: `pytest`, Alembic checks) before being marked `VERIFIED COMPLETE` in `docs/ROADMAP.md`.
- **Never mark a phase complete merely because code was generated.**

## 6. Scope Discipline

- **Follow `docs/ROADMAP.md` sequentially.**
- **Do not implement future phases prematurely.** Complete and verify the requested phase, update documentation truthfully, and stop for approval.
