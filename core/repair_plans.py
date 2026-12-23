from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from sqlalchemy import select

from .db import db_session
from .models import Finding, Investigation, RepairPlan, Repository
from .store import _new_id, _now, _dt


DEPENDENCY_CATEGORIES = {"OUTDATED_DEPENDENCY", "SECURITY_ADVISORY"}
CONFIG_CATEGORIES = {
    "INVALID_CONSTRAINT",
    "MISSING_LOCKFILE",
    "MALFORMED_LOCKFILE",
    "MISSING_CONFIG",
    "MALFORMED_CONFIG",
    "BROKEN_TEST_CONFIG",
    "CI_CONFIG_ISSUE",
    "UNSUPPORTED_MANIFEST",
    "UNSUPPORTED_RUNTIME",
    "INCOMPLETE_INVENTORY",
}


def _major(version: str | None) -> int | None:
    if not version:
        return None
    match = re.match(r"\s*(\d+)", version)
    return int(match.group(1)) if match else None


def _step(order: int, kind: str, text: str, target_files: list[str] | None = None) -> dict[str, Any]:
    return {"order": order, "kind": kind, "text": text, "target_files": target_files or [], "status": "PLANNED"}


def create_repair_plan(
    repository_id: str,
    finding_key: str,
    *,
    investigation_id: str | None = None,
    user_id: str | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Create a deterministic repair plan for a finding.

    Planning applies no changes and runs no verification. The strategy and
    blockers are derived only from recorded finding/investigation evidence,
    so ambiguous findings stay manual-review instead of inventing a patch.
    """
    now = _now()
    with db_session(db_path) as session:
        repo = session.get(Repository, repository_id)
        if not repo:
            raise KeyError("Repository not found")
        finding = session.scalar(
            select(Finding).where(Finding.repository_id == repository_id, Finding.finding_key == finding_key)
        )
        if not finding:
            raise KeyError("Finding not found")
        investigation: Investigation | None = None
        if investigation_id:
            investigation = session.get(Investigation, investigation_id)
            if not investigation or investigation.repository_id != repository_id or investigation.finding_key != finding_key:
                raise KeyError("Investigation not found")
        else:
            investigation = session.scalar(
                select(Investigation)
                .where(Investigation.repository_id == repository_id, Investigation.finding_key == finding_key)
                .order_by(Investigation.created_at.desc())
            )

        category = (finding.category or "").upper()
        component = finding.affected_component or "unknown component"
        source_files = list(finding.source_files_json or [])
        blockers: list[str] = []
        risks: list[str] = []
        unknowns: list[str] = []
        if investigation is not None:
            unknowns.extend(str(u) for u in (investigation.unknowns_json or []))
        else:
            unknowns.append("No investigation recorded for this finding; run an investigation before approving a repair.")

        steps: list[dict[str, Any]] = []
        steps.append(_step(1, "inspect_evidence", "Review the recorded finding evidence and investigation before changing anything.", source_files))

        actionable = False
        if category in DEPENDENCY_CATEGORIES:
            if finding.installed_version and finding.target_version and finding.installed_version != finding.target_version:
                strategy = "dependency_update"
                actionable = True
                steps.append(_step(
                    2,
                    "apply_change",
                    f"Update {component} from {finding.installed_version} to {finding.target_version} using deterministic package tooling; the candidate patch is generated in the patch stage, not here.",
                    source_files,
                ))
                if _major(finding.installed_version) != _major(finding.target_version):
                    risks.append("Major version change may include breaking changes; release notes have not been reviewed yet.")
                else:
                    risks.append("Even a minor/patch update can change behavior; targeted tests and an audit are required before approval.")
                unknowns.append("Release notes and breaking-change review for the target version have not been collected yet.")
            else:
                strategy = "manual_review"
                blockers.append("Installed and target versions are not both established by evidence, so no dependency update can be planned deterministically.")
        elif category in CONFIG_CATEGORIES:
            strategy = "config_review"
            blockers.append("Automated configuration repair is not enabled; this plan requires maintainer review of the recorded evidence.")
            repair_hint = finding.recommended_action or "Review the finding evidence and correct the configuration manually."
            steps.append(_step(2, "apply_change", repair_hint, source_files))
        else:
            strategy = "manual_review"
            repair_hint = finding.recommended_action or "Review the finding evidence and plan a minimal manual repair."
            steps.append(_step(2, "apply_change", repair_hint, source_files))
            blockers.append("No deterministic automated repair strategy is available for this finding category.")

        if not source_files:
            blockers.append("No source files were recorded for this finding; target files must be confirmed during review.")
            actionable = False
        if (finding.advisory_ids_json or []):
            risks.append("Security advisory context recorded: " + ", ".join(str(a) for a in finding.advisory_ids_json))
        if finding.severity in {"CRITICAL", "HIGH"}:
            risks.append("High-severity finding: prioritize maintainer review, but do not auto-apply any future patch.")
        risks.append("No verification has been executed for this plan; a plan is not evidence that a repair works.")

        steps.append(_step(3, "run_checks", "Run targeted tests and dependency checks in an isolated environment and record the evidence before any pull request."))
        steps.append(_step(4, "human_review", "A maintainer reviews the plan, critical evidence, risks, and (later) the candidate patch, then approves or rejects."))
        steps.append(_step(5, "create_pr", "Open a pull request linking this plan, its evidence, and verification results. No automatic merging."))

        checks = [
            {"name": "targeted_tests", "required": True, "status": "NOT_RUN", "note": "Planned for isolated verification; not executed during planning."},
            {"name": "dependency_audit", "required": strategy == "dependency_update", "status": "NOT_RUN", "note": "Planned for isolated verification; not executed during planning."},
        ]

        if strategy == "dependency_update" and actionable:
            summary = f"Plan a deterministic dependency update of {component} from {finding.installed_version} to {finding.target_version}, followed by isolated checks and human review."
        elif strategy == "config_review":
            summary = f"Plan a maintainer-led configuration review for {component} based on the recorded {category} evidence; no automated change is proposed yet."
        else:
            summary = f"Plan a manual review of {component} ({finding.title}); evidence is incomplete for an automated repair."

        plan = RepairPlan(
            id=_new_id("plan"),
            repository_id=repository_id,
            finding_id=finding.id,
            finding_key=finding.finding_key,
            investigation_id=investigation.id if investigation else None,
            scan_id=investigation.scan_id if investigation else finding.latest_scan_id,
            created_by_user_id=user_id,
            status="DRAFT",
            schema_version="1.0",
            strategy=strategy,
            actionable=bool(actionable),
            title=f"Repair plan: {finding.title}",
            summary=summary,
            steps_json=steps,
            checks_json=checks,
            risks_json=risks,
            blockers_json=blockers,
            unknowns_json=unknowns,
            evidence_refs_json={
                "finding_id": finding.id,
                "finding_key": finding.finding_key,
                "investigation_id": investigation.id if investigation else None,
                "scan_id": investigation.scan_id if investigation else finding.latest_scan_id,
                "source_files": source_files,
                "advisory_ids": list(finding.advisory_ids_json or []),
                "investigation_facts_count": len(investigation.facts_json or []) if investigation else 0,
                "investigation_evidence_count": len(investigation.evidence_json or []) if investigation else 0,
            },
            rollback_plan=(
                "Planning stage applies no changes. For a future candidate patch: discard the candidate "
                "branch or revert the patch commit; verification evidence stays linked to the discarded patch hash."
            ),
            verification_status="NOT_RUN",
            confidence=finding.confidence,
            created_at=now,
            metadata_json={"category": category, "severity": finding.severity, "component": component},
        )
        session.add(plan)
        session.flush()
        return _plan_dict(plan)


def list_repair_plans(
    repository_id: str,
    finding_key: str | None = None,
    limit: int = 50,
    offset: int = 0,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    with db_session(db_path) as session:
        stmt = select(RepairPlan).where(RepairPlan.repository_id == repository_id)
        if finding_key:
            stmt = stmt.where(RepairPlan.finding_key == finding_key)
        total = len(session.scalars(stmt).all())
        rows = session.scalars(
            stmt.order_by(RepairPlan.created_at.desc()).limit(max(1, min(limit, 200))).offset(max(0, offset))
        ).all()
        return {"total": total, "limit": limit, "offset": offset, "items": [_plan_dict(r) for r in rows]}


def get_repair_plan(repository_id: str, plan_id: str, db_path: str | Path | None = None) -> dict[str, Any] | None:
    with db_session(db_path) as session:
        rec = session.get(RepairPlan, plan_id)
        if not rec or rec.repository_id != repository_id:
            return None
        return _plan_dict(rec)


def _plan_dict(r: RepairPlan) -> dict[str, Any]:
    return {
        "id": r.id,
        "repository_id": r.repository_id,
        "finding_id": r.finding_id,
        "finding_key": r.finding_key,
        "investigation_id": r.investigation_id,
        "scan_id": r.scan_id,
        "created_by_user_id": r.created_by_user_id,
        "status": r.status,
        "schema_version": r.schema_version,
        "strategy": r.strategy,
        "actionable": bool(r.actionable),
        "title": r.title,
        "summary": r.summary,
        "steps": r.steps_json or [],
        "checks": r.checks_json or [],
        "risks": r.risks_json or [],
        "blockers": r.blockers_json or [],
        "unknowns": r.unknowns_json or [],
        "evidence_refs": r.evidence_refs_json or {},
        "rollback_plan": r.rollback_plan,
        "verification_status": r.verification_status,
        "confidence": r.confidence,
        "created_at": _dt(r.created_at),
        "metadata": r.metadata_json or {},
    }
