"""Dedicated workers entrypoint (0.6 Milestone 1).

Runs the durable background workers in a separate process from the web app:
scan worker, webhook worker, notification dispatch sweep (via scan loop),
and the verification worker. The web process enqueues verification runs
(status 202); this process claims and executes them with leases/heartbeats
so repository checks never run inside the FastAPI process.

Trust boundary: this process holds DB credentials and the encryption key
(for decrypting stored tokens it never uses during verification). The
verification executor scrubs the child environment, so check processes and
containers never receive application secrets. See docs/OPERATIONS.md.
"""
from __future__ import annotations

import os
import signal
import time

from core.db import init_db
from core.scan_worker import start_scan_worker, stop_scan_worker
from core.verification_worker import start_verification_worker, stop_verification_worker
from core.webhook_worker import start_webhook_worker, stop_webhook_worker


def main() -> None:
    init_db()
    start_scan_worker()
    start_webhook_worker()
    if os.getenv("PATCHPILOT_DISABLE_VERIFICATION_WORKER", "false").lower() not in {"1", "true", "yes"}:
        start_verification_worker()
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
        stop_verification_worker()


if __name__ == "__main__":
    main()
