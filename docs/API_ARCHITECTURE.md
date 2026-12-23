# AegisCI — API Architecture

## Base Conventions

- **Framework:** FastAPI (Python 3.12+)
- **Health Endpoints:** Unversioned under `/api`
- **Versioned API:** `/api/v1/`
- **Request Correlation:** `RequestContextMiddleware` attaches/propagates `X-Request-ID` and `X-Response-Time-Ms` headers and emits structured JSON logs.
- **CORS:** Configured via comma-separated `CORS_ORIGINS` environment variable (wildcard `*` rejected in `staging`/`production`).
- **OpenAPI Docs:** Available at `/api/docs` and `/api/redoc` outside `production`.

## Implemented Endpoints (Phase 3 Foundation)

| Method | Path | Purpose | Status Codes |
| --- | --- | --- | --- |
| `GET` | `/api/health` | Application liveness check | `200` |
| `GET` | `/api/health/database` | Live `SELECT 1` check against Neon PostgreSQL | `200` (healthy), `503` (unconfigured/unhealthy) |
| `GET` | `/api/v1/status` | Foundation module readiness & DB configuration status | `200` |

## Response & Error Envelopes

Success (`/api/v1/*`):
```json
{
  "success": true,
  "data": {},
  "meta": {
    "request_id": "uuid",
    "timestamp": "2026-12-21T00:00:00Z",
    "version": "v1"
  }
}
```

Error (all `HTTPException`, `RequestValidationError`, and unhandled exceptions):
```json
{
  "success": false,
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Request validation failed.",
    "details": []
  },
  "meta": {
    "request_id": "uuid",
    "timestamp": "2026-12-21T00:00:00Z",
    "version": "v1"
  }
}
```

Internal stack traces and database credentials are never returned to clients.

## Authorization Design

- `app.api.deps.get_current_principal` fails closed (`401`) until JWT/OAuth authentication is wired in Phase 4.
- `app.api.deps.get_authorized_workspace_member` validates `X-Workspace-Id` against `workspace_members` in PostgreSQL before binding transaction-local RLS context.
