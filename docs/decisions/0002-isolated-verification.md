# ADR 0002: Isolated verification execution

- Status: Accepted as a mandatory security constraint
- Date: 2026-12-01

## Context

A maintenance product eventually needs to run tests and build commands. Repository code and package lifecycle scripts are untrusted and may be malicious.

## Decision

1. Never execute repository code in the FastAPI web process or on its host.
2. Run checks only in disposable workers with a separate trust boundary.
3. Use non-root execution, read-only base images, CPU/memory/process/disk/time limits, and bounded logs.
4. Do not mount host home directories, production secrets, cloud credentials, Docker sockets, or long-lived GitHub tokens into a job.
5. Disable outbound network access by default. If dependency installation requires network access, allow only explicitly configured package registries through a controlled proxy.
6. Do not execute model-generated shell commands. Commands must come from a fixed supported check set or explicit maintainer configuration.
7. Destroy the worker and its writable filesystem after each run.
8. Treat test output and logs as untrusted data; escape them in the UI and never interpret them as instructions.

## Consequences

- Verification is a separate service, not a FastAPI endpoint that shells out locally.
- A result is not marked PASSED until the worker reports a completed command and exit code.
- The system must record environment identity, command, timestamps, exit code, timeout state, and patch fingerprint.
- Public untrusted-repository execution is blocked until the isolation boundary has been reviewed and tested.

## Not decided

This ADR does not select a specific sandbox vendor or orchestration platform.
