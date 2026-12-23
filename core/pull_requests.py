from __future__ import annotations

import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from sqlalchemy import select

from .db import db_session
from .github_api import GitHubAPIError, GitHubClient
from .github_store import find_link_for_local_repository, get_connection_token_by_id
from .models import Approval, CandidatePatch, Finding, PullRequest, RepairPlan, Repository, VerificationRun
from .store import _new_id, _now, _dt, record_audit_event, record_notification_event


class PullRequestGateError(ValueError):
    def __init__(self, message: str, status_code: int = 409):
        super().__init__(message)
        self.status_code = status_code


def _get_patch(session, repository_id: str, patch_id: str) -> CandidatePatch:
    patch = session.get(CandidatePatch, patch_id)
    if not patch or patch.repository_id != repository_id:
        raise KeyError("Candidate patch not found")
    return patch


def _latest_passed_verification(session, patch_id: str) -> VerificationRun | None:
    return session.scalar(
        select(VerificationRun)
        .where(
            VerificationRun.candidate_patch_id == patch_id,
            VerificationRun.status == "PASSED",
            VerificationRun.mode == "patched",
        )
        .order_by(VerificationRun.created_at.desc())
    )


def _latest_approval(session, patch_id: str) -> Approval | None:
    return session.scalar(
        select(Approval)
        .where(Approval.candidate_patch_id == patch_id)
        .order_by(Approval.created_at.desc())
    )


