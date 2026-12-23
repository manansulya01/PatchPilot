# Production Readiness

Assessment against production-grade criteria, based on the 2026-12-20 audit
(`docs/FINAL_ARCHITECTURE_AUDIT.md`). Labels: IMPLEMENTED / TESTED /
LIVE-VALIDATED / MOCK-VALIDATED / BLOCKED / DEFERRED.

## Readiness matrix

| Area | Status | Notes |
|---|---|---|
| Core lifecycle (scan→finding→investigation→plan→patch→verify→approve→PR) | IMPLEMENTED + TESTED | E2E suite covers the full chain locally |
| Tenant isolation | TESTED | Owner-scoped reads; cross-user 404 regression tests |
| AuthN/AuthZ | TESTED | Hash-at-rest sessions, revocation, TTL, login+register limits |
| Secrets handling | IMPLEMENTED + TESTED | Encrypted at rest, env-only askpass, redaction; key file fallback is dev-only (documented) |
| Webhook security | IMPLEMENTED + TESTED | HMAC + dedupe + retry/dead-letter; replay window residual (LOW) |
| SSRF / DNS rebinding | IMPLEMENTED + TESTED | Resolve-and-reject on real dispatch; mock transports bypass by design |
| Request abuse bounds | TESTED | Body caps (Content-Length + chunked), auth required on config/analyze |
| Verification isolation | LIVE-VALIDATED (Docker, this cycle) | Disposable copies, symlink refusal, SHA re-check, bounded output, typed statuses; local backend labelled dev/trusted |
| Patch integrity | TESTED | SHA-256 chain, apply-check, patch-guard, discard rollback, oversized refusal |
| GitHub live flows | MOCK-VALIDATED | BLOCKED on credentials; procedure documented |
| Paid AI providers | MOCK-VALIDATED | No spend without authorization; Ollama LIVE-VALIDATED |
| PostgreSQL compatibility | LIVE-VALIDATED (0.4.0) | Schema unchanged since; CI uses SQLite |
| Migrations/backup | TESTED | Alembic chain + `/api/ready` drift detection; backup docs exist |
| Observability | TESTED | Health/ready/metrics (owner-scoped), request IDs, audit |
| Concurrency (jobs) | TESTED (atomic claims) | Conditional-UPDATE claiming; SQLite serialized by DB locks |
| Frontend workflows | TESTED (syntax + API-driven) | No fake controls; auth-gated areas state requirements clearly |
| Scalability | DEFERRED beyond single-node | See docs/SCALABILITY.md — measured fixture-scale numbers only |
| Lockfile regeneration | DEFERRED | Requires isolated pinned-toolchain design; manifest bumps only today |
| Process-global model config | DEFERRED (MED-4) | Single-operator design; per-user/admin config is the follow-up |

## Verdict

**Release-candidate ready for single-operator/small-team deployments** with
the documented residuals. Not claimed: multi-node HA, live GitHub/paid-AI
validation, lockfile regeneration, or penetration testing. Blocking items
for a broader GA would be: live GitHub validation with real credentials,
per-user model-config isolation (MED-4), and a shared rate-limit store if
multi-process serving is adopted.
