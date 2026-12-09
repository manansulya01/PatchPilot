# GitHub Integration (Milestone 5)

## Supported flows (implemented)
- **PAT connect** (`POST /api/github/connect/pat`): validates token via GitHub API, stores encrypted token. Recommended for local/dev with least-privilege read-only PAT.
- **OAuth start/callback** (`/api/github/oauth/start`, `/api/github/oauth/callback`): state-bound CSRF protection; exchanges code and stores encrypted token. Requires configured client ID/secret/redirect URI.
- **GitHub App installation connect** (`POST /api/github/connect/app`): exchanges installation ID for installation access token using App JWT (RS256). Requires app ID + private key.

## Configuration (env)
- `PATCHPILOT_GITHUB_APP_ID`
- `PATCHPILOT_GITHUB_APP_PRIVATE_KEY` (PEM; `\n` escaped allowed)
- `PATCHPILOT_GITHUB_CLIENT_ID`, `PATCHPILOT_GITHUB_CLIENT_SECRET`, `PATCHPILOT_GITHUB_REDIRECT_URI`
- `PATCHPILOT_GITHUB_WEBHOOK_SECRET`
- `PATCHPILOT_GITHUB_API_BASE` (default https://api.github.com)
- `PATCHPILOT_GITHUB_API_TIMEOUT_SECONDS` (default 20, range 1-120)
- `PATCHPILOT_TOKEN_ENCRYPTION_KEY` (Fernet or secret material; required for stable prod encryption)

## Webhooks
- Endpoint: `POST /api/webhooks/github`
- Verifies `X-Hub-Signature-256` HMAC SHA256 with `PATCHPILOT_GITHUB_WEBHOOK_SECRET`.
- Deduplicates by `X-GitHub-Delivery`.
- Stores deliveries durably. Invalid signatures are rejected and audited.
- Push events can trigger scans for selected repo links that have a materialized local repository.
- Push events match repo links by immutable GitHub repository ID (falling back to `full_name`), so pushes still land after a rename/transfer before the next sync. `repository` events reconcile renames/transfers and mark deletions (deselected, never hard-deleted).

## Rate limits, timeouts, and transport errors
- GitHub primary/secondary rate limits are detected from `Retry-After` / `X-RateLimit-*` headers and surfaced as typed `GitHubRateLimitError`; API clients map them to HTTP 429 with the retry interval.
- Request timeouts (configurable via `PATCHPILOT_GITHUB_API_TIMEOUT_SECONDS`) map to 504 and other transport failures to 502, with generic messages that never include tokens or request headers. Audit events record error type and rate-limit metadata.

## Repo sync/materialization
- Sync pulls accessible repos from GitHub API and stores/updates repo links keyed by immutable GitHub repo ID; renames/transfers update the same link and record `previous_full_name`/`rename_count`. Repos missing from latest sync are marked inaccessible (not deleted).
- Materialization clones into managed workspace `data/github_workspaces/...` and creates/links a local PatchPilot repository record for scanning. No token in URL and clone URLs with embedded credentials are rejected. For https clones the token is passed only via the clone subprocess environment to a secret-free askpass helper (never written to disk) and is redacted from clone error output, audit events, and API responses.

## Pull request automation (Milestone 10, approval-gated)
- A candidate patch can be approved only when a PASSED patched-mode verification run exists; the approval snapshots that run. Approval/rejection is recorded (`POST .../candidate-patches/{id}/approvals`) and the latest decision gates PR creation.
- `POST .../candidate-patches/{id}/pull-requests` with `dry_run=true` persists a PLANNED record (branch/title/body preview) without any GitHub calls. Live creation uses the Git Data API (blob/tree/commit/ref/pull) with the linked connection's stored token, records OPEN with PR number/URL, or FAILED with typed error detail on GitHub errors.
- PR bodies are evidence-first: finding, plan, patch SHA-256, changed files, recorded verification runs, and risks. PatchPilot never merges pull requests automatically.

## Live validation required
Live GitHub App/OAuth/webhook end-to-end validation requires real GitHub credentials, app installation, callback URL, and webhook delivery configuration. Automated tests use mocked GitHub API and local git fixtures.
