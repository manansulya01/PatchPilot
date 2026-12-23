from __future__ import annotations

import logging
import threading
import uuid
from pathlib import Path
from typing import Any

from .config import get_settings
from .github_store import claim_due_webhook_deliveries, process_webhook_delivery, recover_stale_webhook_deliveries

log = logging.getLogger(__name__)


class WebhookWorker:
    def __init__(self, db_path: str | Path | None = None):
        self.db_path = db_path
        self.worker_id = f"webhook-{uuid.uuid4().hex[:12]}"
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._wake = threading.Event()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run_loop, name=f"patchpilot-webhook-{self.worker_id}", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=timeout)

    def wake(self) -> None:
        self._wake.set()

    def run_once(self) -> bool:
        deliveries = claim_due_webhook_deliveries(db_path=self.db_path)
        if not deliveries:
            return False
        worked = False
        for delivery in deliveries:
            try:
                result = process_webhook_delivery(
                    delivery["id"],
                    delivery["delivery_id"],
                    delivery["event"],
                    delivery["signature_valid"],
                    delivery["payload"],
                    db_path=self.db_path,
                    allow_claim=False,
                )
                worked = True
            except Exception:
                log.exception("webhook delivery processing error: %s", delivery.get("delivery_id"))
        return worked

    def drain(self, max_deliveries: int = 25) -> int:
        n = 0
        for _ in range(max_deliveries):
            if not self.run_once():
                break
            n += 1
        return n

    def _run_loop(self) -> None:
        while not self._stop.is_set():
            try:
                recover_stale_webhook_deliveries(db_path=self.db_path)
                worked = self.run_once()
            except Exception:
                log.exception("webhook worker loop error")
                worked = False
            if not worked:
                poll = max(0.05, float(get_settings().webhook_job_poll_seconds))
                self._wake.wait(timeout=poll)
                self._wake.clear()


_WEBHOOK_WORKER: WebhookWorker | None = None


def get_webhook_worker() -> WebhookWorker:
    global _WEBHOOK_WORKER
    if _WEBHOOK_WORKER is None:
        _WEBHOOK_WORKER = WebhookWorker()
    return _WEBHOOK_WORKER


def start_webhook_worker() -> WebhookWorker:
    worker = get_webhook_worker()
    worker.start()
    return worker


def stop_webhook_worker() -> None:
    global _WEBHOOK_WORKER
    if _WEBHOOK_WORKER is not None:
        _WEBHOOK_WORKER.stop()
        _WEBHOOK_WORKER = None
