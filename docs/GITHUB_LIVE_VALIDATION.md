# GitHub Live Validation Guide (Phase B)

Status as of 2026-12-20: **not executed against live GitHub** — no GitHub
credentials are present in the validation environment (checked by variable
name only). Everything below is covered by mocked transports/fixtures in
`tests/test_github_integration.py` and `tests/test_pull_requests.py`.
Do not perform these steps against production repositories; use a dedicated
throwaway test repository and a revocable installation.

## Prerequisites

1. A dedicated test repository you own (disposable; may be deleted after).
2. One of:
   - **GitHub App**: `PATCHPILOT_GITHUB_APP_ID`, `PATCHPILOT_GITHUB_APP_PRIVATE_KEY`
     (PEM; `\n`-escaped allowed), an installation on the test repo with
     Contents/Pull requests/Administration(read) as needed; or
   - **OAuth app**: `PATCHPILOT_GITHUB_CLIENT_ID/SECRET`, redirect URI pointing
     at `/api/github/oauth/callback`; or
   - **PAT**: fine-grained, read-only (+ contents/PR write only for the PR test).
3. `PATCHPILOT_GITHUB_WEBHOOK_SECRET` and a public HTTPS callback to
   `/api/webhooks/github` (tunnel for local runs).
4. `PATCHPILOT_TOKEN_ENCRYPTION_KEY` set so tokens survive restarts.

## Procedure (record pass/fail per step; redact secrets from notes)

### App flow
1. `POST /api/github/connect/app` with the test installation id → 200, token stored encrypted.
2. Verify `generate_github_app_jwt` claims (iat backdated 60s, exp ≤ 10 min) via a decode-only check with the public key half.
3. `POST /api/github/repos/sync?provider=github_app` → test repo listed; paginate >100 repos if feasible (bounded at 10 pages by design).
4. Expire/revoke the installation token server-side; confirm refresh path (`get_installation_access_token`) or a clean 4xx/5xx with audit `github.connect.failed`.
5. Remove the installation → sync marks repos `inaccessible`; links preserved.

### OAuth flow
1. `POST /api/github/oauth/start` → authorize URL with state.
2. Complete consent; callback exchanges code (single-use), stores token; replaying the same callback/state fails (state consumed/expired).
3. Tampered/expired state → 400; no token stored.

### PAT flow
1. `POST /api/github/connect/pat` with a revoked/narrow token → typed 400/401/429/504 mapping from `core/github_api.py` error classes, audit recorded, no token echoed.

### Webhooks
1. Configure delivery to `/api/webhooks/github` with the shared secret; trigger `push`, `ping`, `repository` (rename), `repository` (delete) on the test repo.
2. Verify `X-Hub-Signature-256` acceptance, duplicate-delivery dedupe (`duplicate: true`), invalid-signature 401 + audit.
3. Induce a processing failure (e.g., temporarily break a linked local repo path) → `failed_retry` with backoff, then success via the webhook worker; exhaust attempts → `dead_letter`.
4. Rename/transfer the test repo → link reconciled by immutable GitHub repo ID (`previous_full_name`, `rename_count` in metadata); delete → link marked `deleted` + deselected.

### Repository lifecycle + PR
1. Sync → select → materialize (https clone via askpass; token never on disk).
2. Run investigation → repair plan → candidate patch → verification (Docker backend) → approve → dry-run PR (PLANNED, zero GitHub writes) → live PR (OPEN with number/URL).
3. Close the test PR on GitHub; grant/revoke permissions and re-sync to confirm `inaccessible` handling.

## Gate

Live validation is complete only when every step above has a recorded
outcome against real GitHub responses. Until then, status remains
**mocked-integration tested** (honest label per AUDIT_0_4_0.md).
