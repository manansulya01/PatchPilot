# Verification Worker Architecture

Status: IMPLEMENTED + TESTED. Docker execution boundary LIVE-VALIDATED in the
0.5 cycle; this cycle re-validates via unit/integration tests (daemon may be
unavailable in the session - see docs/SECURITY_VALIDATION_0_7.md).

## Separation of responsibilities

- **API process (`app.py`)**: validates requests, enforces owner scoping and
  rate limits, enqueues `verification_runs` rows (`QUEUED`, 202 with
  `executed: false`), serves evidence. It does **not** execute checks by
  default (`PATCHPILOT_VERIFICATION_QUEUED_DEFAULT=true`). The legacy
  synchronous mode exists only when an operator explicitly disables queuing,
  and it still uses the same sandboxed executor.
- **Verification worker (`core/verification_worker.py`, entrypoint
  `scripts/verification_worker.py`)**: claims queued runs atomically,
  heartbeats a lease, executes allowlisted checks, finalizes typed results.
  A queued job with no worker stays `QUEUED` (never a false PASS).

## Queue and lease protocol

1. `enqueue_verification`: validates check name/mode, snapshots patch SHA.
2. `claim_next_verification(worker_id)`: `UPDATE ... WHERE status='QUEUED'`
   with `rowcount` arbitration (single winner); sets `RUNNING`,
   `worker_id`, `lease_expires_at`, `heartbeat_at`, `attempt_count+1`.
3. Heartbeat thread renews `lease_expires_at` every 5 s while executing
   (only for the owning worker).
4. `_finish_run`: terminal statuses (`PASSED/FAILED/TIMED_OUT/BLOCKED/ERROR/
   CANCELLED`) are idempotent - a late duplicate completion cannot overwrite.
5. `recover_stale_verifications`: expired leases return to `QUEUED` (retry)
   or `ERROR` when attempts are exhausted.
6. `cancel_verification`: `QUEUED` only -> `CANCELLED`; `RUNNING` is refused
   (409) because it holds a lease - bounded by timeout/recovery.

## Execution boundary

Checks come from a fixed allowlist (`pytest`, `python_compile`); arbitrary
commands are rejected. Execution happens in a disposable copy:

- symlink/escape refusal, file/size caps;
- patch SHA-256 re-verified before apply;
- network-none Docker container by default (cap-drop ALL,
  no-new-privileges, read-only rootfs, memory/CPU/PID/ulimit/timeout) with a
  scrubbed environment; local-copy subprocess only when explicitly enabled
  for trusted development;
- bounded output, typed timeout handling, temp-dir cleanup.

The worker process itself needs DB access, but check processes/containers
receive no application secrets, GitHub tokens, or AI credentials.

## Failure classification

`PASSED` (recorded check passed), `FAILED` (non-zero exit), `TIMED_OUT`,
`BLOCKED` (no safe backend, limits, discarded/tampered patch, symlinks),
`ERROR` (setup/apply failure), `CANCELLED`. Every record keeps the exact
command, runner kind, isolation level, exit code, duration, and patch hash.

## Known limits

- Verification is still executed synchronously by the worker thread that
  claims it (one at a time per worker); horizontal scaling = more worker
  processes against the same DB (atomic claims make this safe).
- SQLite serializes writers; PostgreSQL is recommended for many workers.
- The Docker backend needs a daemon on the worker host; the shipped app
  container does not receive a Docker socket.
