from __future__ import annotations

import logging
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from .config import get_settings
from .verification import claim_next_verification, execute_claimed_verification, heartbeat_verification, recover_stale_verifications

log = logging.getLogger(__name__)


class VerificationWorker:
    """Dedicated verification executor.

    Claims QUEUED runs atomically, heartbeats leases while executing, and
    recovers expired leases. Runs in its own process via
    scripts/verification_worker.py so the web process never executes
    repository checks itself. The worker receives no GitHub/AI credentials:
    execution uses only the scrubbed environment from core.verification.
    """

    def __init__(self, db_path: str | Path | None = None):
        self.db_path = db_path
        self.worker_id = f"verify-{uuid.uuid4().hex[:12]}"
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._wake = threading.Event()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run_loop, name=f"patchpilot-verify-{self.worker_id}", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=timeout)

    def wake(self) -> None:
        self._wake.set()

    def health(self) -> dict[str, Any]:
        return {
            "worker_id": self.worker_id,
            "alive": bool(self._thread and self._thread.is_alive()),
            "stopped": self._stop.is_set(),
        }

    def run_once(self) -> bool:
        recover_stale_verifications(db_path=self.db_path)
        claimed = claim_next_verification(self.worker_id, db_path=self.db_path)
        if not claimed:
            return False
        stop = threading.Event()
        hb = threading.Thread(target=self._heartbeat_loop, args=(claimed["id"], stop), daemon=True)
        hb.start()
        try:
            execute_claimed_verification(claimed, worker_id=self.worker_id, db_path=self.db_path)
        except Exception:
            log.exception("verification execution failed for run %s", claimed.get("id"))
        finally:
            stop.set()
            hb.join(timeout=1.0)
        return True

    def drain(self, max_jobs: int = 25) -> int:
        n = 0
        for _ in range(max(0, int(max_jobs))):
            if not self.run_once():
                break
            n += 1
        return n

    def _run_loop(self) -> None:
        while not self._stop.is_set():
            try:
                worked = self.run_once()
            except Exception:
                log.exception("verification worker loop error")
                worked = False
            if not worked:
                poll = max(0.05, float(get_settings().verification_worker_poll_seconds))
                self._wake.wait(timeout=poll)
                self._wake.clear()

    def _heartbeat_loop(self, run_id: str, stop_event: threading.Event) -> None:
        while not stop_event.wait(timeout=5.0):
            try:
                heartbeat_verification(run_id, self.worker_id, db_path=self.db_path)
            except Exception:
                log.exception("verification heartbeat failed for run %s", run_id)


_WORKER: VerificationWorker | None = None


def get_verification_worker() -> VerificationWorker:
    global _WORKER
    if _WORKER is None:
        _WORKER = VerificationWorker()
    return _WORKER


def start_verification_worker() -> VerificationWorker:
    worker = get_verification_worker()
    worker.start()
    return worker


def stop_verification_worker() -> None:
    global _WORKER
    if _WORKER is not None:
        _WORKER.stop()
        _WORKER = None


def verification_worker_health() -> dict[str, Any]:
    return get_verification_worker().health()
