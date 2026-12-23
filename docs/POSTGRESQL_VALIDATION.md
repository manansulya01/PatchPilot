# PostgreSQL Validation

## Status

| Check | Status | Evidence |
|---|---|---|
| Fresh install + full Alembic chain through `0011_notifications` on real PostgreSQL | **LIVE-VALIDATED** (0.4/0.5 cycles) | `postgres:16-alpine` container, `tests/test_migrations.py::test_postgres_init_and_migrations` → passed (init + CRUD) |
| Migrations `0012`–`0016` on real PostgreSQL | **BLOCKED** | Docker daemon unavailable in this session; cannot start a disposable PostgreSQL instance |
| Schema metadata → PostgreSQL DDL compilation | **TESTED (static)** | All 22 tables + 111 DDL statements compile for the PostgreSQL dialect: 53 `TIMESTAMP WITH TIME ZONE`, 49 `JSON`, 25 foreign keys, 8 unique constraints |
| PostgreSQL `ON CONFLICT DO UPDATE` for shared rate limits | **TESTED (static)** | Statement compiles against the composite primary key (`key`, `window_start`) with `ON CONFLICT ... DO UPDATE` |
| Upgrade/downgrade on SQLite | **TESTED** | Full `0001`→`0016` upgrade + downgrade in `tests/test_migrations.py` |

No live PostgreSQL result is claimed for `0012`–`0016` until the blocked run executes.

## Migration review for PostgreSQL (0012–0016)

- `0012_verification_workers`: `add_column` (String/DateTime(tz)/Integer with server defaults) + `create_index` — standard PG DDL.
- `0013_ai_connections`, `0014_rate_limits`, `0015_lockfile_regenerations`: `create_table` with FKs/indexes; no ALTER-constraint operations.
- `0016_ci_failures`: unique constraint declared **inline** in `create_table` (the SQLite ALTER-constraint limitation found earlier does not apply, and inline is valid on PG).
- Generic `sa.JSON` (not `JSONB`) keeps SQLite/PG behavior aligned; `DateTime(timezone=True)` → `timestamptz`.

## Behavioral differences considered

- **SQLite** cannot ALTER constraints (fixed by inline declarations); it serializes writers (job claims use conditional UPDATE + rowcount, still correct).
- **PostgreSQL** uses the `FOR UPDATE SKIP LOCKED` claim path and row-level upserts for rate limits; `ON CONFLICT` targets the composite PK.
- Datetime comparisons normalize naive SQLite values (`_as_utc`) everywhere.

## Procedure to unblock (requires Docker daemon)

```powershell
docker run -d --name patchpilot-pg -e POSTGRES_PASSWORD=test -e POSTGRES_USER=test -e POSTGRES_DB=patchpilot -p 55438:5432 postgres:16-alpine
# wait until pg_isready -U test succeeds
$env:PATCHPILOT_TEST_DATABASE_URL = "postgresql+psycopg://test:test@127.0.0.1:55438/patchpilot"
.\.venv\Scripts\python.exe -m pytest tests/test_migrations.py::test_postgres_init_and_migrations -q
docker rm -f patchpilot-pg
```

The test drops/recreates the `public` schema, runs `init_db` (full chain), and performs basic CRUD, so it validates a fresh installation through the latest head.
