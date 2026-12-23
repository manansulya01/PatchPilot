# Lockfile Support Final (0.8)

| Ecosystem | Tool available | Status | Basis |
|---|---|---|---|
| npm | npm 11.x | **TESTED (real tool)** | Offline `file:` dependency regeneration: lockfile rewritten, diff hashed, unrelated changes rejected, approval gate, original untouched |
| uv | uv 0.13.x | **TESTED (real tool)** | Offline path-dependency regeneration: `uv.lock` updated (`local-pkg 1.0.0 → 1.1.0`), change diff validated, original untouched |
| pnpm | absent | **BLOCKED** | Fixed allowlisted argv implemented; no real-tool test possible here |
| yarn | absent | **BLOCKED** | Same |
| Poetry | absent | **BLOCKED** | Same |
| pip-tools | absent | **BLOCKED** | Same |

Safety invariants enforced for every ecosystem (tested in
`tests/test_lockfile_regeneration.py`, 8 passed): disposable copy with patch
hash re-verified, allowlisted argv (no repository scripts), `--ignore-scripts`,
offline by default, timeout, bounded output, scrubbed environment, unexpected
dependency changes rejected (`UNEXPECTED_CHANGES`, not approvable), diff
SHA-256 stored, explicit owner-scoped approval.

Support is never claimed merely because an executable exists; ecosystems are
promoted only after a real-tool run like npm's. Details:
`docs/LOCKFILE_REGENERATION.md`, `docs/LOCKFILE_SUPPORT.md`.
