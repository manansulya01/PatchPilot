import os
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _isolate_patchpilot_db(tmp_path, monkeypatch):
    db_path = tmp_path / "patchpilot-test.db"
    monkeypatch.setenv("PATCHPILOT_DB_PATH", str(db_path))
    # Reset core.db initialization cache for this test db path.
    try:
        import core.db as dbmod

        dbmod.DEFAULT_DB_PATH = Path(str(db_path))
        dbmod._INITIALIZED.clear()
        dbmod._INITIALIZING.clear()
    except Exception:
        pass
    yield