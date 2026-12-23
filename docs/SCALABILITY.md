# Scalability Assessment

Measured locally (`scripts/benchmark.py`, details in `docs/PERFORMANCE.md`):
scanner inventory ~0.6 ms (2 deps) / ~1.6 ms median (200 deps + 500-line
module) in-process; API reads ~37–40 ms via TestClient on this host. These
are fixture-scale numbers on one machine — **not** load-test results and not
a capacity claim.

## Current bottlenecks (measured or structural)

1. **Single-process workers**: scan + webhook workers are in-process threads;
   verification runs synchronously in the web request. Fine for
   single-operator/small-team loads; latency grows with concurrent verifications.
2. **SQLite writer serialization**: atomic conditional-UPDATE claims prevent
   double-processing, but SQLite still serializes writers. Use PostgreSQL
   (`PATCHPILOT_DATABASE_URL`) for concurrent workers.
3. **Per-process rate limiting**: login/register limiters are in-memory.
   Multi-process deployments need a shared store (documented MED-6).
4. **Process-global model config**: one connection for all users (MED-4).
5. **Verification copy cost**: bounded (5000 files / 200 MiB) but copying is
   O(repo size) per run; large repos dominate verification latency.

## What to do when measured limits are hit (in order)

1. Move to PostgreSQL + pooled connections (`pool_pre_ping` already set).
2. Run multiple worker processes against the shared DB (atomic claims make
   this safe); keep the web process lean.
3. Split verification execution into the dedicated worker process
   (`scripts/verification_worker.py`) with a queued dispatch loop — topology
   and permissions documented in `docs/OPERATIONS.md`; execution split is the
   tracked follow-up, not yet shipped.
4. Only then consider Redis/external queues — justified by measurements, not
   by default. No distributed complexity today.

## Explicit non-goals / non-claims

No HA, no multi-node claim, no invented throughput numbers. Re-run
`scripts/benchmark.py` on target hardware before capacity decisions.
