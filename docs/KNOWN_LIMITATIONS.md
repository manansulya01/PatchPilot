# Known Limitations (0.8)

Honest, current limitations (2026-12-24). Each states impact and mitigation.
Nothing here is hidden behind a passing test.

## Live-service validation

- **GitHub (App/OAuth/PAT/webhooks/PR creation): MOCK-VALIDATED only.**
  No credentials exist in the validation environment. Procedure:
  `docs/GITHUB_LIVE_VALIDATION.md`, `docs/GITHUB_FINAL_VALIDATION.md`.
- **Paid AI providers (OpenAI/Gemini): MOCK-VALIDATED only.** Not exercised
  without spend authorization. Ollama local is LIVE-VALIDATED.
- **PostgreSQL live for migrations 0012–0016: BLOCKED** (Docker daemon
  unavailable this session). PG through 0011 LIVE-VALIDATED; SQLite chain
  green; static PG DDL verified (`docs/POSTGRESQL_FINAL_VALIDATION.md`).
- **Docker verification backend live:** validated in earlier cycles; this
  session's daemon was unavailable. Sandbox logic remains unit/integration tested.

## Functional scope

- **Lockfile regeneration:** npm TESTED with the real tool; uv PARTIAL;
  pnpm/yarn/Poetry/pip-tools BLOCKED (tool absent here).
  `docs/LOCKFILE_SUPPORT_FINAL.md`.
- **Candidate patches:** deterministic dependency-manifest bumps only; the
  approved lockfile diff is not auto-applied.
- **Notifications:** one severity threshold, generic HTTPS webhooks; no
  email/Slack; payloads unsigned.
- **CI monitoring:** correlation is a heuristic lead; no automatic repository
  changes in response to failures.
- **Continuous maintenance:** scheduled scans + health trends; CI-failure
  ingestion implemented; post-merge regression monitoring not automated.

## Architecture / operations

- Single-node deployment; **no HA, replication, or failover** implemented or
  tested.
- Verification worker executes one claimed job at a time per process;
  horizontal scaling means more worker processes against one DB (PostgreSQL
  recommended for high concurrency).
- Rate limiting is database-backed with in-memory fail-safe; no Redis.
- Verification cancellation applies to QUEUED runs only; RUNNING runs are
  bounded by timeout/lease recovery.
- The Docker verification backend needs daemon access on the worker host; the
  shipped app container does not receive the Docker socket.
- Cross-origin SPA deployments are unsupported (`SameSite=Strict`).
- Webhook replay protection is delivery-id dedupe (no timestamp window).

## Security residuals

- XSS could still act within the page (httpOnly prevents token theft only);
  strict CSP is the primary defense.
- DNS-rebinding TOCTOU between resolution and connect.
- Dev fallback encryption key file when `PATCHPILOT_TOKEN_ENCRYPTION_KEY` is
  unset (production must set it).
- No independent penetration test has been performed; none is claimed.
