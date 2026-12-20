from __future__ import annotations

import difflib
import hashlib
import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from sqlalchemy import select

from patch_guard import inspect_patch

from .db import db_session
from .models import CandidatePatch, Finding, RepairPlan, Repository
from .store import _new_id, _now, _dt


class CandidatePatchError(ValueError):
    def __init__(self, message: str, status_code: int = 422):
        super().__init__(message)
        self.status_code = status_code


def _normalize_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


_REQ_LINE = re.compile(
    r"^(?P<indent>\s*)(?P<name>[A-Za-z0-9_.-]+)(?P<extras>\s*\[[^\]]*\])?(?P<ws>\s*)(?P<op>===|==|~=|>=|<=|>|<)\s*(?P<ver>[^\s;,\]]+)(?P<rest>.*)$"
)
_PKG_JSON = re.compile(r'"(?P<name>[^"]+)"\s*:\s*"(?P<prefix>[\^~><=\s]*)(?P<ver>[^"\s]+)"')
_QUOTED_REQ = re.compile(r"(?P<q>[\"'])(?P<name>[A-Za-z0-9_.-]+)(?P<ws>\s*)(?P<op>===|==|~=|>=|<=|>|<)\s*(?P<ver>[^\s;,\"']+)(?P=q)")


def _bump_requirement_lines(text: str, component: str, installed: str, target: str) -> tuple[str, int]:
    wanted = _normalize_name(component)
    out: list[str] = []
    replacements = 0
    for line in text.splitlines(keepends=True):
        newline = "\n" if line.endswith("\n") else ""
        body = line[: -len(newline)] if newline else line
        match = _REQ_LINE.match(body)
        if not match or _normalize_name(match.group("name")) != wanted or match.group("ver").strip("\"'") != installed:
            out.append(line)
            continue
        start, end = match.span("ver")
        out.append(body[:start] + target + body[end:] + newline)
        replacements += 1
    return "".join(out), replacements


def _bump_package_json(text: str, component: str, installed: str, target: str) -> tuple[str, int]:
    replacements = 0

    def repl(match: re.Match[str]) -> str:
        nonlocal replacements
        if _normalize_name(match.group("name")) != _normalize_name(component):
            return match.group(0)
        if match.group("ver") != installed:
            return match.group(0)
        replacements += 1
        prefix = match.group("prefix") or ""
        return f'"{match.group("name")}": "{prefix}{target}"'

    return _PKG_JSON.sub(repl, text), replacements


def _bump_quoted_requirements(text: str, component: str, installed: str, target: str) -> tuple[str, int]:
    replacements = 0
    wanted = _normalize_name(component)

    def repl(match: re.Match[str]) -> str:
        nonlocal replacements
        if _normalize_name(match.group("name")) != wanted or match.group("ver") != installed:
            return match.group(0)
        replacements += 1
        q = match.group("q")
        return f"{q}{match.group('name')}{match.group('ws')}{match.group('op')}{target}{q}"

    return _QUOTED_REQ.sub(repl, text), replacements


def bump_manifest_text(filename: str, text: str, component: str, installed: str, target: str) -> tuple[str, int]:
    lower = filename.lower()
    base = Path(lower).name
    if base == "package.json":
        return _bump_package_json(text, component, installed, target)
    if lower.endswith((".txt", ".in")) or base in {"pipfile", "pyproject.toml", "setup.cfg", "setup.py", "poetry.lock"}:
        new_text, count = _bump_requirement_lines(text, component, installed, target)
        if count == 0:
            new_text, count = _bump_quoted_requirements(text, component, installed, target)
        else:
            # Also cover quoted entries elsewhere in the same file, but only
            # ones still pinning the installed version.
            new_text, quoted_count = _bump_quoted_requirements(new_text, component, installed, target)
            count += quoted_count
        return new_text, count
    new_text, count = _bump_quoted_requirements(text, component, installed, target)
    if count == 0:
        new_text, count = _bump_requirement_lines(text, component, installed, target)
    return new_text, count


def _within_root(root: Path, relative: str) -> Path:
    candidate = (root / relative).resolve()
    if root.resolve() not in candidate.parents and candidate != root.resolve():
        raise CandidatePatchError("Source file path escapes the repository root.", 422)
    return candidate


MAX_PATCH_BYTES = 1_000_000


