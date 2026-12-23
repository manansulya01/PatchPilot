# Release Notes Draft — PatchPilot 0.8.0

_Release candidate. Not tagged or published; requires owner authorization._

## Highlights

- **Verification workers** run in their own process with a durable leased
  queue: atomic claims, heartbeats, crash recovery, retries, cancellation,
  and idempotent completion. The API queues verification (202) and never
  reports a result while a job is still queued.
- **Secure sign-in** for the web UI: httpOnly `SameSite=Strict` session
  cookies with CSRF protection. API clients keep using Bearer tokens.
- **Per-user AI provider settings** (encrypted at rest) instead of one
  shared process configuration.
- **Shared rate limiting** across processes (database-backed) for login,
  registration, AI calls, webhooks, and job queues.
- **Safe lockfile regeneration** with allowlisted commands, offline
  defaults, unexpected-change rejection, and human approval (npm validated
  with the real tool).
- **CI failure intelligence**: workflow failures are ingested with redacted,
  bounded logs; classification and correlation are explicitly labelled as
  inferred, never confirmed root causes.
- **Better constraint detection**: unparseable manifest constraints now
  produce a deterministic finding.

## Upgrade notes (from 0.5.x)

- **Behavior change:** `/api/config*` and `/api/analyze` require
  authentication (already true since 0.5.0); browser users now sign in and
  receive cookies; old browser tokens are discarded.
- No schema changes in 0.8.0 (migrations remain 0001–0016).
- Back up the DB and the encryption key before upgrading.

## Known limitations

Live GitHub validation, PostgreSQL live validation of the newest
migrations, and Docker sandbox re-validation remain pending in constrained
environments; see `docs/RELEASE_READINESS.md`. No HA claim; no independent
penetration test has been performed.
