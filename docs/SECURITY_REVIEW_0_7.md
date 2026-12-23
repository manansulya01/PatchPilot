# Security Review 0.7 (2026-12-23)

Reassessment after the 0.7 transport and worker changes. Method: code inspection
plus executed regression suites. **No independent penetration test was performed
by an assessor; none is claimed.**

## Changes since 0.6

- httpOnly cookie session transport + double-submit CSRF (Bearer retained for
  API clients). Browser JavaScript can no longer read the session token.
- Verification worker isolation completed: cancellation endpoint, lease
  renewal, concurrent-worker single-winner claims, resource-exhaustion
  blocking, DB-interruption resilience.
- CI intelligence exposes evidence levels so inference is never displayed as
  confirmed fact.

## Findings

| ID | Sev | Area | Status |
|---|---|---|---|
| 0.7-1 | INFO | Auth transport | **Fixed**: localStorage bearer removed from SPA; httpOnly + CSRF (`test_auth_transport.py`). |
| 0.7-2 | LOW | CSRF coverage | Cookie state-changing requests require matching `X-CSRF-Token`; exempt pre-session/webhook paths use their own protections. Residual depends on absent XSS (strict CSP). |
| 0.7-3 | MEDIUM | Cross-origin SPA | `SameSite=Strict` supports same-origin deployments; a cross-origin SPA would need `SameSite=None` + redesign. Documented, not silently broken. |
| 0.7-4 | MEDIUM | Postgres 0012–0016 live validation | **BLOCKED** (Docker daemon unavailable). Static PG DDL compilation passes; SQLite chain passes. |
| 0.7-5 | LOW | Webhook replay | Delivery-id dedupe only (no timestamp window). |
| 0.7-6 | LOW | DNS rebinding TOCTOU | Resolve-and-reject before connect; no IP pinning. |

## Verified controls (executed this cycle)

Auth/CSRF/cookies (7 tests), tenant isolation (AI config, repositories,
notifications, PRs), worker lifecycle (13 queue tests), sandbox refusals
(symlink predicate paths, patch tamper → BLOCKED), rate limiting (25 tests
incl. concurrency), lockfile trust boundary (8 tests), CI redaction (10 tests).

## Residual risk summary

No open HIGH/CRITICAL findings identified. Medium/Low residuals are documented
with mitigations in `docs/THREAT_MODEL_0_7.md` and `docs/KNOWN_LIMITATIONS.md`.
A professional security assessment is still recommended before broad public
deployment.
