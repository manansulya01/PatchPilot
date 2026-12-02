import shutil
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from app import app


def _auth(client, email="bk@example.com", password="password123"):
    r = client.post("/api/auth/register", json={"email": email, "password": password})
    if r.status_code == 400 and "already registered" in r.text.lower():
        r = client.post("/api/auth/login", json={"email": email, "password": password})
    data = r.json()
    return {"Authorization": f"Bearer {data['token']}"}, data["user"]


def test_sqlite_backup_and_restore(tmp_path, monkeypatch):
    # create a DB, back it up, corrupt/modify, restore
    db = tmp_path / "live.db"
    backup = tmp_path / "backup.db"
    monkeypatch.setenv("PATCHPILOT_DB_PATH", str(db))
    monkeypatch.delenv("PATCHPILOT_DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    import core.config as cfgmod, core.db as dbmod
    cfgmod.reset_settings_cache(); dbmod.reset_db_state_for_tests()
    dbmod.init_db(db)
    c = TestClient(app)
    headers, user = _auth(c)
    repo_dir = tmp_path / "repo"; repo_dir.mkdir()
    (repo_dir / "requirements.txt").write_text("requests==2.31.0\n", encoding="utf-8")
    r = c.post("/api/repositories", json={"name": "r", "path": str(repo_dir)}, headers=headers)
    assert r.status_code == 201
    shutil.copy2(db, backup)

    # delete repo
    repo_id = r.json()["id"]
    c.delete(f"/api/repositories/{repo_id}", headers=headers)
    assert c.get(f"/api/repositories/{repo_id}", headers=headers).status_code == 404

    # restore
    dbmod.reset_db_state_for_tests()
    shutil.copy2(backup, db)
    dbmod.reset_db_state_for_tests()
    dbmod.init_db(db)
    c2 = TestClient(app)
    # login with same user should work (user in backup)
    r = c2.post("/api/auth/login", json={"email": "bk@example.com", "password": "password123"})
    assert r.status_code == 200
    headers2 = {"Authorization": f"Bearer {r.json()['token']}"}
    r = c2.get(f"/api/repositories/{repo_id}", headers=headers2)
    assert r.status_code == 200
    dbmod.reset_db_state_for_tests(); cfgmod.reset_settings_cache()
