from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlalchemy import select

from .db import db_session
from .models import Finding, Investigation, Repository, Scan
from .store import _new_id, _now, _dt


def _read_snippet(path: Path, needle: str | None = None, max_lines: int = 40) -> str | None:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return None
    lines = text.splitlines()
    if needle:
        for i, line in enumerate(lines):
            if needle.lower() in line.lower():
                start = max(0, i - 5)
                end = min(len(lines), i + 20)
                return "\n".join(lines[start:end])[:4000]
    return "\n".join(lines[:max_lines])[:4000]


def create_investigation(repository_id: str, finding_key: str, *, user_id: str | None = None, scan_id: str | None = None, db_path: str | Path | None = None) -> dict[str, Any]:
    now = _now()
    with db_session(db_path) as session:
        repo = session.get(Repository, repository_id)
        if not repo:
            raise KeyError("Repository not found")
        finding = session.scalar(select(Finding).where(Finding.repository_id == repository_id, Finding.finding_key == finding_key))
        if not finding:
            raise KeyError("Finding not found")
        scan = session.get(Scan, scan_id) if scan_id else None
        facts: list[dict[str, Any]] = []
        evidence: list[dict[str, Any]] = []
        unknowns: list[str] = []
        hypotheses: list[dict[str, Any]] = []
        recommendations: list[dict[str, Any]] = []

        facts.append({"type": "finding", "text": f"Finding {finding.finding_key} ({finding.severity}/{finding.confidence}) affects {finding.affected_component}.", "source": "database.findings"})
        if finding.installed_version:
            facts.append({"type": "version", "text": f"Installed version observed: {finding.installed_version}.", "source": "finding.installed_version"})
        if finding.target_version:
            facts.append({"type": "version", "text": f"Target version suggested by evidence: {finding.target_version}.", "source": "finding.target_version"})
        for sf in (finding.source_files_json or [])[:10]:
            evidence.append({"kind": "source_file", "path": sf, "exists": (Path(repo.path) / sf).exists() if not Path(sf).is_absolute() else Path(sf).exists()})
            p = (Path(repo.path) / sf)
            snippet = _read_snippet(p, needle=(finding.affected_component or "").split(" ")[0]) if p.exists() else None
            if snippet:
                evidence.append({"kind": "file_snippet", "path": sf, "snippet": snippet[:2000]})
        for ev in (finding.evidence_json or [])[:20]:
            evidence.append({"kind": "finding_evidence", "value": ev})
        for adv in (finding.advisory_ids_json or []):
            facts.append({"type": "advisory", "text": f"Advisory referenced: {adv}", "source": "finding.advisory_ids"})

        if not finding.source_files_json:
            unknowns.append("No source file paths were recorded for this finding.")
        if finding.verification_status == "NOT_RUN":
            unknowns.append("No verification has been executed for this finding.")
        if not finding.advisory_ids_json and finding.category == "SECURITY_ADVISORY_MATCH":
            unknowns.append("Security category without advisory IDs should be reviewed.")

        hypotheses.append({"text": "The finding is likely caused by the dependency/version/configuration state captured in deterministic evidence.", "confidence": finding.confidence.lower(), "based_on": ["finding", "evidence"]})
        recommendations.append({"text": finding.recommended_action or "Review evidence and plan a minimal repair.", "priority": "high" if finding.severity in {"CRITICAL","HIGH"} else "medium"})
        recommendations.append({"text": "Run targeted tests after any patch in an isolated environment before proposing a PR.", "priority": "high"})

        summary = f"Investigation for {finding.category} on {finding.affected_component}: {finding.title}"
        inv = Investigation(
            id=_new_id("inv"), repository_id=repository_id, finding_id=finding.id, finding_key=finding.finding_key,
            scan_id=scan.id if scan else finding.latest_scan_id, created_by_user_id=user_id, status="COMPLETED",
            schema_version="1.0", summary=summary, facts_json=facts, evidence_json=evidence,
            hypotheses_json=hypotheses, recommendations_json=recommendations, unknowns_json=unknowns,
            confidence=finding.confidence, created_at=now, metadata_json={"category": finding.category, "severity": finding.severity},
        )
        session.add(inv)
        session.flush()
        return _inv_dict(inv)


def list_investigations(repository_id: str, finding_key: str | None = None, limit: int = 50, offset: int = 0, db_path: str | Path | None = None) -> dict[str, Any]:
    with db_session(db_path) as session:
        stmt = select(Investigation).where(Investigation.repository_id == repository_id)
        if finding_key:
            stmt = stmt.where(Investigation.finding_key == finding_key)
        total = len(session.scalars(stmt).all())
        rows = session.scalars(stmt.order_by(Investigation.created_at.desc()).limit(max(1, min(limit, 200))).offset(max(0, offset))).all()
        return {"total": total, "limit": limit, "offset": offset, "items": [_inv_dict(r) for r in rows]}


def get_investigation(repository_id: str, investigation_id: str, db_path: str | Path | None = None) -> dict[str, Any] | None:
    with db_session(db_path) as session:
        rec = session.get(Investigation, investigation_id)
        if not rec or rec.repository_id != repository_id:
            return None
        return _inv_dict(rec)


def _inv_dict(r: Investigation) -> dict[str, Any]:
    return {
        "id": r.id, "repository_id": r.repository_id, "finding_id": r.finding_id, "finding_key": r.finding_key,
        "scan_id": r.scan_id, "created_by_user_id": r.created_by_user_id, "status": r.status,
        "schema_version": r.schema_version, "summary": r.summary, "facts": r.facts_json or [], "evidence": r.evidence_json or [],
        "hypotheses": r.hypotheses_json or [], "recommendations": r.recommendations_json or [], "unknowns": r.unknowns_json or [],
        "confidence": r.confidence, "created_at": _dt(r.created_at), "metadata": r.metadata_json or {},
    }


def compare_investigations(repository_id: str, finding_key: str, limit: int = 2, db_path: str | Path | None = None) -> dict[str, Any]:
    rows = list_investigations(repository_id, finding_key=finding_key, limit=limit, offset=0, db_path=db_path)["items"]
    current = rows[0] if rows else None
    previous = rows[1] if len(rows) > 1 else None
    if not current:
        return {"has_comparison": False, "current": None, "previous": None, "summary": "No investigations recorded for this finding."}
    if not previous:
        return {"has_comparison": False, "current": current, "previous": None, "summary": "Only one investigation recorded; comparison needs at least two."}
    def _sig(inv: dict[str, Any]) -> tuple:
        return (
            len(inv.get("facts") or []),
            len(inv.get("evidence") or []),
            len(inv.get("hypotheses") or []),
            len(inv.get("recommendations") or []),
            len(inv.get("unknowns") or []),
            inv.get("confidence"),
            inv.get("summary"),
        )
    s_cur, s_prev = _sig(current), _sig(previous)
    changed = s_cur != s_prev
    summary = "Investigation evidence set changed between previous and current run." if changed else "Investigation evidence set unchanged between previous and current run."
    return {
        "has_comparison": True,
        "current": current,
        "previous": previous,
        "changed": changed,
        "summary": summary,
        "diff": {"facts_before": len(previous.get("facts") or []), "facts_after": len(current.get("facts") or []), "evidence_before": len(previous.get("evidence") or []), "evidence_after": len(current.get("evidence") or []), "hypotheses_before": len(previous.get("hypotheses") or []), "hypotheses_after": len(current.get("hypotheses") or [])},
    }
