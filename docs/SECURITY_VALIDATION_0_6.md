# Security Validation 0.6 (2026-12-21)

Executed evidence for this cycle. Counts are from actual runs in this
session; anything not run is labelled.

## Test evidence by control

| Control | Test(s) | Result |
|---|---|---|
| Unauthenticated config/analyze rejected | `test_security_hardening.py` | PASS (401 ×4) |
| Body size cap (Content-Length + chunked read) | `test_security_hardening.py` | PASS (413) |
| Registration limit | `test_security_hardening.py`, `test_rate_limiting.py` | PASS (429) |
| Shared DB limiter, window rollover, fallback still limits | `test_rate_limiting.py` | PASS |
| Concurrency: exactly N allowed across 10 threads | `test_rate_limiting.py` | PASS |
| Job caps (scans/verifications) + webhook limit | `test_rate_limiting.py` | PASS |
| Per-user AI tenant isolation (config, analyze 503, delete 404, per-user clear) | `test_ai_config.py` | PASS |
| AI key never returned; key preserve/rotate | `test_ai_config.py` | PASS |
| Symlinked manifest skipped; patch hash tamper → BLOCKED | `test_sandbox_hardening.py` | PASS (2 passed, 1 OS-privilege skip) |
| Docker argv hardening (network none, caps, limits, no secrets) | `test_verification.py` | PASS |
| Scrubbed verification env excludes secrets | `test_verification.py` | PASS |
| Verification queue: atomic claim, lease recovery, exhausted attempts, idempotent completion, worker health auth | `test_verification_queue.py` | PASS (6) |
| Lockfile: parsers all six ecosystems, unexpected-change rejection, approval gate, owner scope, discarded refusal, real npm offline | `test_lockfile_regeneration.py` | PASS (8) |
| CI monitoring: dedupe, owner scope, no repo mutation, redaction, correlation, log-fetch error | `test_ci_monitoring.py` | PASS (5) |
| Webhook signature/dedupe/retry/stale recovery | `test_github_integration.py` | PASS |
| DNS-rebinding rejection (webhook) | `test_security_hardening.py` | PASS |
| Dependency consistency | `pip check` | PASS (No broken requirements) |

## Live-service evidence

- **Docker verification backend (LIVE-VALIDATED earlier in the 0.5 cycle):**
  baseline FAILED → patched PASSED in real containers, source unchanged.
- **Ollama (LIVE-VALIDATED):** discovery + chat JSON.
- **GitHub (BLOCKED):** no credentials in this environment; mocked transport
  coverage only. Do not read this as live GitHub validation.
- **Paid AI providers (BLOCKED):** keys present but not exercised without
  spend authorization.

## Not performed

- Independent penetration test.
- Live GitHub webhook delivery, App installation, or PR creation.
- Sandbox escape research beyond the documented container flags.
- Multi-process rate-limit integration test against PostgreSQL (the SQL upsert
  is dialect-shared; SQLite concurrency is tested).

## Verdict

All executed security regression tests pass. Residual risks are documented
in `docs/SECURITY_REVIEW_0_6.md` and `docs/KNOWN_LIMITATIONS.md`.
