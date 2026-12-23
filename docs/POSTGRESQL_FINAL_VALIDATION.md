# PostgreSQL Final Validation (0.8)

- **PostgreSQL version:** 16 (alpine) in live runs; generic PG dialect for static checks.
- **Migration state validated live:** through `0011_notifications` (prior cycles, 4 tests passed: fresh install, full chain, CRUD).
- **Migration 0012–0016 live:** **BLOCKED** this cycle — the Docker daemon is unavailable in the environment. No pass is claimed.
- **SQLite chain:** `0001`→`0016` upgrade + downgrade PASSED (`tests/test_migrations.py`).
- **Static PostgreSQL evidence (0.7):** all 22 tables / 111 DDL statements compile for the PG dialect (53 timestamptz, 49 JSON, 25 FKs, 8 unique constraints); `ON CONFLICT DO UPDATE` for rate limits compiles against the composite PK.

## Commands executed (this cycle)

```powershell
docker info --format "{{.ServerVersion}}"   # failed: daemon not running
.\.venv\Scripts\python.exe -m pytest tests/test_migrations.py -q   # 3 passed, 1 skipped (PG skipped w/o URL)
```

## Procedure (run when Docker is available)

```powershell
docker run -d --name patchpilot-pg -e POSTGRES_PASSWORD=test -e POSTGRES_USER=test -e POSTGRES_DB=patchpilot -p 55438:5432 postgres:16-alpine
# wait for: docker exec patchpilot-pg pg_isready -U test
$env:PATCHPILOT_TEST_DATABASE_URL = "postgresql+psycopg://test:test@127.0.0.1:55438/patchpilot"
.\.venv\Scripts\python.exe -m pytest tests/test_migrations.py::test_postgres_init_and_migrations -q
docker rm -f patchpilot-pg
```

The test drops/recreates `public`, runs `init_db` (full chain to head), and performs CRUD (user/repo/scan/complete). The same URL can be reused to exercise AI connection ownership, webhook dedupe, CI ingestion, worker leases, and rate-limit counters via the normal suites (`PATCHPILOT_DATABASE_URL`).

## Differences to verify in the live run

- `ON CONFLICT` on the composite rate-limit PK under concurrency.
- `FOR UPDATE SKIP LOCKED` job claiming (PostgreSQL path) with two workers.
- Timestamptz round-trips vs SQLite naive datetimes (`_as_utc` normalization).
- JSON column behavior (generic JSON, not JSONB).
- Inline unique constraint (0016) creation.

## Recovery behavior

Interrupted migration: rerun `init_db` (Alembic resumes) or restore a backup per `docs/BACKUP_AND_RESTORE.md`. No destructive command is run here.
