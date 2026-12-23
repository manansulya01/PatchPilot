# Deployment

PatchPilot ships as a single FastAPI service (scan/webhook workers run
in-process by default) with SQLite by default or PostgreSQL via
`PATCHPILOT_DATABASE_URL`.

## Docker (recommended)

```bash
docker build -t patchpilot:latest .
docker run --rm -p 8000:8000 \
  -v patchpilot-data:/app/data \
  -e PATCHPILOT_ENV=production \
  -e PATCHPILOT_TOKEN_ENCRYPTION_KEY=<fernet-or-secret-material> \
  patchpilot:latest
```

The image runs as the non-root `patchpilot` user, copies only runtime files,
and health-checks `GET /api/ready` (database + migration head).

## Docker Compose

```bash
cp .env.example .env   # fill secrets; never commit .env
docker compose up -d --build
docker compose logs -f patchpilot
```

Compose persists `/app/data` in the `patchpilot-data` volume, disables
registration/runtime config/live inference by default, and applies
`no-new-privileges`. Put TLS in front with your reverse proxy; HSTS is sent
automatically on HTTPS requests.

## Render

`render.yaml` defines a Docker web service using `/api/health`. Secret env
vars (`PATCHPILOT_TOKEN_ENCRYPTION_KEY`, GitHub credentials) are prompted by
Render (`sync: false`) and must never be committed.

## Configuration

See `.env.example` for the full variable list. Production notes:

- Set `PATCHPILOT_TOKEN_ENCRYPTION_KEY` before connecting GitHub accounts;
  rotating it makes stored GitHub tokens undecryptable.
- `PATCHPILOT_ALLOW_REGISTRATION=false` after creating the first admin
  (or use `PATCHPILOT_BOOTSTRAP_ADMIN_*`).
- Database migrations run automatically at startup (`init_db` upgrades to
  head; legacy `create_all` databases are stamped then upgraded).

## Verification backends in containers

The Docker verification backend launches sibling containers and therefore
needs Docker API access from the PatchPilot container. Mounting the host
Docker socket into the app container is a significant security tradeoff and
is **not** done by the provided Dockerfile/Compose setup. In containers,
leave `PATCHPILOT_VERIFICATION_BACKEND=auto` (runs will be recorded as
`BLOCKED` without a backend) or run verification on a host-based deployment.
`PATCHPILOT_ALLOW_LOCAL_VERIFICATION=true` executes repository tests on the
app host in a disposable copy and should only be used for trusted
repositories in development.

## Data and backups

State lives in the SQLite file at `PATCHPILOT_DB_PATH` (or PostgreSQL) plus
managed GitHub workspaces under `data/github_workspaces`. Back up the data
volume/database together with the encryption key; see
`docs/BACKUP_RECOVERY.md`.
