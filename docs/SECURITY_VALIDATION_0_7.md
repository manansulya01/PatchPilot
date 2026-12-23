# Security Validation 0.7 (2026-12-23)

Executed evidence for this cycle. Anything not executed is labelled BLOCKED or
DEFERRED, never counted as passing.

## Executed suites (this cycle)

| Suite | Focus | Result |
|---|---|---|
| `test_auth_transport.py` | httpOnly/SameSite/Secure cookies, CSRF missing/mismatch/match, Bearer exemption, logout revocation, expired session, tenant isolation | 7 passed |
| `test_verification_queue.py` | API-without-worker, execution, lease renewal, crash recovery, restart, duplicates, cancellation, concurrent workers, resource exhaustion, DB interruption | 13 passed |
| `test_rate_limiting.py` + `test_milestone4_hardening.py` + `test_security_hardening.py` | Shared limiter, concurrency, job caps, webhook limit, per-user AI limit, login/registration limits, body cap, 401s, rebinding | 25 passed |
| `test_ci_monitoring.py` | Dedupe, owner scope, no repo mutation, malformed events, invalid signature, truncation, redaction, correlation accuracy, confidence levels | 10 passed |
| `test_ai_config.py` | Per-user provider credentials and isolation | 4 passed |
| `test_verification.py` | Sandbox statuses, timeouts, docker argv, env scrubbing | 7 passed |
| `test_lockfile_regeneration.py` | Allowlisted regeneration, unexpected-change rejection, approval gate, owner scope, real npm offline | 8 passed |
| `test_sandbox_hardening.py` / `test_end_to_end.py` | Symlink/patch-tamper refusals, full lifecycle | 3 passed, 1 OS-privilege skip |

## Live-service status

- **GitHub**: BLOCKED (no credentials). Mock transports only.
- **Paid AI providers**: BLOCKED (no spend authorization). Ollama local
  remains LIVE-VALIDATED (0.6).
- **Docker/PostgreSQL**: BLOCKED this session (daemon unavailable). Static
  PostgreSQL DDL compilation passed; SQLite migration chain passed.
- **Penetration test**: not performed, not claimed.

## Notes

No code from untrusted repositories was executed outside the documented
sandbox backends; verification tests exercise only the allowlisted
pytest/compile checks in disposable copies.
