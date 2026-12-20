# Operations Guide

## Supported topologies

### A. Single host, web process + in-process workers (default)

`uvicorn app:app` runs the API plus scan/webhook worker threads. Best for
local/small-team use. Verification uses the Docker backend when a daemon is
reachable from the host, else the labelled local-copy backend only when
`PATCHPILOT_ALLOW_LOCAL_VERIFICATION=true` (trusted repos only).

### B. Docker Compose (app container)

`docker compose up -d --build` — persistent `/app/data` volume, non-root
user, `/api/ready` healthcheck. The Docker verification backend needs Docker
API access from the app host; the shipped compose file deliberately does
**not** mount the host socket. In this topology verification runs are
recorded `BLOCKED` unless you run topology C.

### C. Host web process + dedicated worker container/process

Run the web process on the host (or a VM) with Docker available, and
optionally `python scripts/verification_worker.py` in a second process for
background jobs. Trust boundary: the worker process holds DB credentials and
the encryption key; verification containers themselves never receive either
(scrubbed env, network-none, no socket mounts). This is the recommended
production topology when Docker verification is required.

### D. Render / managed container

`render.yaml` blueprint; single web service; verification recorded BLOCKED
without a backend. Suitable for evaluation/demo, not for PR automation with
verification gates.

## Lifecycle & health

- Liveness: `GET /api/health` (process up).
- Readiness: `GET /api/ready` (DB reachable + Alembic at head; 503 otherwise).
- Metrics: `GET /api/metrics` (authenticated, owner-scoped Prometheus text).
- Startup: migrations run automatically (`init_db` → Alembic head; legacy
  create_all DBs stamped then upgraded). Interrupted RUNNING scans are
  requeued (bounded by `max_attempts`); webhook deliveries recover via the
  retry worker.
- Shutdown: workers stop via `stop_*` on app shutdown; verification
  containers are `--rm` and killed on timeout.

## Configuration validation at boot

- `PATCHPILOT_TOKEN_ENCRYPTION_KEY` must be set in production (else a dev
  key file is generated under `data/` — never acceptable for shared deploys).
- `PATCHPILOT_ALLOW_REGISTRATION=false` after bootstrap; seed admin via
  `PATCHPILOT_BOOTSTRAP_ADMIN_*`.
- TLS terminates at your reverse proxy; HSTS is emitted on HTTPS /
  `X-Forwarded-Proto: https`. Trust proxy headers only from your own proxy.

## Backup / restore / upgrade / rollback

See `docs/BACKUP_RECOVERY.md`. Upgrade = redeploy new image/binary; Alembic
migrates forward on boot. Rollback = redeploy previous version **and**
restore the pre-upgrade DB backup (migrations are forward-only in practice;
downgrade paths exist but are not the supported rollback procedure).
Always back up DB **and** encryption key together.

## Troubleshooting quick hits

- Verification `BLOCKED`: check backend env (`PATCHPILOT_VERIFICATION_BACKEND`),
  Docker daemon reachability, or the explicit local-backend opt-in.
- Readiness 503: check `checks.migrations` drift and DB connectivity.
- Webhook deliveries stuck: inspect `github.webhook.*` audit events; the
  retry worker claims due deliveries with exponential backoff → dead-letter.
- Rate-limit 429s: tune `PATCHPILOT_LOGIN_RATE_*` / `PATCHPILOT_REGISTER_*`
  for your deployment size (per-process semantics).
