# Threat Model 0.6 (2026-12-21)

Delta from the 0.5.0 model (`docs/THREAT_MODEL.md`); assets and boundaries
unchanged unless listed.

## Assets

Credentials/sessions, encrypted provider/GitHub tokens, repository source,
scan/investigation/patch/verification evidence, approval and pull-request
records, CI failure logs, audit history, deployment secrets.

## New/changed trust boundaries

1. **API ↔ verification worker**: job rows are the interface; the worker
   holds DB credentials but passes no app secrets to check processes.
2. **API ↔ package managers (lockfile regeneration)**: allowlisted argv,
   offline by default, disposable copies; repository config is data, never
   commands.
3. **GitHub → CI monitoring**: webhook payload is semi-trusted after HMAC
   verification; log text is fully untrusted and is bounded + redacted.
4. **User ↔ AI provider**: per-user credentials; resolution never consults
   another user's rows.

## Key threats and mitigations

| Threat | Mitigation | Status |
|---|---|---|
| Cross-tenant provider credential use | Per-user `ai_connections`; resolve = own connection > env default > none | Tested |
| Duplicate verification execution | Atomic lease claim; idempotent terminal completion | Tested |
| Worker crash leaves run stuck | Lease expiry recovery → requeue or ERROR at max attempts | Tested |
| Malicious lockfile tooling | Fixed argv, `--ignore-scripts`, offline default, disposable copy, unrelated-change rejection, approval gate | Tested (npm real; others blocked by tool availability) |
| Prompt injection via CI logs | Logs treated as data; classification only; no model-driven execution | Tested (redaction/classification) |
| Secret leakage into CI records | Pattern redaction before storage | Tested |
| Rate-limit bypass across processes | Shared DB counters | Tested |
| Shared backend outage disables limits | Memory fallback keeps limiting (logged) | Tested |
| Token theft via XSS (localStorage) | Strict CSP, escaping; cookie migration deferred | Residual (documented) |
| DNS rebinding to internal hosts (webhooks) | Resolve-and-reject, no redirects | Tested; TOCTOU residual |

## Assumptions

Single trusted operator; DB and encryption key protected by the host;
GitHub and package-manager binaries trusted as installed; TLS at a proxy.

## Out of scope

Host/OS compromise, DB administrator tampering, malicious package-manager
binaries, browser zero-days.
