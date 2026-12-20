# Threat Model

Scope: PatchPilot 0.5.0 single-service deployment (FastAPI + workers,
SQLite/PostgreSQL, optional GitHub/AI integrations, Docker verification).

## Assets

User credentials/session tokens; encrypted GitHub tokens; repository source
code and scan evidence; audit history; patch integrity (SHA-256 chain);
server environment secrets (model keys, webhook secrets, encryption key).

## Trust boundaries

1. **Browser ↔ API** — bearer tokens, CORS, security headers.
2. **API ↔ database/filesystem** — owner scoping in every query path.
3. **API ↔ GitHub** — tokens encrypted at rest; askpass env-only; no tokens
   in URLs/logs/responses.
4. **API/workers ↔ repository content** — treated as untrusted data:
   read-only scanning, no imports of repo code in the web process,
   disposable-copy verification, scrubbed child env.
5. **API ↔ AI providers** — repo content sent only as data with
   anti-instruction framing; outputs pass deterministic validation.
6. **API ↔ notification webhooks** — SSRF/DNS-rebinding guards.
7. **Verification worker ↔ host** — Docker (network-none, caps dropped,
   read-only rootfs, limits) or labelled local-copy backend (dev/trusted).

## Threats, mitigations, status

| Threat | Mitigation | Status |
|---|---|---|
| Credential stuffing / brute force | PBKDF2 hashing, login + registration rate limits (429), generic errors | In place; per-process limiter (documented) |
| Session token theft/replay | Hashed at rest, revocable, TTL, logout-all | In place |
| Cross-user data access | Owner-scoped queries on repos/scans/findings/investigations/patches/PRs/notifications; metrics owner-scoped | In place, regression-tested |
| Unauthenticated config/analyze abuse | Bearer auth required on all four endpoints | **Fixed 0.5.0 (was HIGH)** |
| Oversized body DoS | `Content-Length` cap (413) + framework limits | Partial (chunked residual) |
| GitHub token leakage | Fernet-style encryption, env-only askpass, redaction in errors/audit, credentialed clone URLs rejected | In place |
| Webhook forgery/replay | HMAC-SHA256 signature, delivery-id dedupe, claim/backoff/dead-letter | In place; no timestamp window (residual LOW) |
| SSRF via notification webhook | HTTPS-only (localhost HTTP dev exception), literal-IP checks, DNS resolution checks (fail-closed), no redirects | **Hardened 0.5.0** |
| Prompt injection via repo content | Untrusted-data framing, evidence-bound payloads, output validation, no model-driven shell execution | In place; live red-team cases in AI validation milestone |
| Malicious patch application | Read-only generation, `git apply --check` in temp copy, patch-guard preflight, path-traversal + symlink guards, discard rollback | In place |
| Sandbox escape | Disposable copies; Docker backend preferred; local backend labelled + opt-in; allowlisted checks only | In place; daemon re-validation pending availability |
| Audit tampering | Append-only events, retention pruning (admin), owner-visible history | In place (DB-level tamper out of scope) |
| Dependency supply chain | Dependabot enabled; pinned ranges in requirements | In place |

## Assumptions

Single trusted operator deployment; TLS terminated at a reverse proxy;
`.env` and encryption key protected by host controls; GitHub/AI credentials
least-privilege and revocable.

## Out of scope

Host/OS compromise, cloud account takeover, browser zero-days, and
unauthorized penetration testing (not performed; no such claim is made).
