# Production Deployment

Supported topologies and honest guarantees. PatchPilot is **not** HA as shipped
(no replication/failover has been implemented or tested); single-node with
restart recovery is the supported production shape.

## Topology (recommended)

```
TLS reverse proxy
   └── PatchPilot web (uvicorn app:app)          # API + UI
   └── PatchPilot workers (scripts/verification_worker.py)  # verification
   └── optional scan/webhook workers in the app or separate processes
        └── SQLite file (single node) or PostgreSQL (multi-process)
        └── Docker daemon available to the verification host (for Docker backend)
```

## Steps

1. **Secrets**: set `PATCHPILOT_TOKEN_ENCRYPTION_KEY`, `PATCHPILOT_GITHUB_*`
   (optional), `PATCHPILOT_WEBHOOK_SECRET` (if GitHub), and TLS at the proxy.
2. **Database**: SQLite path on a persistent volume, or
   `PATCHPILOT_DATABASE_URL=postgresql+psycopg://...`.
3. **Bootstrap admin**: `PATCHPILOT_BOOTSTRAP_ADMIN_EMAIL/PASSWORD`, start,
   register the admin, then set `PATCHPILOT_ALLOW_REGISTRATION=false`.
4. **Workers**: run the verification worker process; keep
   `PATCHPILOT_DISABLE_SCAN_WORKER` / `PATCHPILOT_DISABLE_WEBHOOK_WORKER` off in
   the app unless you run them separately.
5. **Verify**: `GET /api/health`, `GET /api/ready` (DB + migration head),
   authenticated `GET /api/metrics`, `GET /api/workers/verification/health`.
6. **Compose**: `docker compose up -d --build` (see `docker-compose.yml`).
   The Docker verification backend needs daemon access on the worker host; the
   app container deliberately does not get the socket.

## Environment groups

See `.env.example`. Critical: encryption key, DB URL/path, registration policy,
runtime-config/live-inference policy, verification backend + local opt-in,
worker poll/lease settings, rate-limit backend.

## Recovery matrix (validated behaviors)

| Event | Behavior |
|---|---|
| App crash | Restart; interrupted RUNNING scans requeue (attempt-bounded); webhook deliveries recover via retry worker |
| Worker crash | Verification lease expires → requeued → completed by another worker (tested) |
| DB interruption | Requests fail with typed errors; worker loop logs and continues (tested) |
| Container restart | Data volume persists; migrations run on boot |
| Interrupted migration | Alembic retries upgrade on next boot; restore backup if schema is inconsistent |
| Expired credentials | GitHub token expiry → reconnect; AI connection → re-save |
| Queue interruption | QUEUED rows are durable; workers resume |

## Operations docs

- Backups: `docs/BACKUP_AND_RESTORE.md`
- Incidents: `docs/INCIDENT_RESPONSE.md`
- Upgrades: `docs/UPGRADE_AND_ROLLBACK.md`
- Day-2 operations: `docs/OPERATIONS.md`
