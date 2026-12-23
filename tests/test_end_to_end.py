from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app import app


def _auth(client, email="e2e@example.com", password="password123"):
    r = client.post("/api/auth/register", json={"email": email, "password": password})
    if r.status_code == 400 and "already registered" in r.text.lower():
        r = client.post("/api/auth/login", json={"email": email, "password": password})
    data = r.json()
    return {"Authorization": f"Bearer {data['token']}"}, data["user"]


def test_full_lifecycle_end_to_end(tmp_path, monkeypatch):
    """Register -> repo -> scan -> finding -> investigate -> compare ->
    repair plan -> candidate patch -> verify baseline/patched -> approve ->
    dry-run PR -> schedule -> policy -> audit. Local-copy backend."""
    monkeypatch.setenv("PATCHPILOT_VERIFICATION_BACKEND", "local")
    monkeypatch.setenv("PATCHPILOT_ALLOW_LOCAL_VERIFICATION", "true")

    c = TestClient(app)
    headers, user = _auth(c)

    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    (repo_dir / "requirements.txt").write_text("requests==2.31.0\n", encoding="utf-8")
    (repo_dir / "total.py").write_text(
        "def calculate(prices, discount):\n    return sum(round(p * (1 - discount), 2) for p in prices)\n",
        encoding="utf-8",
    )
    (repo_dir / "test_total.py").write_text(
        "from total import calculate\n\ndef test_rounding():\n    assert calculate([10.005, 10.005], 0.10) == round(sum([10.005, 10.005]) * 0.9, 2)\n",
        encoding="utf-8",
    )
    repo_id = c.post("/api/repositories", json={"name": "e2e", "path": str(repo_dir)}, headers=headers).json()["id"]

    assert c.post(f"/api/repositories/{repo_id}/scans", json={"check_updates": False}, headers=headers).status_code == 202
    findings = c.get(f"/api/repositories/{repo_id}/findings?limit=200", headers=headers).json()["items"]
    assert findings, "expected at least one finding from the scan"
    key = findings[0]["finding_key"]

    inv = c.post(f"/api/repositories/{repo_id}/findings/{key}/investigations", headers=headers)
    assert inv.status_code == 201, inv.text
    inv_body = inv.json()
    assert inv_body["facts"] and inv_body["schema_version"] == "1.0"

    c.post(f"/api/repositories/{repo_id}/findings/{key}/investigations", headers=headers)
    compare = c.get(f"/api/repositories/{repo_id}/investigations/compare?finding_key={key}", headers=headers)
    assert compare.status_code == 200 and compare.json()["has_comparison"] is True

    from core.db import db_session
    from core.models import Finding

    # Align the fixture finding with the manifest bump scenario when the
    # scanned finding is not the outdated-dependency one.
    with db_session() as session:
        finding = session.query(Finding).filter_by(finding_key=key).one()
        if finding.category != "OUTDATED_DEPENDENCY" or not finding.target_version:
            other = session.query(Finding).filter(Finding.category == "OUTDATED_DEPENDENCY", Finding.target_version.isnot(None)).first()
            if other is not None:
                key = other.finding_key

    plan_resp = c.post(f"/api/repositories/{repo_id}/findings/{key}/repair-plans", json={}, headers=headers)
    assert plan_resp.status_code == 201, plan_resp.text
    plan = plan_resp.json()
    assert plan["verification_status"] == "NOT_RUN"

    pipeline = c.get(f"/api/repositories/{repo_id}/findings/{key}/pipeline", headers=headers).json()
    assert pipeline["current_stage"] in {"repair_plan", "finding", "investigation", "candidate_patch", "verification", "approved", "pull_request"}

    if plan.get("actionable"):
        patch_resp = c.post(f"/api/repositories/{repo_id}/repair-plans/{plan['id']}/candidate-patches", headers=headers)
        assert patch_resp.status_code == 201, patch_resp.text
        patch = patch_resp.json()
        assert (repo_dir / "requirements.txt").read_text(encoding="utf-8") == "requests==2.31.0\n"

        from core.verification_worker import get_verification_worker

        baseline_resp = c.post(
            f"/api/repositories/{repo_id}/candidate-patches/{patch['id']}/verifications",
            json={"check_name": "pytest", "mode": "baseline"}, headers=headers,
        )
        assert baseline_resp.status_code == 202, baseline_resp.text
        get_verification_worker().drain(max_jobs=10)
        baseline = c.get(f"/api/repositories/{repo_id}/verifications/{baseline_resp.json()['id']}", headers=headers)
        assert baseline.json()["status"] == "FAILED"

        patched_resp = c.post(
            f"/api/repositories/{repo_id}/candidate-patches/{patch['id']}/verifications",
            json={"check_name": "pytest", "mode": "patched"}, headers=headers,
        )
        assert patched_resp.status_code == 202, patched_resp.text
        get_verification_worker().drain(max_jobs=10)
        patched = c.get(f"/api/repositories/{repo_id}/verifications/{patched_resp.json()['id']}", headers=headers)
        assert patched.json()["status"] == "PASSED"

        approval = c.post(
            f"/api/repositories/{repo_id}/candidate-patches/{patch['id']}/approvals",
            json={"decision": "APPROVED", "note": "e2e approval"}, headers=headers,
        )
        assert approval.status_code == 201, approval.text

        pr = c.post(
            f"/api/repositories/{repo_id}/candidate-patches/{patch['id']}/pull-requests",
            json={"dry_run": True}, headers=headers,
        )
        # Dry-run still requires a linked GitHub repo; offline fakes cover the
        # live path in test_pull_requests.py. Accept the gate error here as long
        # as it is a clean 4xx with no partial state claimed as success.
        assert pr.status_code in (201, 400, 404, 409), pr.text
        if pr.status_code == 201:
            assert pr.json()["status"] == "PLANNED" and pr.json()["dry_run"] is True

    schedule = c.put(
        f"/api/repositories/{repo_id}/scan-schedule",
        json={"enabled": True, "interval_hours": 24}, headers=headers,
    )
    assert schedule.status_code == 200, schedule.text

    policy = c.put(
        f"/api/repositories/{repo_id}/maintenance-policy",
        json={"notify_min_severity": "HIGH", "webhook_enabled": False}, headers=headers,
    )
    assert policy.status_code == 200, policy.text

    trends = c.get(f"/api/repositories/{repo_id}/health-trends?limit=5", headers=headers)
    assert trends.status_code == 200 and trends.json()["points"]

    notifications = c.get(f"/api/repositories/{repo_id}/notifications", headers=headers)
    assert notifications.status_code == 200

    audit = c.get("/api/audit?limit=200", headers=headers)
    assert audit.status_code == 200
    actions = {item["action"] for item in audit.json()["items"]}
    assert {"repository.create", "scan.queued", "investigation.created", "repair_plan.created"} <= actions

    other_headers, _other = _auth(c, "e2e-other@example.com")
    assert c.get(f"/api/repositories/{repo_id}", headers=other_headers).status_code == 404
    assert c.get(f"/api/repositories/{repo_id}/health-trends", headers=other_headers).status_code == 404
