# Isolated Verification (Milestone 9)

Verification runs only allowlisted checks (`pytest`, `python_compile`) against a
candidate patch. Arbitrary commands from API clients, models, or repository
metadata are never executed.

## Safety model

- The repository is copied to a disposable temporary directory (symlinks and
  oversized trees are refused; `.git`, `.venv`, `node_modules`, and caches are
  excluded). The candidate patch is applied only inside that copy
  (`mode=patched`); `mode=baseline` runs the same check without the patch so a
  regression test can be shown failing before and passing after.
- The source working tree is never modified by verification.
- The child environment is constructed from an allowlist (`PATH`, `SystemRoot`,
  temp/home pointed at the disposable root). PatchPilot secrets and tokens from
  the server environment are not passed to checks.
- Output is captured with a wall-clock timeout
  (`PATCHPILOT_VERIFICATION_TIMEOUT_SECONDS`, default 120, range 1-600) and
  stored bounded (first 8000 characters per stream, truncation flagged).
- Every run records check name, mode, exact command, runner kind, isolation
  level, patch SHA-256, exit code, timeout state, duration, environment
  snapshot, and bounded stdout/stderr.

## Backends (`PATCHPILOT_VERIFICATION_BACKEND=auto|docker|local`)

- **docker** (preferred when available): ephemeral `docker run --rm` container
  with `--network none`, memory/CPU/PID limits, `--cap-drop ALL`,
  `no-new-privileges`, read-only rootfs with a `/tmp` tmpfs, and only the
  disposable copy mounted. Image is `PATCHPILOT_VERIFICATION_IMAGE`
  (default `python:3.12-slim`; the image must contain the check tooling, e.g.
  pytest). Containers are removed on completion and killed on timeout.
- **local**: the same disposable-copy flow executed as a subprocess on this
  host. This is **not** container isolation and is refused unless
  `PATCHPILOT_ALLOW_LOCAL_VERIFICATION=true`. It exists for local development
  and PatchPilot's own test fixtures with trusted repositories.
- **auto**: docker if available, otherwise local if explicitly allowed,
  otherwise the run is recorded as `BLOCKED` with the reason.

## Evidence semantics

Statuses are typed: `QUEUED`, `RUNNING`, `PASSED`, `FAILED`, `TIMED_OUT`,
`BLOCKED`, `ERROR`. A `PASSED` result means only that the recorded check
passed in the recorded environment for the exact patch hash; it does not
prove the patch is bug-free or secure. Discarded patches and patches whose
recorded apply validation failed are refused (`BLOCKED`).

## Known limitations

- Docker backend runs as the image's default user unless
  `PATCHPILOT_VERIFICATION_CONTAINER_USER` is set (e.g. `65534:65534`), inside
  an ephemeral, network-less container; a sandbox escape review is still
  required before enabling untrusted public repositories.
- No dependency installation inside verification environments (the Docker
  image must ship the tooling; the local backend uses the server venv).

## Durable worker queue (0.6)

- `POST .../verifications` validates the payload and enqueues a durable
  `QUEUED` run (202, `executed: false`). Set
  `PATCHPILOT_VERIFICATION_QUEUED_DEFAULT=false` for the legacy synchronous
  behavior.
- The dedicated verification worker (`core/verification_worker.py`, started
  by `scripts/verification_worker.py`) claims runs atomically with a
  conditional UPDATE, heartbeats a lease while executing, and requeues
  expired leases (max attempts, then `ERROR`). Completion is idempotent:
  terminal runs are never overwritten by late duplicates.
- Worker health: `GET /api/workers/verification/health` (authenticated).
- Env: `PATCHPILOT_VERIFICATION_WORKER_POLL_SECONDS`, `_LEASE_SECONDS`,
  `_QUEUED_DEFAULT`, `PATCHPILOT_DISABLE_VERIFICATION_WORKER`.
- Tests drain the queue explicitly (`get_verification_worker().drain()`).
