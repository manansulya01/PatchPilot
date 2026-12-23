# Final Security Review (0.8, 2026-12-24)

Consolidated review of the 0.6/0.7/0.8 security work. **No independent
penetration test has been performed by an assessor; none is claimed.**

## Areas reviewed

- **Repository boundaries:** symlink-escaping verification/PR copies refused; patch paths contained; symlinked manifests skipped; oversized patches refused. Tested (`test_sandbox_hardening.py`, `test_verification.py`).
- **Verification workers:** API never executes checks by default; atomic claims; leases/heartbeats; idempotent completion; cancellation bounded; scrubbed child env; Docker network-none/caps-dropped/limits. Tested (`test_verification_queue.py` 13).
- **Application:** ORM-parameterized SQL; XSS escaping + strict CSP; SSRF/rebinding guards; body caps; auth on all non-public routes. Tested (`test_security_hardening.py`, `test_app.py`).
- **Authentication:** httpOnly SameSite=Strict cookies + CSRF double-submit; Bearer compatibility; expiry/revocation/logout; no token in storage or logs. Tested (`test_auth_transport.py` 7).
- **Authorization/tenancy:** owner-scoped access across repositories, findings, investigations, plans, patches, approvals, PRs, notifications, AI connections, metrics, CI failures. Tested across suites.
- **Integrations:** GitHub tokens encrypted/redacted; webhook HMAC + dedupe; AI credentials per-user encrypted; CI log redaction. Tested/mocked.
- **Supply chain:** pinned ranges, Dependabot; `pip check` clean. No live advisory scan this cycle.

## Findings

| Sev | Finding | Status |
|---|---|---|
| MEDIUM | PostgreSQL 0012–0016 live validation unavailable | BLOCKED (infrastructure) |
| MEDIUM | GitHub live flows unvalidated | BLOCKED (credentials) |
| MEDIUM | Docker sandbox runtime revalidation unavailable this session | BLOCKED (daemon) |
| LOW | Webhook replay protection = delivery-id dedupe | Documented |
| LOW | DNS-rebinding TOCTOU residual | Documented |
| LOW | Cross-origin SPA unsupported (`SameSite=Strict`) | Documented |
| LOW | Rate-limit state per deployment DB; fallback memory on outage | Documented |

No open CRITICAL or HIGH findings identified. All blocked items are
environmental, not code defects.

## Verdict

Suitable for controlled deployment with the documented residuals. A
professional security assessment is recommended before broad public
adoption.
