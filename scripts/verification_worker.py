"""Dedicated verification worker entrypoint (Milestone P2).

Runs the durable webhook/scan workers is NOT this module's job — this entrypoint
exists so deployments can run verification-heavy workloads in a separate
process/container from the web app (see docs/DEPLOYMENT.md topologies).

Current behavior: starts the scan + webhook background workers and blocks
until SIGINT/SIGTERM. Verification execution itself is still invoked
synchronously by the web process through core.verification; splitting job
execution into this process is a documented follow-up (docs/SCALABILITY.md)
requiring a queued verification_runs dispatch loop. This entrypoint is
shipped so the topology, permissions, and health surface exist and are
tested before the execution split lands.
"""
from __future__ import annotations

import os
import signal
import time

from core.db import init_db
from core.scan_worker import start_scan_worker, stop_scan_worker
from core.webhook_worker import start_webhook_worker, stop_webhook_worker


def main() -> None:
    init_db()
    start_scan_worker()
    start_webhook_worker()
    stop_event = {"stop": False}

    def _handle(signum, frame):  # noqa: ARG001
        stop_event["stop"] = True

    signal.signal(signal.SIGINT, _handle)
    try:
        signal.signal(signal.SIGTERM, _handle)
    except (ValueError, OSError):
        pass
    poll = float(os.getenv("PATCHPILOT_WORKER_POLL_SECONDS", "1") or 1)
    try:
        while not stop_event["stop"]:
            time.sleep(max(0.1, poll))
    finally:
        stop_scan_worker()
        stop_webhook_worker()


if __name__ == "__main__":
    main()
