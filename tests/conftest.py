import os
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _isolate_patchpilot_db(tmp_path, monkeypatch):
    db_path = tmp_path / "patchpilot-test.db"
    monkeypatch.setenv("PATCHPILOT_DB_PATH", str(db_path))
    monkeypatch.delenv("PATCHPILOT_DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("PATCHPILOT_ALLOW_REGISTRATION", "true")
    monkeypatch.setenv("PATCHPILOT_BOOTSTRAP_ADMIN_EMAIL", "")
    monkeypatch.setenv("PATCHPILOT_BOOTSTRAP_ADMIN_PASSWORD", "")
    monkeypatch.setenv("PATCHPILOT_SCAN_POLL_SECONDS", "0.05")
    monkeypatch.setenv("PATCHPILOT_SCAN_STALE_MINUTES", "30")
    monkeypatch.setenv("PATCHPILOT_SCAN_INLINE", "true")
    monkeypatch.setenv("PATCHPILOT_DISABLE_SCAN_WORKER", "true")
    monkeypatch.setenv("PATCHPILOT_DISABLE_WEBHOOK_WORKER", "true")
    monkeypatch.setenv("PATCHPILOT_DISABLE_VERIFICATION_WORKER", "true")
    # Tests drain queued verifications explicitly via the worker helpers.
    try:
        import core.config as cfg
        cfg.reset_settings_cache()
    except Exception:
        pass
    try:
        import core.store as storemod
        storemod.reset_login_rate_limits_for_tests()
    except Exception:
        pass
    try:
        import core.db as dbmod

        dbmod.DEFAULT_SQLITE_PATH = Path(str(db_path))
        dbmod.reset_db_state_for_tests()
    except Exception:
        pass
    yield
    try:
        import core.db as dbmod
        dbmod.reset_db_state_for_tests()
    except Exception:
        pass
    try:
        import core.store as storemod
        storemod.reset_login_rate_limits_for_tests()
    except Exception:
        pass
    try:
        import core.config as cfg
        cfg.reset_settings_cache()
    except Exception:
        pass