def _read_source_file(path: Path) -> str | None:
    """Read a manifest file, refusing symlinks and non-regular files."""
    try:
        if path.is_symlink() or not path.is_file():
            return None
        stat = path.stat()
    except OSError:
        return None
    if stat.st_size > MAX_PATCH_BYTES:
        return None
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _base_commit_sha(repo_path: Path) -> str | None:
    if not (repo_path / ".git").exists():
        return None
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo_path), "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=10,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return proc.stdout.strip() if proc.returncode == 0 and proc.stdout.strip() else None


def _apply_check(originals: dict[str, str], patch_text: str) -> dict[str, Any]:
    try:
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
        with tempfile.TemporaryDirectory(prefix="patchpilot-applycheck-") as tmp:
            root = Path(tmp)
            for rel, content in originals.items():
                dest = (root / rel).resolve()
                if root.resolve() not in dest.parents and dest != root.resolve():
                    return {"status": "FAILED", "exit_code": None, "detail": f"Patch path escapes the temporary root: {rel}"}
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(content, encoding="utf-8")
            patch_file = root / "candidate.patch"
            patch_file.write_text(patch_text, encoding="utf-8")
            proc = subprocess.run(
                ["git", "-C", str(root), "apply", "--check", "-p1", str(patch_file)],
                capture_output=True, text=True, timeout=30, env=env,
            )
            detail = (proc.stderr or proc.stdout or "").strip()[:500]
            return {
                "status": "PASSED" if proc.returncode == 0 else "FAILED",
                "exit_code": proc.returncode,
                "detail": detail,
            }
    except FileNotFoundError:
        return {"status": "UNAVAILABLE", "exit_code": None, "detail": "git executable not found; apply check skipped."}
    except Exception as exc:  # subprocess errors/timeouts stay evidence, not crashes
        return {"status": "UNAVAILABLE", "exit_code": None, "detail": f"Apply check unavailable ({type(exc).__name__})."}


