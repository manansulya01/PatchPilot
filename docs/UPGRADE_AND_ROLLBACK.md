# Upgrade and Rollback

## Supported model

Single-node, forward migrations. `init_db` upgrades to Alembic head on boot
and stamps legacy `create_all` databases first.

## Upgrade procedure

1. Back up the DB **and** the encryption key (`docs/BACKUP_AND_RESTORE.md`).
2. Read `CHANGELOG.md` for behavior changes (e.g., 0.5.0 made
   `/api/config*` and `/api/analyze` require authentication; 0.7 switched the
   SPA to httpOnly cookie sessions).
3. Drain work: stop new traffic; let running scans/verifications finish or
   note they will be recovered (leases/requeues handle interruption).
4. Deploy the new image/commit.
5. Start; verify `GET /api/ready` reports `migrations.current == head`.
6. Sign in (cookie flow) and run a smoke scan + `GET /api/metrics`.
7. Re-enable traffic.

## Rollback

- Redeploy the previous commit/image.
- If the new version already migrated the DB forward, restore the pre-upgrade
  backup (Alembic downgrade paths exist but are not the supported rollback).
- Keep the same encryption key across rollback, or stored tokens will not
  decrypt.
- Verify `/api/ready` and one login after rollback.

## Migrations in the 0.7 cycle

No schema changes were introduced by the auth-transport milestone (sessions
already existed). The chain remains `0001`–`0016` plus any later 0.7
migrations recorded in the changelog. PostgreSQL revalidation status is in
`docs/POSTGRESQL_VALIDATION.md`.

## Compatibility notes

- Bearer-token API clients keep working after the cookie migration.
- Browser users re-authenticate once (legacy localStorage token is discarded).
