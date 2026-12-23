# AegisCI — Database Architecture (Neon PostgreSQL)

## Overview

AegisCI uses **Neon PostgreSQL** exclusively via **SQLAlchemy 2.x**, **psycopg 3**, and **Alembic**. SQLite is explicitly rejected at configuration validation time.

## Connection Strategy

- **Application Runtime (`DATABASE_URL`):** Neon pooled connection string (`-pooler` hostname) with `sslmode=require`, `pool_pre_ping=True`, configurable `QueuePool` (`DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT`, `DB_POOL_RECYCLE`), or optional `NullPool` (`DB_USE_NULL_POOL=true`).
- **Migrations (`DIRECT_DATABASE_URL`):** Neon direct (unpooled) connection string preferred by Alembic `migrations/env.py` for reliable DDL execution and transaction behavior.
- **Test Database (`TEST_DATABASE_URL`):** Optional separate Neon branch/database used when `APP_ENV=test`.

## Schema Conventions

- **Primary Keys:** PostgreSQL `UUID` (`id`).
- **Timestamps:** Timezone-aware `created_at` and `updated_at` (`server_default=now()`).
- **Constraint Naming:** Deterministic Alembic naming convention in `app/database/base.py`.
- **Multi-Tenant Ownership:** Every workspace-scoped table includes a non-null, indexed `workspace_id` foreign key referencing `workspaces.id` (`ON DELETE CASCADE`).

## Tables (14 Total — Migration `0001_initial_schema`)

### Identity & Tenancy
1. `users` — User accounts, email uniqueness, verification state, optional password hash.
2. `workspaces` — Tenant boundaries (`slug`, active flag, creator FK).
3. `workspace_members` — Membership join table with `workspace_role` enum (`owner`, `admin`, `reviewer`, `member`, `viewer`).

### Governance
4. `agents` — Registered autonomous coding/tool agents per workspace.
5. `repositories` — Connected Git repositories per workspace.
6. `intent_contracts` — Versioned intent contracts (`code`, `status`, `max_drift_score`).
7. `contract_versions` — Immutable contract snapshots (`allowed_paths`, `forbidden_paths`, `allowed_tools`, `scope_constraints`, `content_sha256`, signer metadata).
8. `policy_rules` — Deterministic policy expressions (`policy_action`, `policy_severity`, `priority`, `is_enabled`).

### Runtime Security & Audit
9. `action_proposals` — Proposed agent mutations awaiting or completing verification.
10. `provenance_records` — Source lineage and trust classification (`is_trusted`, `source_type`).
11. `security_decisions` — Resolved verdicts (`allow`, `deny`, `escalate`), `drift_score`, `latency_ms`, structured check results.
12. `approval_requests` — Human-in-the-loop escalation workflows.
13. `audit_receipts` — Hash-chained audit envelopes (`receipt_hash`, `previous_receipt_hash`, `signature`).
14. `integration_connections` — External provider installations (GitHub, GitLab, Slack, webhooks) storing secret references rather than plaintext secrets.

## Multi-Tenant Isolation & Row Level Security (RLS)

All 12 workspace-scoped tables enable PostgreSQL Row Level Security in `0001_initial_schema.py`:

```sql
USING (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid)
```

At runtime, `app.core.security.require_workspace_membership()` verifies active membership in `workspace_members` and binds the transaction-local tenant variable with `set_config('app.current_workspace_id', :wid, true)` so pooled connections never leak tenant context across requests.
