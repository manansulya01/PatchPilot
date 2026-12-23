from __future__ import annotations

import logging
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from .config import get_settings
from .store import claim_next_queued_scan, complete_scan, fail_scan, heartbeat_scan, recover_stale_scans

log = logging.getLogger(__name__)


class ScanWorker:
    def __init__(self, db_path: str | Path | None = None):
        self.db_path = db_path
        self.worker_id = f"worker-{uuid.uuid4().hex[:12]}"
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._wake = threading.Event()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run_loop, name=f"patchpilot-scan-{self.worker_id}", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=timeout)

    def wake(self) -> None:
        self._wake.set()

    def run_once(self) -> bool:
        job = claim_next_queued_scan(self.worker_id, db_path=self.db_path)
        if not job:
            return False
        self._process_job(job)
        return True

    def drain(self, max_jobs: int = 50) -> int:
        n = 0
        for _ in range(max_jobs):
            if not self.run_once():
                break
            n += 1
        return n

    def _run_loop(self) -> None:
        while not self._stop.is_set():
            try:
                recover_stale_scans(db_path=self.db_path)
                try:
                    from .maintenance import schedule_due_scans
                    schedule_due_scans(db_path=self.db_path)
                except Exception:
                    log.exception("scheduled scan sweep failed")
                try:
                    from .notifications import dispatch_pending_notifications
                    dispatch_pending_notifications(limit=5, db_path=self.db_path)
                except Exception:
                    log.exception("pending notification dispatch failed")
                worked = self.run_once()
            except Exception:
                log.exception("scan worker loop error")
                worked = False
            if not worked:
                poll = max(0.05, float(get_settings().scan_job_poll_seconds))
                self._wake.wait(timeout=poll)
                self._wake.clear()

    def _process_job(self, job: dict[str, Any]) -> None:
        scan_id = job["scan_id"]
        repo_path = job.get("repo_path")
        if not repo_path:
            fail_scan(scan_id, "Repository path missing for scan job.", db_path=self.db_path)
            return
        hb_stop = threading.Event()
        hb_thread = threading.Thread(target=self._heartbeat_loop, args=(scan_id, hb_stop), daemon=True)
        hb_thread.start()
        try:
            from .scan_service import run_repository_scan
            params = job.get("params") or {}
            run_repository_scan(
                scan_id, repo_path, db_path=self.db_path,
                check_updates=bool(params.get("check_updates", False)),
                max_update_checks=int(params.get("max_update_checks", 100)),
            )
        except Exception as exc:
            log.exception("scan job failed: %s", scan_id)
            try:
                fail_scan(scan_id, f"{type(exc).__name__}: {exc}", db_path=self.db_path)
            except Exception:
                log.exception("failed to mark scan as failed: %s", scan_id)
        finally:
            hb_stop.set()
            hb_thread.join(timeout=1.0)

    def _heartbeat_loop(self, scan_id: str, stop_event: threading.Event) -> None:
        while not stop_event.wait(timeout=5.0):
            try:
                heartbeat_scan(scan_id, self.worker_id, db_path=self.db_path)
            except Exception:
                log.exception("heartbeat failed for scan %s", scan_id)


_WORKER: ScanWorker | None = None


def get_scan_worker() -> ScanWorker:
    global _WORKER
    if _WORKER is None:
        _WORKER = ScanWorker()
    return _WORKER


def start_scan_worker() -> ScanWorker:
    worker = get_scan_worker()
    worker.start()
    return worker


def stop_scan_worker() -> None:
    global _WORKER
    if _WORKER is not None:
        _WORKER.stop()
        _WORKER = None
