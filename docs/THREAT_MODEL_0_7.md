# Threat Model 0.7 (2026-12-23)

Delta from 0.6 (`docs/THREAT_MODEL_0_6.md`).

## Changed trust boundaries

1. **Browser ↔ API**: the session token is now an httpOnly cookie; the CSRF
   double-submit cookie is readable by design. XSS can no longer steal the
   session token directly (it could still act within the page, hence CSP).
2. **API ↔ verification worker**: fully separated execution; leases are the
   coordination mechanism; workers are horizontally scalable against one DB.
3. **CI logs**: bounded, redacted, untrusted text; classification is inferred
   and labelled.

## Threats

| Threat | Mitigation | Status |
|---|---|---|
| XSS token theft | httpOnly cookie; strict CSP `script-src 'self'`; escaping | Improved (residual XSS action risk) |
| CSRF | Double-submit token, constant-time compare, SameSite=Strict | Tested |
| Session fixation | Server generates token after auth | By design |
| Session theft via logs/storage | Token never logged; removed from localStorage | Tested |
| Duplicate worker execution | Atomic conditional claim; idempotent completion | Tested |
| Worker crash | Lease expiry recovery; retry cap → ERROR | Tested |
| Job payload tampering | Patch SHA re-check; allowlisted checks | Tested |
| Cross-user AI credentials | Per-user resolution, owner-scoped CRUD | Tested |
| Secret leakage in CI logs | Pattern redaction before storage | Tested |
| Lockfile command injection | Fixed argv, `--ignore-scripts`, offline default | Tested |
| Rate-limit bypass | Shared DB counters; memory fallback still limits | Tested |
| Container escape | network-none, caps dropped, limits, no socket | Mitigated; no formal escape review |
| SSRF/rebinding | URL + resolution checks, no redirects | Tested; TOCTOU residual |

## Assumptions / out of scope

Same as 0.6: trusted operator and DB, TLS at proxy, trusted installed tools;
out of scope: host compromise, DB admin tampering, malicious tool binaries,
browser zero-days, and professional penetration testing (not performed).
