# AegisCI — Phase 21 Production Deployment & Rollback Runbook

> **Deployment Status:** **PREPARED — NOT YET LIVE.** No cloud deployment or public URL has been created yet; explicit user hosting configuration, credential rotation, and approval are required before going live.

---

## 1. Architecture Overview

- **Frontend:** React 19 + Vite static bundle (`frontend/dist`) hosted on Vercel / Cloudflare Pages (`frontend/vercel.json` provides SPA routing + security headers).
- **Backend:** FastAPI container (`backend/Dockerfile`, non-root Python 3.12-slim) hosted in **`ohio` / `us-east-2`** co-located with Neon PostgreSQL (`render.yaml` optional blueprint provided).
- **Database:** Neon PostgreSQL (`us-east-2`, `sslmode=require`, 27 public tables — 23 with `ENABLE` + `FORCE ROW LEVEL SECURITY` at Alembic head `0013_phase18_github_integration`).

---

## 2. Immediate Pre-Deploy Action: Rotate Previously Exposed Template Credentials

During the Phase 21 audit, `backend/.env.example` was found to contain live-looking Neon credentials and a `JWT_SECRET_KEY`. The file has now been scrubbed to placeholders. **Before deploying to production:**
1. Rotate the `neondb_owner` password inside the Neon Console.
2. Generate a brand-new `JWT_SECRET_KEY` (`python -c "import secrets; print(secrets.token_urlsafe(48))"`).
3. Update your local `backend/.env` and hosting secret manager with the rotated values.

---

## 3. Dedicated `NOBYPASSRLS` Runtime Role Setup

Currently the local Neon connection uses `neondb_owner`, which has `rolbypassrls = True`. **For production runtime isolation:**

1. Run [setup_neon_runtime_role.sql](../backend/scripts/setup_neon_runtime_role.sql) using your **migration/owner** connection (`DIRECT_DATABASE_URL`) after replacing `<STRONG_RUNTIME_PASSWORD>`.
   - Grants least-privilege DML (`SELECT, INSERT, UPDATE, DELETE`) on application tables.
   - Revokes `CREATE` on schema `public` and revokes writes on `alembic_version`.
   - Revokes `UPDATE, DELETE` on append-only tables: `audit_receipts`, `policy_rule_audit_logs`, `execution_events`, `approval_events`.
2. Set runtime `DATABASE_URL` to the **pooled** URL using `aegisci_runtime`.
3. Keep `DIRECT_DATABASE_URL` on the **unpooled** migration/owner role strictly for Alembic migrations.
4. Verify enforcement with the real runtime role:
   ```bash
   cd backend
   python scripts/verify_rls_runtime_role.py
   ```
   Expected output: `PASS: Runtime role enforces NOBYPASSRLS and FORCE ROW LEVEL SECURITY.` (exit `0`).

---

## 4. Required Environment Variable Names (Never Commit Values)

### Backend (`render.yaml` / container secret manager)
- `APP_ENV=production`
- `APP_DEBUG=false`
- `LOG_LEVEL=INFO`
- `DATABASE_URL` *(pooled Neon URL using `aegisci_runtime`)*
- `DIRECT_DATABASE_URL` *(unpooled Neon URL using migration role — Alembic only)*
- `DB_SSL_MODE=require`
- `JWT_SECRET_KEY` *(>= 32 random chars)*
- `AUTH_COOKIE_SECURE=true`
- `AUTH_RATE_LIMIT_MAX=10`
- `CORS_ORIGINS` *(exact HTTPS frontend origin, no `*`, no `localhost`)*
- `EXECUTION_ENABLED=false` *(keep `false` until executor credentials & allowlists are explicitly approved)*
- `EXECUTION_ALLOWED_ACTIONS=` *(empty = fail-closed)*
- `EXECUTION_ALLOWED_TARGETS=` *(empty = fail-closed)*
- `GITHUB_APP_ID`, `GITHUB_APP_SLUG`, `GITHUB_APP_PRIVATE_KEY`, `GITHUB_WEBHOOK_SECRET`, `CREDENTIALS_ENCRYPTION_KEY` *(optional; required for Phase 18 live GitHub App sync)*

### Frontend (Vercel / Cloudflare Pages)
- `VITE_API_BASE_URL=https://<YOUR_BACKEND_DOMAIN>` *(never put backend secrets in `VITE_*`)*

---

## 5. Migration Order, Backup/Restore & Rollback

### Safe Migration Procedure
1. **Create a Neon branch/snapshot backup** before running any migration (`neonctl branches create --name pre-deploy-YYYYMMDD`).
2. Run migrations strictly via the unpooled migration role:
   ```bash
   cd backend
   alembic upgrade head
   alembic current
   ```
3. Never run destructive downgrades in production without explicit approval and a verified Neon restore branch.

### Backup & Restore
- Neon provides continuous Point-in-Time Restore (PITR) and instant copy-on-write branching.
- Restore by creating a new Neon branch at the target timestamp, verifying schema/row counts and `/audit/verify-chain`, then repointing `DATABASE_URL`.

### Application Rollback
1. **Backend:** Redeploy the previous container image tag / commit in Render (`autoDeploy: false` ensures controlled promotion).
2. **Frontend:** Promote the previous immutable deployment in Vercel / Cloudflare Pages.
3. **Database:** Prefer forward-compatible migrations; only run `alembic downgrade -1` after restoring/verifying a backup branch.

---

## 6. Post-Deploy Smoke Test Checklist

Run against the deployed HTTPS URLs once live:
1. `GET https://<backend>/api/health` → `200 OK`
2. `GET https://<backend>/api/health/database` → `200 OK` (`healthy`)
3. Register / login → refresh cookie is `Secure` + `HttpOnly`
4. Verify security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Strict-Transport-Security`)
5. Confirm `GET /api/docs` returns `404` in production
6. Create workspace → repo → agent → active contract → submit proposal → verify provenance → Phase 11 verify → Phase 12 policy → Phase 13 dry-run twin → Phase 14 drift → Phase 16 SoD approval → Phase 15 dry-run `SUCCEEDED` (`live` returns `403`) → Phase 17 `/audit/verify-chain` (`intact: true`)
7. Update GitHub App Webhook URL to `https://<backend>/api/v1/github/webhooks` and verify `X-Hub-Signature-256` delivery appears on `/app/github` tagged `untrusted input`.
8. Confirm cross-workspace access returns `403`.
