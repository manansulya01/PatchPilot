# PatchPilot API (Milestone 4)

Base URL: `http://localhost:8000` (dev). OpenAPI: `/api/openapi.json`, Swagger UI: `/api/docs`, ReDoc: `/api/redoc`.

## Authentication
Bearer token in `Authorization: Bearer <token>` header.

- `POST /api/auth/register` — create user (first user becomes admin; secure bootstrap supported via env vars). Returns `{user, token, expires_at}`.
- `POST /api/auth/login` — login, returns token. Rate limited.
- `POST /api/auth/logout` — revoke current token.
- `POST /api/auth/logout-all` — revoke all user sessions.
- `GET /api/auth/me` — current user.

## Repositories / Scans / Findings
All require authentication; scoped to repository owner.

- `GET /api/dashboard` — summary.
- `GET/POST /api/repositories`
- `GET/DELETE /api/repositories/{repo_id}`
- `POST /api/repositories/{repo_id}/scans` — enqueue scan (durable DB queue; worker processes async, or inline in test mode).
- `GET /api/repositories/{repo_id}/scans`
- `GET /api/scans/{scan_id}`
- `GET /api/repositories/{repo_id}/findings`
- `GET /api/repositories/{repo_id}/findings/{finding_key}`

## Audit (admin sees all, users see own)
- `GET /api/audit?action=&resource_type=&limit=&offset=`
- `POST /api/audit/prune` (admin) — delete audit events older than retention.

## Errors
Consistent schema:
```json
{
  "error": {"code": "validation_error|unauthorized|forbidden|not_found|rate_limited|...", "message": "...", "details": ..., "request_id": "..."},
  "detail": "..." 
}
```

## Config (env)
- `PATCHPILOT_DATABASE_URL` / `DATABASE_URL` — Postgres or sqlite URL
- `PATCHPILOT_DB_PATH` — sqlite path default `data/patchpilot.db`
- `PATCHPILOT_SESSION_TTL_HOURS` — default 168
- `PATCHPILOT_LOGIN_RATE_MAX_ATTEMPTS`, `PATCHPILOT_LOGIN_RATE_WINDOW_SECONDS`
- `PATCHPILOT_AUDIT_RETENTION_DAYS` — default 90
- `PATCHPILOT_ALLOW_REGISTRATION` — default true
- `PATCHPILOT_BOOTSTRAP_ADMIN_EMAIL`, `PATCHPILOT_BOOTSTRAP_ADMIN_PASSWORD` — secure first-admin bootstrap
- `PATCHPILOT_SCAN_INLINE` — run scans synchronously (tests)
- `PATCHPILOT_SCAN_POLL_SECONDS`, `PATCHPILOT_SCAN_STALE_MINUTES`
- `PATCHPILOT_CORS_ORIGINS` — comma-separated
