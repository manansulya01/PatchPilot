from __future__ import annotations

from pathlib import Path
from typing import Any

from dependency_updates import check_dependency_updates
from findings.engine import build_findings
from repository_scanner import scan_repository

from .store import complete_scan, fail_scan, record_audit_event


def run_repository_scan(
    scan_id: str,
    repo_path: str,
    *,
    check_updates: bool = False,
    max_update_checks: int = 100,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    try:
        inventory = scan_repository(repo_path)
        updates = None
        if check_updates:
            updates = check_dependency_updates(
                inventory.get("resolved_dependencies", []),
                max_checks=max_update_checks,
            )
            inventory["dependency_updates"] = updates
        findings_report = build_findings(inventory, dependency_updates=updates)
        result = complete_scan(scan_id, inventory=inventory, findings_report=findings_report, db_path=db_path)
        try:
            record_audit_event("scan.completed", "scan", scan_id, actor_user_id=result.get("requested_by_user_id"), detail={"repository_id": result.get("repository_id")}, db_path=db_path)
        except Exception:
            pass
        return result
    except Exception as exc:
        fail_scan(scan_id, f"{type(exc).__name__}: {exc}", db_path=db_path)
        try:
            record_audit_event("scan.failed", "scan", scan_id, detail={"error": type(exc).__name__}, db_path=db_path)
        except Exception:
            pass
        raise