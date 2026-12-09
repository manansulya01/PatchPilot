from fastapi.testclient import TestClient

from app import app


def _auth(client, email="plan@example.com", password="password123"):
    r = client.post("/api/auth/register", json={"email": email, "password": password})
    if r.status_code == 400 and "already registered" in r.text.lower():
        r = client.post("/api/auth/login", json={"email": email, "password": password})
    data = r.json()
    return {"Authorization": f"Bearer {data['token']}"}, data["user"]


def _repo_with_scan(c, headers, tmp_path):
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    (repo_dir / "requirements.txt").write_text("requests==2.31.0\n", encoding="utf-8")
    r = c.post("/api/repositories", json={"name": "r", "path": str(repo_dir)}, headers=headers)
    repo_id = r.json()["id"]
    r = c.post(f"/api/repositories/{repo_id}/scans", json={"check_updates": False}, headers=headers)
    assert r.status_code == 202
    findings = c.get(f"/api/repositories/{repo_id}/findings?limit=200", headers=headers).json()["items"]
    assert findings
    return repo_id, findings[0]["finding_key"]


def _insert_finding(repo_id, key, **overrides):
    from datetime import datetime, timezone

    from core.db import db_session
    from core.models import Finding

    values = dict(
        category="OUTDATED_DEPENDENCY",
        title="Outdated dependency: requests",
        description="requests is outdated.",
        affected_component="requests",
        ecosystem="pypi",
        installed_version="2.31.0",
        target_version="2.32.3",
        severity="HIGH",
        confidence="HIGH",
        evidence_json=[],
        source_files_json=["requirements.txt"],
        explanation="",
        recommended_action="Update requests.",
        verification_status="NOT_RUN",
        status="OPEN",
        advisory_ids_json=[],
        tags_json=[],
        latest_scan_id=None,
        raw_json={},
    )
    values.update(overrides)
    now = datetime.now(timezone.utc)
    with db_session() as session:
        session.add(Finding(id=f"fnd_{key}", repository_id=repo_id, finding_key=key, first_detected_at=now, last_detected_at=now, **values))
    return key


def test_repair_plan_created_for_scan_finding(tmp_path):
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id, key = _repo_with_scan(c, headers, tmp_path)
    r = c.post(f"/api/repositories/{repo_id}/findings/{key}/repair-plans", json={}, headers=headers)
    assert r.status_code == 201, r.text
    plan = r.json()
    assert plan["finding_key"] == key
    assert plan["status"] == "DRAFT"
    assert plan["strategy"] in {"dependency_update", "config_review", "manual_review"}
    assert plan["verification_status"] == "NOT_RUN"
    assert plan["steps"]
    assert plan["checks"]
    assert all(ch["status"] == "NOT_RUN" for ch in plan["checks"])

    r = c.get(f"/api/repositories/{repo_id}/repair-plans?finding_key={key}", headers=headers)
    assert r.status_code == 200
    assert r.json()["total"] >= 1
    r = c.get(f"/api/repositories/{repo_id}/repair-plans/{plan['id']}", headers=headers)
    assert r.status_code == 200
    assert r.json()["id"] == plan["id"]


def test_repair_plan_dependency_update_actionable(tmp_path):
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id, _ = _repo_with_scan(c, headers, tmp_path)
    key = _insert_finding(repo_id, "dep-actionable")
    r = c.post(f"/api/repositories/{repo_id}/findings/{key}/repair-plans", json={}, headers=headers)
    assert r.status_code == 201, r.text
    plan = r.json()
    assert plan["strategy"] == "dependency_update"
    assert plan["actionable"] is True
    assert plan["blockers"] == []
    assert any("2.31.0" in s["text"] and "2.32.3" in s["text"] for s in plan["steps"])


def test_repair_plan_missing_target_is_manual_review_with_blockers(tmp_path):
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id, _ = _repo_with_scan(c, headers, tmp_path)
    key = _insert_finding(repo_id, "dep-ambiguous", target_version=None)
    r = c.post(f"/api/repositories/{repo_id}/findings/{key}/repair-plans", json={}, headers=headers)
    assert r.status_code == 201, r.text
    plan = r.json()
    assert plan["strategy"] == "manual_review"
    assert plan["actionable"] is False
    assert plan["blockers"]


def test_repair_plan_links_latest_investigation(tmp_path):
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id, key = _repo_with_scan(c, headers, tmp_path)
    inv = c.post(f"/api/repositories/{repo_id}/findings/{key}/investigations", headers=headers)
    assert inv.status_code == 201
    r = c.post(f"/api/repositories/{repo_id}/findings/{key}/repair-plans", json={"investigation_id": inv.json()["id"]}, headers=headers)
    assert r.status_code == 201, r.text
    assert r.json()["investigation_id"] == inv.json()["id"]


def test_repair_plan_not_found_and_owner_scope(tmp_path):
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id, key = _repo_with_scan(c, headers, tmp_path)
    plan = c.post(f"/api/repositories/{repo_id}/findings/{key}/repair-plans", json={}, headers=headers).json()

    other_headers, _ = _auth(c, "plan-other@example.com")
    r = c.get(f"/api/repositories/{repo_id}/repair-plans/{plan['id']}", headers=other_headers)
    assert r.status_code == 404

    r = c.post(f"/api/repositories/{repo_id}/findings/no-such-key/repair-plans", json={}, headers=headers)
    assert r.status_code == 404