def generate_candidate_patch(
    repository_id: str,
    repair_plan_id: str,
    *,
    user_id: str | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Generate a deterministic candidate patch for an actionable plan.

    The repository working tree is never modified: the patch is computed
    from file contents read-only, validated with `git apply --check` in a
    temporary copy, and stored with its SHA-256 for later stages.
    """
    now = _now()
    with db_session(db_path) as session:
        repo = session.get(Repository, repository_id)
        if not repo:
            raise KeyError("Repository not found")
        plan = session.get(RepairPlan, repair_plan_id)
        if not plan or plan.repository_id != repository_id:
            raise KeyError("Repair plan not found")
        finding = session.get(Finding, plan.finding_id) if plan.finding_id else None
        if finding is None:
            finding = session.scalar(
                select(Finding).where(Finding.repository_id == repository_id, Finding.finding_key == plan.finding_key)
            )
        if not finding:
            raise KeyError("Finding not found")
        if plan.strategy != "dependency_update" or not plan.actionable:
            blockers = "; ".join(str(b) for b in (plan.blockers_json or [])) or "Repair plan is not actionable."
            raise CandidatePatchError(f"Repair plan is not actionable for patch generation: {blockers}", 409)
        component = str((plan.metadata_json or {}).get("component") or finding.affected_component or "").strip()
        installed = finding.installed_version
        target = finding.target_version
        if not component or not installed or not target or installed == target:
            raise CandidatePatchError("Installed/target versions are not established by evidence; refusing to guess a patch.", 409)

        refs = plan.evidence_refs_json or {}
        source_files = list(refs.get("source_files") or finding.source_files_json or [])
        if not source_files:
            raise CandidatePatchError("No source files recorded for this finding; cannot generate a deterministic patch.", 409)

        repo_root = Path(repo.path).resolve()
        originals: dict[str, str] = {}
        changed_files: list[str] = []
        diff_parts: list[str] = []
        total_replacements = 0
        for rel in source_files:
            path = _within_root(repo_root, str(rel))
            text = _read_source_file(path)
            if text is None:
                continue
            new_text, count = bump_manifest_text(str(rel), text, component, installed, target)
            if count and new_text != text:
                total_replacements += count
                changed_files.append(str(rel))
                originals[str(rel)] = text
                diff_parts.extend(
                    difflib.unified_diff(
                        text.splitlines(keepends=True),
                        new_text.splitlines(keepends=True),
                        fromfile=f"a/{rel}",
                        tofile=f"b/{rel}",
                    )
                )
        if total_replacements == 0 or not changed_files:
            raise CandidatePatchError(
                "No deterministic manifest change found: no recorded source file pins the installed version of the component.",
                422,
            )
        patch_text = "".join(diff_parts)
        if len(patch_text.encode("utf-8")) > MAX_PATCH_BYTES:
            raise CandidatePatchError("Generated patch exceeds the size limit; refusing to store an oversized patch.", 422)
        patch_sha = hashlib.sha256(patch_text.encode("utf-8")).hexdigest()
        guard = inspect_patch(patch_text)
        apply_check = _apply_check(originals, patch_text)
        validation = {
            "patch_guard": guard,
            "apply_check": apply_check,
            "replacements": total_replacements,
            "note": "Validation is limited to heuristic preflight and git apply --check against the recorded file contents; no tests were executed.",
        }
        status = "GENERATED"
        if guard.get("status") == "REVIEW REQUIRED" or apply_check.get("status") == "FAILED":
            status = "VALIDATION_FAILED"

        patch = CandidatePatch(
            id=_new_id("cp"),
            repository_id=repository_id,
            repair_plan_id=plan.id,
            finding_id=finding.id,
            finding_key=finding.finding_key,
            investigation_id=plan.investigation_id,
            status=status,
            component=component,
            installed_version=installed,
            target_version=target,
            patch_text=patch_text,
            patch_sha256=patch_sha,
            changed_files_json=changed_files,
            base_commit_sha=_base_commit_sha(repo_root),
            validation_json=validation,
            created_by_user_id=user_id,
            created_at=now,
            metadata_json={"category": finding.category, "severity": finding.severity, "source_modified": False},
        )
        session.add(patch)
        session.flush()
        return _patch_dict(patch, include_text=True)


def list_candidate_patches(
    repository_id: str,
    finding_key: str | None = None,
    repair_plan_id: str | None = None,
    limit: int = 50,
    offset: int = 0,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    with db_session(db_path) as session:
        stmt = select(CandidatePatch).where(CandidatePatch.repository_id == repository_id)
        if finding_key:
            stmt = stmt.where(CandidatePatch.finding_key == finding_key)
        if repair_plan_id:
            stmt = stmt.where(CandidatePatch.repair_plan_id == repair_plan_id)
        total = len(session.scalars(stmt).all())
        rows = session.scalars(
            stmt.order_by(CandidatePatch.created_at.desc()).limit(max(1, min(limit, 200))).offset(max(0, offset))
        ).all()
        return {"total": total, "limit": limit, "offset": offset, "items": [_patch_dict(r, include_text=False) for r in rows]}


def get_candidate_patch(repository_id: str, patch_id: str, db_path: str | Path | None = None) -> dict[str, Any] | None:
    with db_session(db_path) as session:
        rec = session.get(CandidatePatch, patch_id)
        if not rec or rec.repository_id != repository_id:
            return None
        return _patch_dict(rec, include_text=True)


def discard_candidate_patch(
    repository_id: str,
    patch_id: str,
    *,
    reason: str | None = None,
    user_id: str | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any] | None:
    """Roll back a candidate patch.

    Candidate patches are never applied to the repository working tree by
    generation, so rollback only discards the stored patch record state;
    the source tree is untouched by construction.
    """
    with db_session(db_path) as session:
        rec = session.get(CandidatePatch, patch_id)
        if not rec or rec.repository_id != repository_id:
            return None
        if rec.status != "DISCARDED":
            rec.status = "DISCARDED"
            rec.discarded_at = _now()
            rec.discard_reason = (reason or "Discarded by maintainer request.")[:500]
            session.flush()
        data = _patch_dict(rec, include_text=True)
    data["rollback"] = {
        "source_modified": False,
        "note": "Candidate patches are generated read-only and never applied by PatchPilot; discarding the record is the complete rollback.",
    }
    return data


def _patch_dict(r: CandidatePatch, *, include_text: bool = False) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": r.id,
        "repository_id": r.repository_id,
        "repair_plan_id": r.repair_plan_id,
        "finding_id": r.finding_id,
        "finding_key": r.finding_key,
        "investigation_id": r.investigation_id,
        "status": r.status,
        "component": r.component,
        "installed_version": r.installed_version,
        "target_version": r.target_version,
        "patch_sha256": r.patch_sha256,
        "changed_files": r.changed_files_json or [],
        "base_commit_sha": r.base_commit_sha,
        "validation": r.validation_json or {},
        "created_by_user_id": r.created_by_user_id,
        "discarded_at": _dt(r.discarded_at),
        "discard_reason": r.discard_reason or "",
        "created_at": _dt(r.created_at),
        "metadata": r.metadata_json or {},
        "verification_status": "NOT_RUN",
    }
    if include_text:
        data["patch_text"] = r.patch_text or ""
    return data
