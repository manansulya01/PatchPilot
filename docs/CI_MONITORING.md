# CI Monitoring

Evidence-driven ingestion of GitHub Actions failures with regression history.

## What is confirmed vs inferred

- **Confirmed (fact):** the GitHub `workflow_run` webhook payload (workflow,
  run id/attempt, branch, head SHA, conclusion, URL), recorded durably after
  HMAC signature verification and delivery dedupe.
- **Inferred (heuristic, labelled):** failure classification and correlation
  to findings, derived from **bounded, redacted** log text. The API always
  returns `classification_basis: "inferred"` and a note; inference never
  overrides the confirmed conclusion.
- **Never:** automatic repository modification in response to CI failures
  (no scans, patches, or branches are created by ingestion).

## Flow

1. GitHub delivers `workflow_run` (completed). `POST /api/webhooks/github`
   verifies the signature, dedupes the delivery, and
   `ingest_workflow_run_event` records failures (`failure`, `timed_out`,
   `startup_failure`, `action_required`). Unique key:
   `(github_repo_id, run_id, run_attempt)`.
2. A repo link (`github_repo_id`) maps the failure to the owner's local
   repository; unlinked failures are stored without a repository and are not
   exposed to users.
3. `POST /api/repositories/{repo}/ci-failures/{id}/logs` fetches the run log
   archive with the owner's GitHub token: bounded (5 MiB download, 8k excerpt),
   redacted (tokens, bearer headers, credential URLs, password/token
   assignments, private keys), then re-classifies and correlates.
4. `GET /api/repositories/{repo}/ci-regressions` groups failures per workflow
   (count, first/last seen, latest SHA, classifications, linked findings,
   `recurring` flag).

## Classification (inferred)

`TEST_FAILURE`, `IMPORT_ERROR`, `DEPENDENCY_RESOLUTION`, `LINT_OR_TYPE`,
`TIMEOUT`, `BUILD_ERROR`, `UNKNOWN` — first matching pattern over the redacted
log. Basis is always recorded.

## Correlation (inferred)

When a finding's `affected_component` (first word, normalized, >2 chars)
appears in the redacted log, that finding key is linked with
`correlation_basis: "component_mention_in_log"`. This is a lead for a human,
not a confirmed cause.

## Endpoints

- `GET /api/repositories/{repo}/ci-failures` (paginated)
- `GET /api/repositories/{repo}/ci-failures/{id}`
- `POST /api/repositories/{repo}/ci-failures/{id}/logs`
- `GET /api/repositories/{repo}/ci-regressions`

All owner-scoped; ingestion is audited via webhook delivery records and log
fetching via `ci_failure.logs_fetched`.

## Configuration

- Requires `PATCHPILOT_GITHUB_WEBHOOK_SECRET` and a webhook subscribed to
  `workflow_run` events.
- Log fetching requires an active stored GitHub connection token with Actions
  read permission.

## Validation status

- Ingest/dedupe/owner-scope/no-mutation: TESTED with signed fixture webhooks.
- Classification/redaction/correlation: TESTED with fixture logs.
- Log archive fetch: MOCK-VALIDATED (MockTransport zip archive); live GitHub
  log download BLOCKED on credentials.
- Live end-to-end webhook delivery: BLOCKED (see GITHUB_LIVE_VALIDATION.md).
