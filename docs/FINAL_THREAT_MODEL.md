# Final Threat Model (0.8)

Consolidates `docs/THREAT_MODEL.md` (0.5), `THREAT_MODEL_0_6.md`, and
`THREAT_MODEL_0_7.md`.

## Assets

Credentials and sessions; encrypted GitHub and AI tokens; repository source;
scan/investigation/plan/patch/verification/approval/PR evidence; CI logs;
audit history; deployment secrets and the encryption key.

## Trust boundaries

Browser↔API (httpOnly cookie + CSRF), API↔DB, API↔GitHub, API↔AI providers,
API↔verification worker (lease queue), worker↔sandbox (scrubbed env), API↔
notification webhooks, GitHub↔webhook endpoint (HMAC), package managers in
lockfile regeneration.

## Principal threats and controls

| Threat | Control | Status |
|---|---|---|
| Token theft via XSS | httpOnly cookie, strict CSP, escaping | Mitigated (residual XSS action risk) |
| CSRF | Double-submit token, SameSite=Strict, constant-time compare | Tested |
| Cross-tenant access | Owner-scoped queries everywhere | Tested |
| Malicious repository content | Read-only scan; disposable copies; no code execution in API; allowlisted checks only | Tested |
| Symlink/path escape | Resolve+refuse; containment checks | Tested (OS-level symlink tests skip on unprivileged Windows; predicate tests pass) |
| Patch tampering | SHA-256 re-verification before apply | Tested |
| Sandbox escape | Network-none container, caps dropped, no socket, limits; local backend dev-only | Mitigated; no formal escape review |
| Duplicate/crashed workers | Atomic claims, leases, idempotent completion | Tested |
| Job payload tampering | Allowlisted checks, hash checks, DB as trusted store | Tested |
| Secret leakage | Encryption at rest, masking, redaction, scrubbed env | Tested |
| SSRF/DNS rebinding | URL + resolution validation, no redirects | Tested; TOCTOU residual |
| Prompt injection | Untrusted-data framing; deterministic validation; no model-driven execution | Mitigated by design |
| Supply chain | Pinned ranges, Dependabot, isolated execution | Partial |

## Out of scope

Host/OS compromise, DB administrator tampering, malicious installed tool
binaries, browser zero-days, denial-of-service at network scale.
