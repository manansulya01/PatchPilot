# Changelog

All notable changes to PatchPilot are documented here. Dates are UTC.

## 0.4.0 — 2026-12-09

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
