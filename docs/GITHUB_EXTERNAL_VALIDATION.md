# GitHub External Validation

Status: **BLOCKED** for live validation in this environment (no GitHub App,
OAuth, PAT, or webhook credentials were provided; variable names were checked,
values were never printed). Mocked integration coverage is green.

The step-by-step live procedure (App installation, token expiry, OAuth state
replay, webhook signature/dedupe/retries, rename/transfer/delete reconciliation,
materialization, pull request creation and content) is maintained in
`docs/GITHUB_LIVE_VALIDATION.md`. Use a disposable test repository and
least-privilege permissions.

## What is validated now (not live GitHub)

- GitHub client error typing (rate limit, timeout, transport) via MockTransport.
- Webhook signature verification, dedupe, retry/dead-letter/stale recovery via
  fixtures.
- Repo rename/transfer reconciliation by immutable repo ID via fixtures.
- PR creation call order/content via a fake GitHub client (no network).
- Materialization via a local `file://` git repository.

## What is NOT validated

- Real GitHub API responses, permissions shapes, App installation tokens,
  webhook deliveries, or actual PR creation.

A mocked client is not a live integration. This document will be updated with
recorded outcomes only after authorized credentials are available.
