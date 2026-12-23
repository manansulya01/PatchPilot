# Lockfile Support (0.7)

Per-ecosystem status. Only ecosystems exercised with their real tool are
called supported; see `docs/LOCKFILE_REGENERATION.md` for the safety model.

| Ecosystem | Tool in this env | Status | Notes |
|---|---|---|---|
| npm | npm 11.x | **TESTED (real tool)** | Offline regeneration with a local `file:` dependency; Windows `.CMD` shim resolved explicitly |
| uv | uv 0.13.x | **TESTED (real tool)** | Offline regeneration with a local path dependency: `uv.lock` rewritten, `local-pkg 1.0.0 → 1.1.0` diff validated, original untouched |
| pnpm | absent | **BLOCKED** | Fixed allowlisted argv implemented; cannot be validated here |
| yarn | absent | **BLOCKED** | Same |
| Poetry | absent | **BLOCKED** | Same |
| pip-tools | absent | **BLOCKED** | Same |

## Why "installed" is not "supported"

Support requires a real run producing a lockfile diff that is validated
(hash, dependency diff, unexpected-change rejection) and approvable. Installing
a tool alone does not satisfy that. Ecosystems are promoted only after a real
test like npm's.

## Requirements enforced in code

- Fixed argv (never repository scripts), `--ignore-scripts` where supported.
- Disposable copy with the candidate patch applied; original untouched.
- Patch SHA-256 re-verified; symlink-escaping repos refused.
- Network disabled by default (offline flags); network only with
  `PATCHPILOT_LOCKFILE_ALLOW_NETWORK=true` (API cannot widen it).
- Local execution requires `PATCHPILOT_ALLOW_LOCAL_LOCKFILE=true`.
- Timeout, bounded output, scrubbed env.
- Unrelated dependency changes → `UNEXPECTED_CHANGES` (not approvable).
- Stored diff + SHA-256; explicit human approval before use.

## Next steps

Provision pnpm/yarn/Poetry/pip-tools in a disposable environment (network
needed for installs), add representative fixtures, and promote each only after
a passing real-tool run.
