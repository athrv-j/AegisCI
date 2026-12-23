# AegisCI — Neon PostgreSQL Setup Guide

## 1. Create a Neon Project

1. Sign in to [Neon](https://neon.tech) and create a project (e.g., `aegisci`).
2. Create a database (e.g., `aegisci`) and optionally a separate branch for testing (`aegisci_test`).
3. Copy both connection strings from the Neon dashboard:
   - **Pooled connection** (contains `-pooler` in hostname) → `DATABASE_URL`
   - **Direct connection** (no `-pooler` in hostname) → `DIRECT_DATABASE_URL`

## 2. Configure `backend/.env`

```powershell
Copy-Item E:\AgeisCI\backend\.env.example E:\AgeisCI\backend\.env
```

Fill in:
- `DATABASE_URL` — Neon pooled connection string (`?sslmode=require`)
- `DIRECT_DATABASE_URL` — Neon direct connection string (`?sslmode=require`)
- `TEST_DATABASE_URL` — Optional test branch URL
- `JWT_SECRET_KEY` — Generate with:
  ```powershell
  python -c "import secrets; print(secrets.token_urlsafe(48))"
  ```

Never commit `backend/.env`. Root `.gitignore` ignores all `.env` files except `.env.example`.

## 3. Install Dependencies

```powershell
cd E:\AgeisCI\backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## 4. Run Initial Migration

```powershell
cd E:\AgeisCI\backend
.\.venv\Scripts\alembic.exe upgrade head
```

Alembic automatically prefers `DIRECT_DATABASE_URL` for safe DDL execution. To inspect generated SQL without connecting:

```powershell
.\.venv\Scripts\alembic.exe upgrade head --sql
```

## 5. Start the API & Verify Neon Connectivity

```powershell
cd E:\AgeisCI\backend
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```

Verify:
- `GET http://localhost:8000/api/health` → `200 OK`
- `GET http://localhost:8000/api/health/database` → `200 OK` (`"status": "healthy"`) when Neon is connected (`503` if unconfigured/unreachable)
- `GET http://localhost:8000/api/v1/status` → `200 OK`
