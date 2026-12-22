# Safe Lockfile Regeneration

Status per ecosystem on this host (2026-12-21). Support is claimed only for
what was actually exercised; "code path exists" is not "supported".

| Ecosystem | Tool | Status | Evidence |
|---|---|---|---|
| npm | `npm` 11.10.1 | **TESTED (real tool)** | Offline regeneration against a local `file:` dependency: lockfile rewritten, dependency diff recorded, SHA-256 computed, original untouched. Network resolution requires explicit approval. |
| uv | `uv` 0.13.12 | **PARTIAL** | Parsers + orchestration tested; real `uv lock` not validated this cycle (needs resolvable project/network or cache). |
| pnpm | `pnpm` | **BLOCKED** | Tool not installed here; parsers unit-tested only. |
| yarn | `yarn` | **BLOCKED** | Tool not installed here; parsers unit-tested only. |
| Poetry | `poetry` | **BLOCKED** | Tool not installed here; parsers unit-tested only. |
| pip-tools | `pip-compile` | **BLOCKED** | Tool not installed here; parsers unit-tested only. |

## Safety model

- Fixed allowlisted argv per ecosystem (never repository scripts); script
  execution disabled (`--ignore-scripts` where supported).
- Runs only in a disposable copy with the candidate patch applied (patch
  SHA-256 re-verified); symlink-escaping repositories refused.
- Network **disabled by default**: offline flags are appended where
  supported, and network is only allowed when the operator sets
  `PATCHPILOT_LOCKFILE_ALLOW_NETWORK=true` (the API flag can only narrow,
  never widen, that policy). Local execution additionally requires
  `PATCHPILOT_ALLOW_LOCAL_LOCKFILE=true`.
- Timeout (`PATCHPILOT_LOCKFILE_TIMEOUT_SECONDS`, default 180), bounded
  output, scrubbed child environment (no app secrets/tokens).
- Original lockfiles are never modified. The regenerated diff is stored
  with a SHA-256 and requires explicit human approval
  (`POST .../lockfile-regenerations/{id}/decision`).
- Unrelated dependency changes (anything other than the target component)
  mark the record `UNEXPECTED_CHANGES` and it cannot be approved.
- Records are owner-scoped and every action is audited.

## API

- `POST /api/repositories/{repo}/candidate-patches/{patch}/lockfile-regenerations`
  `{ecosystem?, allow_network?}` → record with `status` in
  `GENERATED | FAILED | BLOCKED | UNEXPECTED_CHANGES | TIMED_OUT`.
- `GET /api/repositories/{repo}/lockfile-regenerations[?candidate_patch_id=]`
- `GET /api/repositories/{repo}/lockfile-regenerations/{id}`
- `POST /api/repositories/{repo}/lockfile-regenerations/{id}/decision`
  `{decision: APPROVED|REJECTED}` (approval requires `GENERATED`).

## Known limitations

- Docker-based lockfile regeneration is not implemented; local execution is
  explicitly opt-in.
- Approval records intent; the approved lockfile diff is not automatically
  applied to the repository or folded into the candidate patch.
- Network-dependent resolutions are refused by default (offline only).
- Windows package-manager shims are resolved to their real executable path
  (`npm.CMD`) before execution.
