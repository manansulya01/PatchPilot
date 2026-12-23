# GitHub Final Validation (0.8)

Status: **BLOCKED** for live validation. No GitHub App, OAuth, PAT, or webhook
credentials were present in the environment (variable names checked only;
values never read or printed). No live GitHub claim is made.

## Mock-validated coverage (green, not live)

- PAT connect via mocked `/user`; typed rate-limit/timeout/transport errors.
- Webhook HMAC verification, dedupe, retry/dead-letter/stale recovery.
- Rename/transfer reconciliation by immutable repo ID.
- Pull-request creation call order and body content via a fake client.
- Materialization via a local `file://` git repository.
- CI workflow-failure ingestion from signed fixture payloads.

## Live procedure (requires credentials)

Follow `docs/GITHUB_LIVE_VALIDATION.md` and `docs/GITHUB_INTEGRATION.md`:
disposable test repository; least-privilege App (or OAuth/PAT); configure
webhook secret and delivery URL; execute App token, sync, materialize,
webhook, rename/transfer/delete, PR creation, permission revocation, and
installation removal; record each outcome. Never test against production
repositories, never auto-merge, never expose tokens.

## Acceptance

This document will be updated with recorded live outcomes only when
credentials are available. A mocked client is not a live integration.
