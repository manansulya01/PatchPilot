# Changelog

All notable changes to PatchPilot are documented here. Dates are UTC.

## 0.8.0 — 2026-12-24 (release candidate)

Final engineering and release-qualification cycle over the 0.6/0.7 work.
No schema changes in this cycle: migrations remain `0001`–`0016`.

### Verification workers

- Verification execution is fully separated from the API: durable queue with
  atomic lease claims, heartbeats, lease-expiry recovery, retry caps,
  idempotent completion, cancellation (`QUEUED` only), worker health endpoint,
  and a verification-only worker entrypoint. API queues by default (202).

### Security

- httpOnly cookie sessions (`SameSite=Strict`, `Secure` on HTTPS) with
  double-submit CSRF for browser clients; Bearer tokens remain supported for
  API clients. The SPA no longer uses `localStorage`.
- Shared database-backed rate limiting (per-user, per-IP, AI, webhook, job
  caps) with a fail-safe in-memory fallback that still limits.
- Per-user AI provider credentials (encrypted, owner-scoped, masked).
- Lockfile regeneration trust boundary: allowlisted argv, `--ignore-scripts`,
  offline by default, disposable copies, unexpected-change rejection,
  approval gate.

### Maintenance engine

- Unparseable manifest constraints now produce a deterministic
  `INVALID_CONSTRAINT` finding (found during pilot fixtures).

### Monitoring

- CI workflow-failure ingestion with bounded redacted logs, inferred
  classification/correlation, explicit evidence levels, and regression
  history. CI never mutates repositories.

### Validation and docs

- Final audit, pilot fixture run, security reassessment, deployment/backup/
  incident/upgrade guides, PostgreSQL and GitHub validation status.

### Known limitations

Live GitHub, newest PostgreSQL migrations, and Docker sandbox revalidation
remain BLOCKED in the validation environment; see `docs/RELEASE_READINESS.md`
and `docs/POSTGRESQL_FINAL_VALIDATION.md`.

## 0.5.0 — 2026-12-20 (release candidate)

External validation, production hardening, security, scalability, and
product-excellence pass over 0.4.0. No schema changes (migrations remain
`0001`–`0011`); safe to upgrade from 0.4.0 by redeploying — note the
behavior change below.

### Security (breaking behavior change)

- `/api/config`, `/api/config/test`, and `/api/analyze` now require Bearer
  authentication (were unauthenticated). The debug workspace requires
  sign-in.
- Registration rate limiting; request-body size cap
  (`PATCHPILOT_MAX_REQUEST_BODY_BYTES`, default 1 MiB → 413, including
  chunked bodies); notification webhook DNS-rebinding guard
  (resolve-and-reject non-public addresses).
- Verification refuses symlink-escaping copies and re-verifies stored patch
  SHA-256 before applying (tamper → BLOCKED); patch generation skips
  symlinked manifests and refuses oversized patches; scan/webhook job
  claims are atomic conditional updates.

### AI providers

- Provider presets/metadata (Ollama/OpenAI/Gemini/custom) in
  `GET /api/config`; classifications are metadata-only.
- Live-validated locally against Ollama (gated test suite); OpenAI/Gemini
  remain mocked pending authorized spend.

### Verification sandbox

- Docker argv hardening (ownership label, `nofile` ulimit, stop-timeout,
  tmpfs size cap, explicit mount mode); runs record `docker_version`.

### Testing & docs

- End-to-end lifecycle test (`tests/test_end_to_end.py`), sandbox hardening
  regressions (`tests/test_sandbox_hardening.py`), local benchmarks
  (`scripts/benchmark.py`, `docs/PERFORMANCE.md`).
- `docs/AUDIT_0_4_0.md`, `docs/FINAL_ARCHITECTURE_AUDIT.md`,
  `docs/PRODUCTION_READINESS.md`, `docs/KNOWN_LIMITATIONS.md`,
  `docs/THREAT_MODEL.md`, `docs/SECURITY.md`, `docs/SECURITY_REVIEW.md`,
  `docs/SECURITY_VALIDATION.md`, `docs/SCALABILITY.md`, `docs/OPERATIONS.md`,
  `docs/GITHUB_LIVE_VALIDATION.md`, `docs/AI_PROVIDERS.md`, updated
  `docs/RELEASE_REPORT.md`.
- Dedicated verification-worker entrypoint (`scripts/verification_worker.py`)
  with documented topologies; execution split tracked as follow-up.

### Known limitations

Live GitHub validation pending credentials; Docker daemon was unavailable
for re-validation this cycle (local backend exercised); lockfile
regeneration deferred; see `docs/RELEASE_REPORT.md`.

## 0.4.0 - 2026-12-09

Autonomous maintenance engine release on branch
`product/autonomous-maintenance-engine` (PR #5). Migrations 0001–0011.

### Platform foundation

- Centralized settings, Alembic migrations (SQLite default,
  PostgreSQL-compatible), standardized errors, auth hardening, audit
  retention, durable DB-backed scan worker with heartbeat/stale recovery,
  backup/recovery tooling.

### GitHub integration

- PAT, OAuth, and GitHub App (JWT + installation token) connections with
  encrypted token storage; repository sync/materialization into managed
  workspaces; secret-free git askpass (token via subprocess env only).
- Durable webhooks: signature verification, dedupe, claim/backoff retry
  worker, stale recovery, dead-letter; typed rate-limit (429) / timeout
  (504) / transport (502) handling; rename/transfer reconciliation by
  immutable GitHub repo ID.

### Maintenance lifecycle

- Repository → Scan → Finding → Investigation (deterministic evidence,
  comparison, evidence-bound AI explanations) → Repair Plan (deterministic
  strategy/blockers) → Candidate Patch (manifest bumps, SHA-256,
  `git apply --check`, patch-guard preflight, discard rollback) →
  Isolated Verification (allowlisted checks in disposable copy; Docker or
  labelled local-copy backend; baseline vs patched modes) → Human Approval
  → Pull Request (Git Data API, dry-run planning, evidence-first body,
  never auto-merged) → Pipeline status + continuous scheduled scans,
  health trends, notifications/webhook policies.

### Operations

- `/api/health`, `/api/ready` (DB + migration head), authenticated
  Prometheus `/api/metrics`, HSTS on HTTPS, request IDs, security headers.
- Hardened non-root Dockerfile, Docker Compose, Render blueprint,
  Dependabot, deployment/verification/GitHub docs.

### Validation

- Full local suite green in batches (see `docs/RELEASE_REPORT.md`).
- Docker image build + `/api/ready` + registration smoke passed.
- Live GitHub/AI/PostgreSQL-service validation still requires real
  credentials/services; tests use mocks and local fixtures where noted.
