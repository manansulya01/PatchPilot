import os
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _isolate_patchpilot_db(tmp_path, monkeypatch):
    db_path = tmp_path / "patchpilot-test.db"
    monkeypatch.setenv("PATCHPILOT_DB_PATH", str(db_path))
    monkeypatch.delenv("PATCHPILOT_DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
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