# Backup and Recovery

## SQLite (default local)
- Database file: `data/patchpilot.db` (or `PATCHPILOT_DB_PATH`).
- **Backup**: copy the `.db` file while the service is stopped, or use `.backup`:
  ```bash
  sqlite3 data/patchpilot.db ".backup 'backups/patchpilot-YYYYMMDD.db'"
  ```
- **Recovery**: stop PatchPilot, replace the `.db` file with the backup, restart.
- Ensure `data/` and backups are stored securely (contain user emails/hashes and repo metadata).

## PostgreSQL
- Set `PATCHPILOT_DATABASE_URL` (or `DATABASE_URL`) to your Postgres connection string.
- **Backup**: use `pg_dump`:
  ```bash
  pg_dump "$PATCHPILOT_DATABASE_URL" -F c -f backups/patchpilot.dump
  ```
- **Recovery**:
  ```bash
  pg_restore --clean --if-exists -d "$PATCHPILOT_DATABASE_URL" backups/patchpilot.dump
  ```
  Or for plain SQL dumps, use `psql "$PATCHPILOT_DATABASE_URL" -f backups/patchpilot.sql`.

## Migrations
- PatchPilot runs Alembic migrations on startup (`alembic upgrade head`).
- For manual control:
  ```bash
  cd PatchPilot
  alembic upgrade head
  alembic downgrade -1  # if needed, with caution
  ```
- Existing SQLite DBs created via `create_all` are stamped to current head on first init to preserve compatibility (no data loss). Always back up before upgrades.

## Retention
- Configure audit retention with `PATCHPILOT_AUDIT_RETENTION_DAYS` (default 90). Prune via `POST /api/audit/prune` (admin) or schedule externally.

## Notes
- Never commit database files or backups. Keep credentials out of version control.
- After restore, verify `alembic_version` matches expected head and run a health check (`GET /api/health`).
