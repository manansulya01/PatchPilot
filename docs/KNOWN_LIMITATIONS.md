# Known Limitations

Honest, current limitations (2026-12-20). Each item states impact and the
mitigation or planned path. Nothing here is hidden behind a passing test.

## Live-service validation

- **GitHub (App/OAuth/PAT/webhooks/PR creation): MOCK-VALIDATED only.**
  No credentials exist in the validation environment. Impact: live quirks
  (permission shapes, payload drift) may surface on first real use.
  Procedure: `docs/GITHUB_LIVE_VALIDATION.md`.
- **Paid AI providers (OpenAI/Gemini): MOCK-VALIDATED only.** Keys were
  present but deliberately not exercised (no spend authorization). Ollama
  is LIVE-VALIDATED locally.
- **Docker sandbox runtime:** LIVE-VALIDATED this cycle on the audit host;
  CI runs the local-copy backend (labelled, opt-in). Re-validate per host.

## Functional scope

- **Lockfile regeneration: DEFERRED.** Candidate patches bump manifest pins
  deterministically; lockfiles are not regenerated. A safe design needs
  pinned package-manager versions inside the isolated environment with
  before/after inventory diffing — tracked, not faked.
- **Patch types:** dependency-manifest bumps (requirements, package.json,
  quoted pins) only. Code patches from models are analysis proposals guarded
  by `patch_guard`, never auto-applied.
- **Notifications:** one severity threshold + generic HTTPS webhooks; no
  email/Slack, no signed payloads. Repo-scoped (no per-finding linkage).
- **Continuous maintenance:** scheduled scans + health trends exist;
  CI-failure ingestion and post-merge regression monitoring are not built.

## Architecture / operations

- **Single-process assumptions:** in-memory rate limiting and process-global
  model connection (`_config`) fit single-operator deployments. Multi-user
  SaaS needs per-user config records (MED-4) and a shared limiter store.
- **SQLite claim contention:** atomic conditional-UPDATE claims prevent
  double-processing, but SQLite serializes writers; PostgreSQL recommended
  for concurrent workers.
- **Engine singleton:** `core/db.py` caches one engine/factory per URL —
  fine for supported single-DB deployments; tests/embedding reset state.
- **Verification in the app container:** Docker backend needs host Docker
  API access; the shipped image deliberately does not mount the socket.
- **Webhook replay:** protection is delivery-id dedupe (no timestamp window).
- **Body-size cap:** Content-Length enforced always; chunked bodies bounded
  by read-limit (both 413) — downstream parsers still apply their own limits.

## Security residuals

- Timing differences on unknown-email login (generic 401 + limiter mitigate).
- Bearer tokens in `localStorage` (CSP `script-src 'self'` mitigates XSS;
  httpOnly-cookie migration would be a larger auth redesign).
- Dev fallback encryption key file (`data/.patchpilot_key`) when no
  `PATCHPILOT_TOKEN_ENCRYPTION_KEY` is set — production must set the env key.
- No penetration test has been performed; none is claimed.
