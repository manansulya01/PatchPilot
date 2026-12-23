# Final Deployment Guide (0.8)

Single-node production deployment (no HA claim). Docker/compose details in
`docs/DEPLOYMENT.md`; day-2 operations in `docs/OPERATIONS.md`.

## Install

```bash
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt        # Windows
docker compose up -d --build                          # or containers
```

## Configure (minimum)

```env
PATCHPILOT_ENV=production
PATCHPILOT_TOKEN_ENCRYPTION_KEY=<secret>       # required before GitHub/AI tokens
PATCHPILOT_DB_PATH=data/patchpilot.db          # or PATCHPILOT_DATABASE_URL
PATCHPILOT_ALLOW_REGISTRATION=true             # until the first admin exists
PATCHPILOT_BOOTSTRAP_ADMIN_EMAIL=admin@example.com
PATCHPILOT_BOOTSTRAP_ADMIN_PASSWORD=<strong>
```

Optional: GitHub App/OAuth/PAT, AI provider (per user), webhook secret,
verification backend.

## Bootstrap

1. Start the app and the verification worker
   (`.venv/Scripts/python scripts/verification_worker.py`).
2. Register the bootstrap admin (must match the configured email/password).
3. Set `PATCHPILOT_ALLOW_REGISTRATION=false` and restart.
4. Create additional users via registration window or DB/admin procedure.

## Migrate

Automatic on startup (`init_db` → Alembic head). Verify:
`GET /api/ready` → `checks.migrations.current == head`.

## Health

- `GET /api/health` (liveness)
- `GET /api/ready` (DB + migration head)
- `GET /api/metrics` (authenticated)
- `GET /api/workers/verification/health` (authenticated)

## Workers

The web process runs scan/webhook workers by default; set
`PATCHPILOT_DISABLE_SCAN_WORKER=true` / `PATCHPILOT_DISABLE_WEBHOOK_WORKER=true`
when running them separately. Verification runs in the dedicated worker
process; without it, runs stay QUEUED (never falsely PASSED).

## Upgrade / rollback

`docs/UPGRADE_AND_ROLLBACK.md` (back up DB + key first; rollback = previous
image + pre-upgrade backup).

## Recover

`docs/BACKUP_AND_RESTORE.md`, `docs/INCIDENT_RESPONSE.md`.
