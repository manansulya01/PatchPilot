# Security Review 0.6 (2026-12-21)

Reassessment of all prior security work at the 0.6 cycle. Method: code
inspection of every trust boundary plus the regression suites. **No
independent penetration test has been performed; none is claimed.**

## Focus areas and current state

| Area | Controls | Evidence | Residual |
|---|---|---|---|
| Symlink / path traversal | Verification copies refuse symlinks and escapes (pre/post); PR and apply-check copies contained; patch generation skips symlinked manifests; workspace path containment | `test_sandbox_hardening.py`, `test_verification.py` | Windows symlink creation is privilege-gated, so OS-level tests skip there; predicate-simulated coverage passes |
| Patch tampering | SHA-256 re-verified before verification apply; oversized patches refused; discard rollback is terminal | `test_verification_refuses_tampered_patch_text`, queue idempotency tests | DB write access is trusted (out of scope) |
| Worker isolation | Verification worker claims via atomic lease; checks run in disposable copy with scrubbed env; Docker backend network-none, caps dropped, limits | `test_verification_queue.py`, live Docker smoke (0.5.0) | Local-copy backend is dev/trusted-only (explicit opt-in) |
| Tenant boundaries | Owner-scoped queries on all repo-scoped resources; new AI connections owner-scoped; metrics owner-scoped | `test_ai_config.py`, E2E cross-user 404s, `test_security_hardening.py` | None known |
| Token storage | Encrypted at rest (Fernet); masked in every response; never logged | `test_ai_config.py`, `test_github_integration.py` | Dev fallback key file when env key unset (production must set it) |
| Browser token exposure | Bearer token in `localStorage`; strict CSP `script-src 'self'`; no third-party scripts | CSP middleware test | See below |
| Webhook replay/dedupe | HMAC signature; delivery-id dedupe; unique run/attempt for CI; retry/backoff/dead-letter | `test_webhook_*`, `test_ci_monitoring.py` | No timestamp window (delivery-id based) |
| SSRF / DNS rebinding | Notification webhooks: HTTPS-only (loopback dev exception), literal-IP checks, resolve-and-reject, no redirects | `test_notification_webhook_dns_rebinding_rejected` | TOCTOU between resolution and connect; no IP pinning |
| Shared rate limiting | DB-backed fixed-window counters; memory fallback (still limiting); auth, AI, webhook, and job caps | `test_rate_limiting.py` | Counters bounded by DB availability (documented fallback) |
| Background job payload integrity | Patch hash check; allowlisted checks; job rows validated before execution | `test_verification_queue.py` | Worker trusts DB rows (DB access is trusted) |
| Container configuration | `--network none`, cap-drop ALL, no-new-privileges, read-only rootfs, memory/CPU/PID/ulimit/timeouts, no socket mounts, optional `--user` | `test_verification.py` argv tests, `docs/VERIFICATION.md` | Image user default unless configured; sandbox escape review pending |
| Secret exposure | Redaction in errors/audit/PR bodies/CI logs; scrubbed child env | `test_ci_monitoring.py`, `test_askpass_*` | Log redaction is pattern-based (defense in depth) |
| Dependency vulnerabilities | Pinned ranges; Dependabot (pip + Actions); `pip check` clean | `pip check` → No broken requirements | No live advisory scan run this cycle |

## `localStorage` token investigation

- **Risk:** any XSS could read the bearer token. Mitigations today: strict
  CSP with `script-src 'self'` (no inline/third-party scripts),
  `escapeHtml` on all interpolated data, JSON-only responses, no
  `innerHTML` with raw server text except pre-escaped template fields.
- **Alternative evaluated:** httpOnly cookie sessions with SameSite=Strict
  + CSRF token. This is safer against token theft but is an auth redesign
  (CSRF handling for every mutating route, cookie flows for the webhook-free
  SPA, logout semantics) that touches all clients.
- **Decision for 0.6:** DEFERRED with rationale. The residual is documented;
  it is not exploited by any known code path here. Next step is a dedicated
  auth-transport milestone (httpOnly cookie + double-submit CSRF), not a
  partial switch.
- Short-TTL sessions (7 days default, configurable 1–720 h), revocation, and
  logout-all limit exposure.

## Fixed in 0.6

- Per-user AI credentials (no cross-user leakage; previous process-global
  runtime config could be repointed by any authenticated user).
- Shared rate limiting with queue caps.
- Lockfile regeneration trust boundary (allowlisted commands, offline by
  default, disposable copies, rejection of unrelated changes, approval).

## Verdict

No open HIGH/CRITICAL findings in this review. Medium/Low residuals are
documented in `docs/KNOWN_LIMITATIONS.md` and `docs/THREAT_MODEL_0_6.md`.
