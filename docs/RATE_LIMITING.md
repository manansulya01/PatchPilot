# Rate Limiting

## Backends (`PATCHPILOT_RATE_LIMIT_BACKEND=auto|database|memory`)

- **database** (default via `auto`): atomic fixed-window counters in the
  application DB (`rate_limit_counters`), shared by every process and worker
  of a deployment (SQLite or PostgreSQL; `INSERT … ON CONFLICT DO UPDATE`
  increments). Use this whenever more than one process serves traffic.
- **memory**: per-process limiter for local development/tests. It does not
  coordinate across workers.
- **Fail-safe, not fail-open:** if the database backend raises, enforcement
  falls back to the in-memory limiter for that call (still limited, logged).
  Limits are never silently disabled when the shared backend is unavailable.

Old windows are prunable (`core.rate_limit.prune_counters`), and test resets
clear both memory and DB state.

## Enforced limits (defaults, all env-tunable)

| Surface | Key | Default |
|---|---|---|
| Login | `ip:email` | 10 / 5 min (`PATCHPILOT_LOGIN_RATE_*`) |
| Registration | `ip` | 10 / 5 min (`PATCHPILOT_REGISTER_RATE_*`) |
| Live AI analysis | `user` | 30 / min (`PATCHPILOT_AI_RATE_LIMIT_PER_MINUTE`) |
| AI explanation | `user` | 30 / min (same switch) |
| Connection test | `user` | 10 / min (fixed) |
| GitHub webhooks | `ip` | 600 / min (`PATCHPILOT_WEBHOOK_RATE_LIMIT_PER_MINUTE`) |
| Active scans | `repository` | 3 queued/running (`PATCHPILOT_MAX_ACTIVE_SCANS_PER_REPOSITORY`) |
| Active verifications | `candidate patch` | 5 queued/running (`PATCHPILOT_MAX_ACTIVE_VERIFICATIONS_PER_PATCH`) |

Responses are `429` with retry guidance ("Retry after approximately N
seconds") derived from the window end; audit events record denials for auth
endpoints.

## Deployment notes

- Single process (SQLite): `database` backend works and is correct; `memory`
  is acceptable for pure local development.
- Multiple web/worker processes: keep `database` (shared counters) or front
  with a proxy limiter. Never set `memory` for shared deployments.
- PostgreSQL recommended for high concurrency (row-level upserts, no SQLite
  writer serialization).
- Redis is intentionally not introduced: the DB-backed limiter satisfies
  shared enforcement without a new infrastructure dependency. Re-evaluate
  only if measured contention at the DB justifies it.

## Tests

`tests/test_rate_limiting.py`: DB and memory enforcement, fallback on backend
failure (still limited), window rollover, concurrent increments (exactly N
allowed across 10 threads), active scan/verification caps (429), webhook
limit, and per-user AI analysis limit with retry guidance.
