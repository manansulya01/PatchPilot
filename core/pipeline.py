from __future__ import annotations

from pathlib import Path
from typing import Any

from sqlalchemy import func, select

from .db import db_session
from .models import Approval, CandidatePatch, Finding, Investigation, Notification, PullRequest, RepairPlan, Repository, VerificationRun
from .store import _dt


def get_finding_pipeline(repository_id: str, finding_key: str, db_path: str | Path | None = None) -> dict[str, Any]:
    """Aggregate the full maintenance lifecycle state for one finding."""
    with db_session(db_path) as session:
        repo = session.get(Repository, repository_id)
        if not repo:
            raise KeyError("Repository not found")
        finding = session.scalar(
            select(Finding).where(Finding.repository_id == repository_id, Finding.finding_key == finding_key)
        )
        if not finding:
            raise KeyError("Finding not found")

        def latest(model, *extra):
            stmt = select(model).where(model.repository_id == repository_id)
            for cond in extra:
                stmt = stmt.where(cond)
            return session.scalar(stmt.order_by(model.created_at.desc()))

        def count(model, *extra) -> int:
            stmt = select(func.count()).select_from(model).where(model.repository_id == repository_id)
            for cond in extra:
                stmt = stmt.where(cond)
            return int(session.scalar(stmt) or 0)

        inv = latest(Investigation, Investigation.finding_key == finding_key)
        plan = latest(RepairPlan, RepairPlan.finding_key == finding_key)
        patch = latest(CandidatePatch, CandidatePatch.finding_key == finding_key)
        approval = latest(Approval, Approval.candidate_patch_id == patch.id) if patch else None
        run = latest(VerificationRun, VerificationRun.candidate_patch_id == patch.id) if patch else None
        passed_run = None
        if patch:
            passed_run = session.scalar(
                select(VerificationRun)
                .where(VerificationRun.candidate_patch_id == patch.id, VerificationRun.status == "PASSED", VerificationRun.mode == "patched")
                .order_by(VerificationRun.created_at.desc())
            )
        pull = latest(PullRequest, PullRequest.candidate_patch_id == patch.id) if patch else None

        stages: dict[str, Any] = {
            "finding": {
                "finding_key": finding.finding_key,
                "status": finding.status,
                "severity": finding.severity,
                "confidence": finding.confidence,
                "category": finding.category,
                "verification_status": finding.verification_status,
                "latest_scan_id": finding.latest_scan_id,
                "last_scanned_at": _dt(repo.last_scanned_at),
            },
            "investigation": (
                {"count": count(Investigation, Investigation.finding_key == finding_key), "latest": {"id": inv.id, "status": inv.status, "confidence": inv.confidence, "created_at": _dt(inv.created_at)}}
                if inv else {"count": 0, "latest": None}
            ),
            "repair_plan": (
                {"count": count(RepairPlan, RepairPlan.finding_key == finding_key), "latest": {"id": plan.id, "strategy": plan.strategy, "actionable": bool(plan.actionable), "status": plan.status, "created_at": _dt(plan.created_at)}}
                if plan else {"count": 0, "latest": None}
            ),
            "candidate_patch": (
                {"count": count(CandidatePatch, CandidatePatch.finding_key == finding_key), "latest": {"id": patch.id, "status": patch.status, "patch_sha256": patch.patch_sha256, "created_at": _dt(patch.created_at)}}
                if patch else {"count": 0, "latest": None}
            ),
            "verification": {
                "count": count(VerificationRun, VerificationRun.candidate_patch_id == patch.id) if patch else 0,
                "latest": ({"id": run.id, "status": run.status, "check_name": run.check_name, "mode": run.mode, "created_at": _dt(run.created_at)} if run else None),
                "passed_patched": bool(passed_run),
                "passed_run_id": passed_run.id if passed_run else None,
            },
            "approval": (
                {"count": count(Approval, Approval.candidate_patch_id == patch.id), "latest": {"id": approval.id, "decision": approval.decision, "verification_run_id": approval.verification_run_id, "created_at": _dt(approval.created_at)}}
                if approval else {"count": 0, "latest": None}
            ),
            "pull_request": (
                {"count": count(PullRequest, PullRequest.candidate_patch_id == patch.id), "latest": {"id": pull.id, "status": pull.status, "dry_run": bool(pull.dry_run), "pr_number": pull.pr_number, "pr_url": pull.pr_url or "", "head_branch": pull.head_branch, "base_branch": pull.base_branch, "created_at": _dt(pull.created_at)}}
                if pull else {"count": 0, "latest": None}
            ),
            "notifications": {"repository_total": count(Notification)},
        }
        # Notifications are repository-scoped in this schema slice (no finding_key
        # column); the repository total above is context without inventing a link.

        if patch and patch.status == "DISCARDED":
            current_stage = "discarded"
        elif pull:
            current_stage = "pull_request"
        elif approval and approval.decision == "APPROVED":
            current_stage = "approved"
        elif passed_run:
            current_stage = "verification"
        elif patch:
            current_stage = "candidate_patch"
        elif plan:
            current_stage = "repair_plan"
        elif inv:
            current_stage = "investigation"
        else:
            current_stage = "finding"

        next_actions: list[str] = []
        if current_stage == "finding":
            next_actions.append("Run an investigation to collect evidence for this finding.")
        elif current_stage == "investigation":
            next_actions.append("Create a repair plan from the investigation evidence.")
        elif current_stage == "repair_plan":
            if plan and plan.actionable:
                next_actions.append("Generate a candidate patch for the actionable repair plan.")
            else:
                next_actions.append("Review the repair-plan blockers and resolve them manually before patch generation.")
        elif current_stage == "candidate_patch":
            next_actions.append("Run patched-mode verification (pytest) in a disposable copy.")
        elif current_stage == "verification":
            next_actions.append("Record a human approval decision for the verified candidate patch.")
        elif current_stage == "approved":
            next_actions.append("Create the pull request (dry-run first) for the approved patch.")
        elif current_stage == "pull_request":
            if pull and pull.status == "OPEN":
                next_actions.append("Review the pull request on GitHub; PatchPilot never merges automatically.")
            elif pull and pull.status == "PLANNED":
                next_actions.append("Open the real pull request when ready (dry-run plan exists).")
            elif pull:
                next_actions.append("Review the failed pull-request record and retry after fixing the GitHub error.")
        elif current_stage == "discarded":
            next_actions.append("Generate a new candidate patch or create a new repair plan.")

        return {
            "repository_id": repository_id,
            "finding_key": finding_key,
            "current_stage": current_stage,
            "stages": stages,
            "next_actions": next_actions,
        }
