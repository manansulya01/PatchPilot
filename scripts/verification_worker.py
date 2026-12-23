"""Dedicated verification-worker entrypoint (0.7).

Runs ONLY the verification worker in its own process, separate from the
FastAPI app. The web process enqueues verification runs (202, QUEUED);
this process claims them atomically with leases, heartbeats while
executing, and recovers expired leases.

Trust boundary: this process holds DB credentials and the encryption key of
its deployment, but verification execution scrubs the child environment so
check processes/containers never receive application secrets, GitHub tokens,
or AI credentials. Repository content is treated as untrusted: disposable
copies only, symlink escapes refused, patch SHA-256 re-verified before
apply, and only allowlisted checks run. See
docs/VERIFICATION_WORKER_ARCHITECTURE.md.
"""
from __future__ import annotations

import os
import signal
import time

from core.db import init_db
from core.verification_worker import start_verification_worker, stop_verification_worker


def main() -> None:
    init_db()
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
        stop_verification_worker()


if __name__ == "__main__":
    main()
