-- AegisCI Phase 21: Provision dedicated least-privilege NOBYPASSRLS runtime role on Neon PostgreSQL.
-- Run this as the Neon owner/migration role via DIRECT_DATABASE_URL (never commit the password).
-- Replace <STRONG_RUNTIME_PASSWORD> with a generated secret before executing.

DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'aegisci_runtime') THEN
    CREATE ROLE aegisci_runtime
      WITH LOGIN
      PASSWORD '<STRONG_RUNTIME_PASSWORD>'
      NOSUPERUSER
      NOCREATEDB
      NOCREATEROLE
      NOREPLICATION
      NOBYPASSRLS;
  ELSE
    ALTER ROLE aegisci_runtime
      WITH LOGIN
      NOSUPERUSER
      NOCREATEDB
      NOCREATEROLE
      NOREPLICATION
      NOBYPASSRLS;
  END IF;
END
$$;

GRANT USAGE ON SCHEMA public TO aegisci_runtime;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO aegisci_runtime;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO aegisci_runtime;

-- Allow the pre-auth lookup helpers. Migration 0014 grants these only if the role already
-- existed, so grant them here too for a role created after the migrations.
DO $$
DECLARE
  helper text;
BEGIN
  FOREACH helper IN ARRAY ARRAY[
    'public.lookup_agent_by_api_key_hash(text)',
    'public.lookup_github_installation_by_id(text)',
    'public.webhook_delivery_exists(text)'
  ] LOOP
    IF to_regprocedure(helper) IS NOT NULL THEN
      EXECUTE format('GRANT EXECUTE ON FUNCTION %s TO aegisci_runtime', helper);
    END IF;
  END LOOP;
END
$$;

-- Prevent runtime role from modifying Alembic migration tracking or altering schema DDL
REVOKE INSERT, UPDATE, DELETE ON TABLE alembic_version FROM aegisci_runtime;
REVOKE CREATE ON SCHEMA public FROM aegisci_runtime;

-- Enforce append-only guard at the role level on immutable audit receipts & event logs
REVOKE UPDATE, DELETE ON TABLE audit_receipts FROM aegisci_runtime;
REVOKE UPDATE, DELETE ON TABLE policy_rule_audit_logs FROM aegisci_runtime;
REVOKE UPDATE, DELETE ON TABLE execution_events FROM aegisci_runtime;
REVOKE UPDATE, DELETE ON TABLE approval_events FROM aegisci_runtime;

-- Ensure future tables created by the migration role inherit least-privilege DML
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO aegisci_runtime;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO aegisci_runtime;
