# Security Validation

Evidence for the 0.5.0 hardening program. Updated per milestone; a test
counts as evidence only when it was actually executed in this session.

## Milestone V5.1 — authentication, abuse, and SSRF hardening (2026-12-20)

| Control | Test | Result |
|---|---|---|
| Config/analyze auth | `test_config_and_analyze_require_authentication` | PASS (401 ×4) |
| Body size cap | `test_oversized_request_body_rejected` (`Content-Length` > 2048 → 413) | PASS |
| Registration rate limit | `test_registration_rate_limit` (3rd attempt → 429, audited as `auth.register.rate_limited` via endpoint path) | PASS |
| DNS-rebinding rejection | `test_notification_webhook_dns_rebinding_rejected` (host resolving to 10.0.0.5 → FAILED, transport never invoked) | PASS |
| Existing suites | test_app (17), test_notifications, test_milestone4_hardening, findings/scanner/github batches | PASS (see DEVELOPMENT_LOG) |

Findings fixed: unauthenticated config/analyze (HIGH), registration abuse
(MEDIUM), unbounded bodies (MEDIUM), webhook DNS rebinding (MEDIUM).
Residuals documented in `docs/AUDIT_0_4_0.md` and `docs/THREAT_MODEL.md`:
per-process rate-limit state, `Content-Length`-only body cap, webhook
replay = delivery-id dedupe only.

## Environment limits for this validation cycle

- GitHub live validation: **not performed** — no App/OAuth/PAT credentials
  in the environment (checked by name only; values never printed). Mocked
  transports/fixtures used; setup documented in `docs/GITHUB_LIVE_VALIDATION.md`.
- Docker daemon: **unavailable** in this session (CLI present, daemon down);
  sandbox engine tests run on the labelled local-copy backend. Docker
  backend re-validation is pending daemon availability.
- Paid AI providers: env keys present but **not exercised** (no spend
  authorization); local Ollama live validation tracked in the AI milestone.

No penetration test has been performed or is claimed.