def record_approval(
    repository_id: str,
    candidate_patch_id: str,
    *,
    decision: str,
    note: str | None = None,
    user_id: str | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Record a human approval/rejection for a candidate patch.

    Approval requires a PASSED patched-mode verification run; the approved
    verification run is snapshotted on the approval record so later PR
    creation can prove the gate was satisfied at decision time.
    """
    normalized = (decision or "").strip().upper()
    if normalized not in {"APPROVED", "REJECTED"}:
        raise ValueError("Approval decision must be 'APPROVED' or 'REJECTED'.")
    with db_session(db_path) as session:
        if not session.get(Repository, repository_id):
            raise KeyError("Repository not found")
        patch = _get_patch(session, repository_id, candidate_patch_id)
        if patch.status == "DISCARDED":
            raise PullRequestGateError("Candidate patch has been discarded; it cannot be approved.")
        verification_run_id: str | None = None
        if normalized == "APPROVED":
            passed = _latest_passed_verification(session, patch.id)
            if not passed:
                raise PullRequestGateError("Approval requires a PASSED patched-mode verification run for this candidate patch.")
            verification_run_id = passed.id
        else:
            latest = session.scalar(
                select(VerificationRun)
                .where(VerificationRun.candidate_patch_id == patch.id)
                .order_by(VerificationRun.created_at.desc())
            )
            verification_run_id = latest.id if latest else None
        approval = Approval(
            id=_new_id("apr"),
            repository_id=repository_id,
            candidate_patch_id=patch.id,
            finding_key=patch.finding_key,
            decision=normalized,
            note=(note or "")[:1000],
            verification_run_id=verification_run_id,
            decided_by_user_id=user_id,
            created_at=_now(),
            metadata_json={"patch_sha256": patch.patch_sha256},
        )
        session.add(approval)
        session.flush()
        data = _approval_dict(approval)
    record_audit_event(
        "approval.recorded", "approval", data["id"], actor_user_id=user_id,
        detail={"repository_id": repository_id, "candidate_patch_id": candidate_patch_id, "decision": normalized, "verification_run_id": verification_run_id},
        db_path=db_path,
    )
    return data


def list_approvals(repository_id: str, candidate_patch_id: str, db_path: str | Path | None = None) -> list[dict[str, Any]]:
    with db_session(db_path) as session:
        rows = session.scalars(
            select(Approval)
            .where(Approval.repository_id == repository_id, Approval.candidate_patch_id == candidate_patch_id)
            .order_by(Approval.created_at.desc())
        ).all()
        return [_approval_dict(r) for r in rows]


def _patched_contents(repo_path: Path, patch_text: str, changed_files: list[str]) -> dict[str, str]:
    """Reconstruct patched file contents in a temp copy (source untouched)."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    tmp_root = Path(tempfile.mkdtemp(prefix="patchpilot-pr-"))
    try:
        work = tmp_root / "repo"
        work.mkdir(parents=True)
        root = repo_path.resolve()
        for rel in changed_files:
            raw_src = root / rel
            src = raw_src.resolve()
            if root not in src.parents and src != root:
                raise PullRequestGateError("Changed file path escapes the repository root.", 422)
            if raw_src.is_symlink() or not src.is_file():
                raise PullRequestGateError(f"Changed file is missing or is a symbolic link: {rel}", 422)
            dest = work / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
        patch_file = tmp_root / "candidate.patch"
        patch_file.write_text(patch_text, encoding="utf-8")
        init = subprocess.run(["git", "init", "-q"], cwd=work, capture_output=True, text=True, timeout=30, env=env)
        if init.returncode != 0:
            raise PullRequestGateError("Failed to prepare patched contents in a disposable copy.", 422)
        applied = subprocess.run(
            ["git", "-C", str(work), "apply", "-p1", str(patch_file)],
            capture_output=True, text=True, timeout=30, env=env,
        )
        if applied.returncode != 0:
            detail = ((applied.stderr or applied.stdout or "").strip())[:400]
            raise PullRequestGateError(f"Candidate patch does not apply cleanly in a disposable copy: {detail}", 422)
        return {rel: (work / rel).read_text(encoding="utf-8") for rel in changed_files}
    except FileNotFoundError as exc:
        raise PullRequestGateError("git executable not found; cannot prepare patched contents.", 422) from None
    finally:
        import shutil
        shutil.rmtree(tmp_root, ignore_errors=True)


def _slug(value: str) -> str:
    slug = re.sub(r"[^a-z0-9-]+", "-", (value or "").lower()).strip("-")
    return slug[:40] or "dependency"


def _pr_title(patch: CandidatePatch) -> str:
    title = f"PatchPilot: update {patch.component} {patch.installed_version or '?'} -> {patch.target_version or '?'}"
    return title[:200]


def _pr_body(
    *,
    patch: CandidatePatch,
    plan: RepairPlan | None,
    finding: Finding | None,
    verification_runs: list[VerificationRun],
    full_name: str,
) -> str:
    lines = [
        "## PatchPilot candidate patch",
        "",
        f"Repository: `{full_name}`",
        f"Component: `{patch.component}` ({patch.installed_version} -> {patch.target_version})",
        f"Patch SHA-256: `{patch.patch_sha256}`",
        f"Changed files: {', '.join(patch.changed_files_json or [])}",
    ]
    if patch.base_commit_sha:
        lines.append(f"Base commit (at generation): `{patch.base_commit_sha}`")
    if finding:
        lines += ["", "## Finding", f"- Key: `{finding.finding_key}`", f"- Category: {finding.category}", f"- Severity: {finding.severity} / Confidence: {finding.confidence}", f"- Title: {finding.title}"]
    if plan:
        lines += ["", "## Repair plan", f"- Plan: `{plan.id}` ({plan.strategy})", f"- Summary: {plan.summary}"]
        risks = [str(r) for r in (plan.risks_json or [])]
        if risks:
            lines.append("- Risks: " + "; ".join(risks))
        blockers = [str(b) for b in (plan.blockers_json or [])]
        if blockers:
            lines.append("- Blockers noted at planning: " + "; ".join(blockers))
    lines += ["", "## Recorded verification"]
    if verification_runs:
        for run in verification_runs:
            lines.append(f"- `{run.id}` check={run.check_name} mode={run.mode} status={run.status} runner={run.runner_kind} exit={run.exit_code}")
    else:
        lines.append("- No verification runs recorded.")
    lines += [
        "",
        "A PASSED verification result means only that the recorded check passed in the recorded environment for this exact patch hash; it does not prove the patch is bug-free or secure.",
        "",
        "Please review the diff and evidence before merging. PatchPilot never merges pull requests automatically.",
    ]
    return "\n".join(lines)


def create_pull_request(
    repository_id: str,
    candidate_patch_id: str,
    *,
    dry_run: bool = False,
    user_id: str | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Create a GitHub pull request for an approved candidate patch.

    Gates (in order): patch exists and is not discarded; latest human
    approval is APPROVED with a snapshotted PASSED verification; a GitHub
    repo link and (for live runs) an active connection token exist.
    Dry runs persist a PLANNED record and make no GitHub calls at all.
    """
    with db_session(db_path) as session:
        repo = session.get(Repository, repository_id)
        if not repo:
            raise KeyError("Repository not found")
        patch = _get_patch(session, repository_id, candidate_patch_id)
        if patch.status == "DISCARDED":
            raise PullRequestGateError("Candidate patch has been discarded; pull request creation refused.")
        approval = _latest_approval(session, patch.id)
        if not approval or approval.decision != "APPROVED":
            raise PullRequestGateError("Human approval is required before pull request creation.")
        passed_run = session.get(VerificationRun, approval.verification_run_id) if approval.verification_run_id else None
        if not passed_run or passed_run.status != "PASSED":
            raise PullRequestGateError("The approval does not reference a PASSED verification run.")
        plan = session.get(RepairPlan, patch.repair_plan_id) if patch.repair_plan_id else None
        finding = session.get(Finding, patch.finding_id) if patch.finding_id else None
        verification_runs = session.scalars(
            select(VerificationRun)
            .where(VerificationRun.candidate_patch_id == patch.id, VerificationRun.status == "PASSED", VerificationRun.mode == "patched")
            .order_by(VerificationRun.created_at.desc())
        ).all()
        repo_path = Path(repo.path)
        patch_snapshot = patch
        approval_id = approval.id
        plan_id = patch.repair_plan_id

    link = find_link_for_local_repository(repository_id, user_id or "", db_path=db_path) if user_id else None
    if link is None and user_id:
        # Approval/PR creation is user-scoped: only links owned by the actor count.
        raise PullRequestGateError("No GitHub repository is linked to this local repository for the current user.")
    if link is None:
        raise PullRequestGateError("No GitHub repository is linked to this local repository.")
    if not link.get("full_name"):
        raise PullRequestGateError("Linked GitHub repository has no full name.", 422)

    full_name = str(link["full_name"])
    branch = f"patchpilot/{_slug(patch_snapshot.component)}-{patch_snapshot.id[-8:]}"
    title = _pr_title(patch_snapshot)
    body = _pr_body(patch=patch_snapshot, plan=plan, finding=finding, verification_runs=list(verification_runs), full_name=full_name)  # type: ignore[arg-type]
    base_branch = str(link.get("default_branch") or "")

    if dry_run:
        record = _persist_pull_request(
            repository_id=repository_id, patch=patch_snapshot, approval_id=approval_id,
            status="PLANNED", dry_run=True, full_name=full_name,
            base_branch=base_branch or "(resolved at creation time)", head_branch=branch,
            pr_number=None, pr_url="", title=title, body=body, error_detail="",
            user_id=user_id, db_path=db_path,
        )
        record_audit_event("pull_request.planned", "pull_request", record["id"], actor_user_id=user_id, detail={"repository_id": repository_id, "candidate_patch_id": candidate_patch_id, "head_branch": branch}, db_path=db_path)
        return record

    token = get_connection_token_by_id(str(link.get("connection_id") or ""), db_path=db_path)
    if not token:
        raise PullRequestGateError("No active GitHub connection token is available for the linked repository.")

    contents = _patched_contents(repo_path, patch_snapshot.patch_text or "", list(patch_snapshot.changed_files_json or []))
    if not contents:
        raise PullRequestGateError("Candidate patch has no changed files to publish.", 422)

    client = GitHubClient(token=token, repo_full_name=full_name)
    try:
        repo_info = client.get_repository()
        base_branch = str((repo_info or {}).get("default_branch") or base_branch or "main")
        base_sha = client.get_branch_sha(base_branch)
        if not base_sha:
            raise PullRequestGateError(f"Base branch '{base_branch}' was not found on GitHub.", 422)
        base_tree = client.get_commit_tree_sha(base_sha)
        if not base_tree:
            raise PullRequestGateError("Could not resolve the base tree on GitHub.", 422)
        entries = []
        for rel, content in contents.items():
            blob_sha = client.create_blob(content)
            entries.append({"path": rel, "mode": "100644", "type": "blob", "sha": blob_sha})
        tree_sha = client.create_tree(base_tree, entries)
        commit_message = f"{title}\n\nPatchPilot candidate patch {patch_snapshot.patch_sha256} for {patch_snapshot.finding_key}."
        commit_sha = client.create_commit(commit_message, tree_sha, [base_sha])
        client.create_ref(f"refs/heads/{branch}", commit_sha)
        pr = client.create_pull(title, body, branch, base_branch)
    except GitHubAPIError as exc:
        error_detail = f"{type(exc).__name__} status={exc.status_code}: {str(exc)[:300]}"
        record = _persist_pull_request(
            repository_id=repository_id, patch=patch_snapshot, approval_id=approval_id,
            status="FAILED", dry_run=False, full_name=full_name,
            base_branch=base_branch, head_branch=branch,
            pr_number=None, pr_url="", title=title, body=body, error_detail=error_detail,
            user_id=user_id, db_path=db_path,
        )
        record_audit_event("pull_request.failed", "pull_request", record["id"], actor_user_id=user_id, detail={"repository_id": repository_id, "candidate_patch_id": candidate_patch_id, "error_type": type(exc).__name__, "status_code": exc.status_code}, db_path=db_path)
        raise

    record = _persist_pull_request(
        repository_id=repository_id, patch=patch_snapshot, approval_id=approval_id,
        status="OPEN", dry_run=False, full_name=full_name,
        base_branch=base_branch, head_branch=branch,
        pr_number=int(pr["number"]) if pr.get("number") is not None else None,
        pr_url=str(pr.get("html_url") or ""), title=title, body=body, error_detail="",
        user_id=user_id, db_path=db_path,
    )
    record_audit_event("pull_request.created", "pull_request", record["id"], actor_user_id=user_id, detail={"repository_id": repository_id, "candidate_patch_id": candidate_patch_id, "pr_number": record["pr_number"], "head_branch": branch, "base_branch": base_branch}, db_path=db_path)
    try:
        record_notification_event(
            repository_id, "pull_request.created", severity="INFO",
            title=f"Pull request opened: {title}",
            body=f"Pull request {record['pr_url'] or record['pr_number']} opened for {patch_snapshot.component}.",
            payload={"pull_request_id": record["id"], "pr_number": record["pr_number"], "pr_url": record["pr_url"]},
            user_id=user_id, db_path=db_path,
        )
    except Exception:
        pass
    return record


def _persist_pull_request(
    *,
    repository_id: str,
    patch: CandidatePatch,
    approval_id: str | None,
    status: str,
    dry_run: bool,
    full_name: str,
    base_branch: str,
    head_branch: str,
    pr_number: int | None,
    pr_url: str,
    title: str,
    body: str,
    error_detail: str,
    user_id: str | None,
    db_path: str | Path | None,
) -> dict[str, Any]:
    with db_session(db_path) as session:
        rec = PullRequest(
            id=_new_id("pr"),
            repository_id=repository_id,
            candidate_patch_id=patch.id,
            repair_plan_id=patch.repair_plan_id,
            finding_key=patch.finding_key,
            status=status,
            dry_run=bool(dry_run),
            provider_repo_full_name=full_name,
            base_branch=base_branch,
            head_branch=head_branch,
            pr_number=pr_number,
            pr_url=pr_url,
            pr_title=title,
            pr_body=body,
            patch_sha256=patch.patch_sha256,
            approval_id=approval_id,
            error_detail=error_detail[:1000],
            created_by_user_id=user_id,
            created_at=_now(),
            metadata_json={"component": patch.component},
        )
        session.add(rec)
        session.flush()
        return _pr_dict(rec)


def list_pull_requests(
    repository_id: str,
    candidate_patch_id: str | None = None,
    limit: int = 50,
    offset: int = 0,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    with db_session(db_path) as session:
        stmt = select(PullRequest).where(PullRequest.repository_id == repository_id)
        if candidate_patch_id:
            stmt = stmt.where(PullRequest.candidate_patch_id == candidate_patch_id)
        total = len(session.scalars(stmt).all())
        rows = session.scalars(
            stmt.order_by(PullRequest.created_at.desc()).limit(max(1, min(limit, 200))).offset(max(0, offset))
        ).all()
        return {"total": total, "limit": limit, "offset": offset, "items": [_pr_dict(r) for r in rows]}


def get_pull_request(repository_id: str, pr_id: str, db_path: str | Path | None = None) -> dict[str, Any] | None:
    with db_session(db_path) as session:
        rec = session.get(PullRequest, pr_id)
        if not rec or rec.repository_id != repository_id:
            return None
        return _pr_dict(rec)


def _approval_dict(r: Approval) -> dict[str, Any]:
    return {
        "id": r.id,
        "repository_id": r.repository_id,
        "candidate_patch_id": r.candidate_patch_id,
        "finding_key": r.finding_key,
        "decision": r.decision,
        "note": r.note or "",
        "verification_run_id": r.verification_run_id,
        "decided_by_user_id": r.decided_by_user_id,
        "created_at": _dt(r.created_at),
        "metadata": r.metadata_json or {},
    }


def _pr_dict(r: PullRequest) -> dict[str, Any]:
    return {
        "id": r.id,
        "repository_id": r.repository_id,
        "candidate_patch_id": r.candidate_patch_id,
        "repair_plan_id": r.repair_plan_id,
        "finding_key": r.finding_key,
        "status": r.status,
        "dry_run": bool(r.dry_run),
        "provider_repo_full_name": r.provider_repo_full_name,
        "base_branch": r.base_branch,
        "head_branch": r.head_branch,
        "pr_number": r.pr_number,
        "pr_url": r.pr_url or "",
        "pr_title": r.pr_title or "",
        "pr_body": r.pr_body or "",
        "patch_sha256": r.patch_sha256,
        "approval_id": r.approval_id,
        "error_detail": r.error_detail or "",
        "created_by_user_id": r.created_by_user_id,
        "created_at": _dt(r.created_at),
        "metadata": r.metadata_json or {},
    }
