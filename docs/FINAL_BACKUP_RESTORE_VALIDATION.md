# Final Backup & Restore Validation (0.8)

## Executed evidence (2026-12-24)

`tests/test_backup_restore.py::test_sqlite_backup_and_restore` → **1 passed**.
Procedure actually exercised:

1. Initialize DB and register a user with a repository.
2. Copy the SQLite file (backup).
3. Delete the repository (destructive change).
4. Restore the backup file and reinitialize the engine.
5. Login with the same credentials succeeds.
6. The deleted repository is visible again.

## What this proves

- A file-level SQLite backup is restorable and preserves users and data.
- Restored DBs migrate/initialize cleanly.

## What this does NOT prove

- PostgreSQL dump/restore (procedure documented; not run this cycle).
- Concurrent-write consistency during backup (use a quiesced copy or the
  PostgreSQL dump for live systems).
- Recovery of encrypted GitHub/AI tokens **without** the encryption key
  (impossible by design; key must be backed up too).

## Required operator practice

Back up the database **and** `PATCHPILOT_TOKEN_ENCRYPTION_KEY` (or the dev key
file if used), stored separately with restricted access. Rehearse a restore
into a fresh deployment before relying on it. Procedures:
`docs/BACKUP_AND_RESTORE.md`.
