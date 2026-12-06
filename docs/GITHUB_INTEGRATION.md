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
- `PATCHPILOT_TOKEN_ENCRYPTION_KEY` (Fernet or secret material; required for stable prod encryption)

## Webhooks
- Endpoint: `POST /api/webhooks/github`
- Verifies `X-Hub-Signature-256` HMAC SHA256 with `PATCHPILOT_GITHUB_WEBHOOK_SECRET`.
- Deduplicates by `X-GitHub-Delivery`.
- Stores deliveries durably. Invalid signatures are rejected and audited.
- Push events can trigger scans for selected repo links that have a materialized local repository.

## Repo sync/materialization
- Sync pulls accessible repos from GitHub API and stores/updates repo links. Repos missing from latest sync are marked inaccessible (not deleted).
- Materialization clones into managed workspace `data/github_workspaces/...` and creates/links a local PatchPilot repository record for scanning. No token in URL; git askpass used for https.

## Live validation required
Live GitHub App/OAuth/webhook end-to-end validation requires real GitHub credentials, app installation, callback URL, and webhook delivery configuration. Automated tests use mocked GitHub API and local git fixtures.
