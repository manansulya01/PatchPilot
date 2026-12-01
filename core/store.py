from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .db import db_session


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def _json_loads(value: str | None, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return default


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


def create_repository(name: str, path: str, db_path: str | Path | None = None) -> dict[str, Any]:
    repo_path = str(Path(path).expanduser().resolve())
    now = _now()
    repo_id = _new_id("repo")
    with db_session(db_path) as conn:
        conn.execute(
            "INSERT INTO repositories(id,name,path,created_at,updated_at,metadata_json) VALUES (?,?,?,?,?,?)",
            (repo_id, name, repo_path, now, now, "{}"),
        )
    return get_repository(repo_id, db_path=db_path)  # type: ignore[return-value]


def list_repositories(db_path: str | Path | None = None) -> list[dict[str, Any]]:
    with db_session(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM repositories ORDER BY updated_at DESC, created_at DESC"
        ).fetchall()
    return [_repo_row(r) for r in rows]


def get_repository(repo_id: str, db_path: str | Path | None = None) -> dict[str, Any] | None:
    with db_session(db_path) as conn:
        row = conn.execute("SELECT * FROM repositories WHERE id = ?", (repo_id,)).fetchone()
    return _repo_row(row) if row else None


def delete_repository(repo_id: str, db_path: str | Path | None = None) -> bool:
    with db_session(db_path) as conn:
        cur = conn.execute("DELETE FROM repositories WHERE id = ?", (repo_id,))
        return cur.rowcount > 0


def _repo_row(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "path": row["path"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "last_scanned_at": row["last_scanned_at"],
        "last_scan_id": row["last_scan_id"],
        "metadata": _json_loads(row["metadata_json"], {}),
    }


def create_scan(repository_id: str, db_path: str | Path | None = None) -> dict[str, Any]:
    scan_id = _new_id("scan")
    now = _now()
    with db_session(db_path) as conn:
        repo = conn.execute("SELECT id FROM repositories WHERE id = ?", (repository_id,)).fetchone()
        if not repo:
            raise KeyError("Repository not found")
        conn.execute(
            "INSERT INTO scans(id,repository_id,status,started_at,inventory_json,findings_summary_json) VALUES (?,?,?,?,?,?)",
            (scan_id, repository_id, "RUNNING", now, "{}", "{}"),
        )
    return get_scan(scan_id, db_path=db_path)  # type: ignore[return-value]


def complete_scan(
    scan_id: str,
    *,
    inventory: dict[str, Any],
    findings_report: dict[str, Any],
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    now = _now()
    summary = findings_report.get("summary", {})
    with db_session(db_path) as conn:
        scan = conn.execute("SELECT * FROM scans WHERE id = ?", (scan_id,)).fetchone()
        if not scan:
            raise KeyError("Scan not found")
        conn.execute(
            "UPDATE scans SET status=?, completed_at=?, files_inspected=?, truncated=?, inventory_json=?, findings_summary_json=?, error=NULL WHERE id=?",
            (
                "COMPLETED",
                now,
                int(inventory.get("files_inspected", 0)),
                1 if inventory.get("truncated") else 0,
                _json_dumps(inventory),
                _json_dumps(summary),
                scan_id,
            ),
        )
        conn.execute(
            "UPDATE repositories SET last_scanned_at=?, last_scan_id=?, updated_at=? WHERE id=?",
            (now, scan_id, now, scan["repository_id"]),
        )
        _upsert_findings(conn, scan["repository_id"], scan_id, findings_report.get("findings", []), now)
    return get_scan(scan_id, db_path=db_path)  # type: ignore[return-value]


def fail_scan(scan_id: str, error: str, db_path: str | Path | None = None) -> dict[str, Any]:
    now = _now()
    with db_session(db_path) as conn:
        scan = conn.execute("SELECT * FROM scans WHERE id = ?", (scan_id,)).fetchone()
        if not scan:
            raise KeyError("Scan not found")
        conn.execute(
            "UPDATE scans SET status=?, completed_at=?, error=? WHERE id=?",
            ("FAILED", now, str(error)[:2000], scan_id),
        )
        conn.execute("UPDATE repositories SET updated_at=? WHERE id=?", (now, scan["repository_id"]))
    return get_scan(scan_id, db_path=db_path)  # type: ignore[return-value]


def _upsert_findings(conn: Any, repository_id: str, scan_id: str, findings: list[dict[str, Any]], now: str) -> None:
    seen_keys: set[str] = set()
    for f in findings:
        key = str(f.get("finding_id") or "")
        if not key:
            continue
        seen_keys.add(key)
        existing = conn.execute(
            "SELECT id, first_detected_at, status FROM findings WHERE repository_id=? AND finding_key=?",
            (repository_id, key),
        ).fetchone()
        evidence_json = _json_dumps(f.get("evidence", []))
        source_files_json = _json_dumps(f.get("source_files", []))
        advisory_ids_json = _json_dumps(f.get("advisory_ids", []))
        tags_json = _json_dumps(f.get("tags", []))
        raw_json = _json_dumps(f)
        status = "OPEN"
        first_detected = now
        if existing:
            first_detected = existing["first_detected_at"]
            # preserve dismissed; reopen resolved findings when detected again
            prev_status = existing["status"]
            status = "DISMISSED" if prev_status == "DISMISSED" else "OPEN"
            conn.execute(
                """UPDATE findings SET category=?, title=?, description=?, affected_component=?, ecosystem=?,
                   installed_version=?, target_version=?, severity=?, confidence=?, evidence_json=?, source_files_json=?,
                   explanation=?, recommended_action=?, verification_status=?, last_detected_at=?, status=?,
                   advisory_ids_json=?, tags_json=?, latest_scan_id=?, raw_json=?
                   WHERE repository_id=? AND finding_key=?""",
                (
                    f.get("category"), f.get("title"), f.get("description"), f.get("affected_component"),
                    f.get("ecosystem"), f.get("installed_version"), f.get("target_version"),
                    f.get("severity"), f.get("confidence"), evidence_json, source_files_json,
                    f.get("explanation", ""), f.get("recommended_action", ""), f.get("verification_status", "NOT_RUN"),
                    now, status, advisory_ids_json, tags_json, scan_id, raw_json,
                    repository_id, key,
                ),
            )
        else:
            conn.execute(
                """INSERT INTO findings(id,repository_id,finding_key,category,title,description,affected_component,ecosystem,
                   installed_version,target_version,severity,confidence,evidence_json,source_files_json,explanation,
                   recommended_action,verification_status,first_detected_at,last_detected_at,status,advisory_ids_json,
                   tags_json,latest_scan_id,raw_json)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    _new_id("fnd"), repository_id, key, f.get("category"), f.get("title"), f.get("description"),
                    f.get("affected_component"), f.get("ecosystem"), f.get("installed_version"), f.get("target_version"),
                    f.get("severity"), f.get("confidence"), evidence_json, source_files_json,
                    f.get("explanation", ""), f.get("recommended_action", ""), f.get("verification_status", "NOT_RUN"),
                    first_detected, now, status, advisory_ids_json, tags_json, scan_id, raw_json,
                ),
            )
    # Mark previously OPEN findings not seen in this scan as RESOLVED
    if seen_keys:
        placeholders = ",".join("?" for _ in seen_keys)
        params = [now, scan_id, repository_id, *seen_keys]
        conn.execute(
            f"UPDATE findings SET status='RESOLVED', last_detected_at=?, latest_scan_id=? WHERE repository_id=? AND status='OPEN' AND finding_key NOT IN ({placeholders})",
            params,
        )
    else:
        conn.execute(
            "UPDATE findings SET status='RESOLVED', last_detected_at=?, latest_scan_id=? WHERE repository_id=? AND status='OPEN'",
            (now, scan_id, repository_id),
        )


def list_scans(repository_id: str, limit: int = 20, db_path: str | Path | None = None) -> list[dict[str, Any]]:
    with db_session(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM scans WHERE repository_id=? ORDER BY started_at DESC LIMIT ?",
            (repository_id, max(1, min(limit, 100))),
        ).fetchall()
    return [_scan_row(r) for r in rows]


def get_scan(scan_id: str, db_path: str | Path | None = None) -> dict[str, Any] | None:
    with db_session(db_path) as conn:
        row = conn.execute("SELECT * FROM scans WHERE id=?", (scan_id,)).fetchone()
    return _scan_row(row) if row else None


def _scan_row(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "repository_id": row["repository_id"],
        "status": row["status"],
        "started_at": row["started_at"],
        "completed_at": row["completed_at"],
        "files_inspected": row["files_inspected"],
        "truncated": bool(row["truncated"]),
        "inventory": _json_loads(row["inventory_json"], {}),
        "findings_summary": _json_loads(row["findings_summary_json"], {}),
        "error": row["error"],
    }


def list_findings(
    repository_id: str,
    *,
    status: str | None = None,
    severity: str | None = None,
    category: str | None = None,
    q: str | None = None,
    limit: int = 100,
    offset: int = 0,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    where = ["repository_id=?"]
    params: list[Any] = [repository_id]
    if status:
        where.append("status=?")
        params.append(status)
    if severity:
        where.append("severity=?")
        params.append(severity)
    if category:
        where.append("category=?")
        params.append(category)
    if q:
        where.append("(title LIKE ? OR description LIKE ? OR affected_component LIKE ?)")
        like = f"%{q}%"
        params.extend([like, like, like])
    where_sql = " AND ".join(where)
    with db_session(db_path) as conn:
        total = conn.execute(f"SELECT COUNT(*) AS c FROM findings WHERE {where_sql}", params).fetchone()["c"]
        rows = conn.execute(
            f"""SELECT * FROM findings WHERE {where_sql}
                ORDER BY CASE severity WHEN 'CRITICAL' THEN 0 WHEN 'HIGH' THEN 1 WHEN 'MEDIUM' THEN 2 WHEN 'LOW' THEN 3 ELSE 4 END,
                         last_detected_at DESC
                LIMIT ? OFFSET ?""",
            [*params, max(1, min(limit, 200)), max(0, offset)],
        ).fetchall()
    return {"total": total, "limit": limit, "offset": offset, "items": [_finding_row(r) for r in rows]}


def get_finding(repository_id: str, finding_key: str, db_path: str | Path | None = None) -> dict[str, Any] | None:
    with db_session(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM findings WHERE repository_id=? AND finding_key=?",
            (repository_id, finding_key),
        ).fetchone()
    return _finding_row(row) if row else None


def get_dashboard_summary(db_path: str | Path | None = None) -> dict[str, Any]:
    with db_session(db_path) as conn:
        repos = conn.execute("SELECT COUNT(*) AS c FROM repositories").fetchone()["c"]
        scans = conn.execute("SELECT COUNT(*) AS c FROM scans").fetchone()["c"]
        open_findings = conn.execute("SELECT COUNT(*) AS c FROM findings WHERE status='OPEN'").fetchone()["c"]
        resolved_findings = conn.execute("SELECT COUNT(*) AS c FROM findings WHERE status='RESOLVED'").fetchone()["c"]
        by_severity_rows = conn.execute(
            "SELECT severity, COUNT(*) AS c FROM findings WHERE status='OPEN' GROUP BY severity"
        ).fetchall()
        by_severity = {r["severity"]: r["c"] for r in by_severity_rows}
        for sev in ["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"]:
            by_severity.setdefault(sev, 0)
        recent_scans = conn.execute(
            """SELECT s.id, s.repository_id, r.name AS repository_name, s.status, s.started_at, s.completed_at, s.findings_summary_json
               FROM scans s JOIN repositories r ON r.id=s.repository_id
               ORDER BY s.started_at DESC LIMIT 10"""
        ).fetchall()
    return {
        "repositories": repos,
        "scans": scans,
        "open_findings": open_findings,
        "resolved_findings": resolved_findings,
        "open_by_severity": by_severity,
        "recent_scans": [
            {
                "id": r["id"],
                "repository_id": r["repository_id"],
                "repository_name": r["repository_name"],
                "status": r["status"],
                "started_at": r["started_at"],
                "completed_at": r["completed_at"],
                "findings_summary": _json_loads(r["findings_summary_json"], {}),
            }
            for r in recent_scans
        ],
    }


def _finding_row(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "repository_id": row["repository_id"],
        "finding_key": row["finding_key"],
        "category": row["category"],
        "title": row["title"],
        "description": row["description"],
        "affected_component": row["affected_component"],
        "ecosystem": row["ecosystem"],
        "installed_version": row["installed_version"],
        "target_version": row["target_version"],
        "severity": row["severity"],
        "confidence": row["confidence"],
        "evidence": _json_loads(row["evidence_json"], []),
        "source_files": _json_loads(row["source_files_json"], []),
        "explanation": row["explanation"],
        "recommended_action": row["recommended_action"],
        "verification_status": row["verification_status"],
        "first_detected_at": row["first_detected_at"],
        "last_detected_at": row["last_detected_at"],
        "status": row["status"],
        "advisory_ids": _json_loads(row["advisory_ids_json"], []),
        "tags": _json_loads(row["tags_json"], []),
        "latest_scan_id": row["latest_scan_id"],
    }