# ADR 0003: Evidence and verification states

- Status: Accepted for product reporting
- Date: 2026-12-01

## Context

AI-generated explanations, static inventory, heuristic checks, and executed tests are different kinds of evidence. Combining them into one confidence score would hide important limitations.

## Decision

Keep facts, hypotheses, and execution evidence separate.

### Source facts

Facts directly read from repository files or trusted provider APIs. Each fact should retain its source path or provider reference and observation timestamp.

### Model hypotheses

Explanations, impact assessments, and repair suggestions produced by a model. Label them as generated suggestions, retain the model identifier, and never present them as verified facts.

### Static checks

Deterministic checks that inspect data without executing repository code. Record the check name, version, inputs, findings, and limitations. A clean static check is not proof of safety or correctness.

### Verification states

Use only these execution states:

- `NOT RUN`: no check has been executed.
- `QUEUED`: an approved check is waiting to start.
- `RUNNING`: a worker has started the check.
- `PASSED`: all recorded checks completed with exit code zero.
- `FAILED`: a check completed with a non-zero exit code.
- `TIMED OUT`: a configured execution limit was reached.
- `BLOCKED`: policy or safety controls prevented execution.
- `ERROR`: the runner failed before a trustworthy result was produced.

A model saying that a patch should work never changes the verification state.

## Provenance

Bind every repair proposal and verification result to the exact repository revision and patch SHA-256. Store command, environment/runtime identity, timestamps, exit code, and bounded logs for executed checks.

## Consequences

- UI labels must describe the evidence source.
- Missing evidence remains unknown; it is not inferred as success.
- A passed test suite means only that the recorded checks passed in the recorded environment.
