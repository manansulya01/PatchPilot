# Upgrade Guide (0.8)

From any 0.4/0.5 deployment to 0.8.0 on the same branch lineage.

## Before upgrading

1. Back up the database **and** `PATCHPILOT_TOKEN_ENCRYPTION_KEY` (see
   `docs/BACKUP_AND_RESTORE.md`). Without the key, stored GitHub/AI tokens
   cannot be decrypted after restore.
2. Read `CHANGELOG.md` (0.5.0 auth change; 0.6–0.8 features).
3. Stop new traffic; let in-flight scans finish or accept recovery
   (interrupted scans requeue; verification leases recover).

## Steps

1. Deploy the new commit/image.
2. Start; `init_db` migrates to head automatically.
3. Verify `GET /api/ready` (`migrations.current == head`) and `GET /api/health`.
4. Start the verification worker process
   (`python scripts/verification_worker.py`) if not already running.
5. Sign in in the browser (cookie flow). API clients may keep Bearer tokens.
6. Re-check AI settings per user (`GET /api/ai/connections`).
7. Run a smoke scan and one verification.
8. Re-enable traffic.

## Compatibility

- Migrations are additive through `0016_ci_failures`; no data-destructive steps.
- Existing Bearer tokens remain valid until expiry.
- Browser `localStorage` tokens are ignored by the new SPA; sign-in refreshes them.

## Rollback

Redeploy the previous version and restore the pre-upgrade backup if the DB was already migrated. Keep the same encryption key. Details:
`docs/UPGRADE_AND_ROLLBACK.md`.
