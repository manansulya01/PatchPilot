# Backup and Restore

Validated procedure (also covered by `tests/test_backup_restore.py`, which
runs a real backup → destructive change → restore → login → data check).

## What to back up

1. **Database**: SQLite file (`PATCHPILOT_DB_PATH`) or PostgreSQL dump. It
   contains users (hashed passwords), encrypted GitHub/AI tokens, findings,
   investigations, plans, patches, approvals, PR records, notifications,
   CI failures, audit events.
2. **Encryption key**: `PATCHPILOT_TOKEN_ENCRYPTION_KEY` (or the dev key file
   `data/.patchpilot_key` if the env key is unset). Without it, encrypted
   tokens are unrecoverable.
3. **Optional**: managed GitHub workspaces under `data/github_workspaces`
   (re-materializable from GitHub), `.env` kept separately in a secret store.

## SQLite

```powershell
# Prefer a quiesced copy: stop workers briefly, then copy.
Copy-Item data\patchpilot.db backups\patchpilot-$(Get-Date -Format yyyyMMdd-HHmmss).db
```

Restore: stop the app/workers, replace the DB file, keep the same encryption
key, start, verify `GET /api/ready` and sign in.

## PostgreSQL

```powershell
pg_dump --format=custom --file=backup.dump $env:PATCHPILOT_DATABASE_URL
pg_restore --clean --if-exists --dbname=$env:PATCHPILOT_DATABASE_URL backup.dump
```

## Restore validation (done in tests)

- Copy DB → delete repository → restore → login works → repository visible.
- Migrations re-run on boot (idempotent to head).
- Do a rehearsal restore into a fresh deployment before relying on it.

## Key-loss warning

A backup **without** the encryption key protects passwords/findings but not
stored provider tokens. Back up DB and key together, in separate protected
locations.

## Retention

Keep daily backups for 7 days and weekly backups for 8 weeks (suggested);
prune with your storage policy. Audit data itself is prunable via
`POST /api/audit/prune` (admin) with `PATCHPILOT_AUDIT_RETENTION_DAYS`.
