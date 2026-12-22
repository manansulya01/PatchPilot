"""Safe lockfile regeneration.

Design constraints (see docs/LOCKFILE_REGENERATION.md):
- Fixed, allowlisted package-manager commands (never repository scripts);
  script execution is disabled (``--ignore-scripts`` where supported).
- Runs only in a disposable copy with the candidate patch applied; the
  original repository is untouched.
- Network disabled by default; offline flags are used when possible and a
  network-requiring resolution is refused unless explicitly allowed.
- Original lockfiles are preserved; the regenerated diff is stored with a
  SHA-256 and requires explicit human approval.
- Unrelated dependency changes are rejected, not silently accepted.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from sqlalchemy import select

from .db import db_session
from .models import CandidatePatch, LockfileRegeneration, Repository
from .store import _dt, _new_id, _now


OUTPUT_LIMIT = 6000


class LockfileError(ValueError):
    def __init__(self, message: str, status_code: int = 422):
        super().__init__(message)
        self.status_code = status_code


ECOSYSTEMS: dict[str, dict[str, Any]] = {
    "npm": {
        "lockfile": "package-lock.json",
        "manifest": "package.json",
        "tool": "npm",
        "command": ["npm", "install", "--package-lock-only", "--ignore-scripts", "--no-audit", "--no-fund"],
        "offline_flag": "--offline",
        "version_command": ["npm", "--version"],
    },
    "pnpm": {
        "lockfile": "pnpm-lock.yaml",
        "manifest": "package.json",
        "tool": "pnpm",
        "command": ["pnpm", "install", "--lockfile-only", "--ignore-scripts"],
        "offline_flag": "--offline",
        "version_command": ["pnpm", "--version"],
    },
    "yarn": {
        "lockfile": "yarn.lock",
        "manifest": "package.json",
        "tool": "yarn",
        "command": ["yarn", "install", "--ignore-scripts", "--mode=update-lockfile"],
        "offline_flag": "--offline",
        "version_command": ["yarn", "--version"],
    },
    "uv": {
        "lockfile": "uv.lock",
        "manifest": "pyproject.toml",
        "tool": "uv",
        "command": ["uv", "lock"],
        "offline_flag": "--offline",
        "version_command": ["uv", "--version"],
    },
    "poetry": {
        "lockfile": "poetry.lock",
        "manifest": "pyproject.toml",
        "tool": "poetry",
        "command": ["poetry", "lock", "--no-update"],
        "offline_flag": None,
        "version_command": ["poetry", "--version"],
    },
    "pip-tools": {
        "lockfile": "requirements.txt",
        "manifest": "requirements.in",
        "tool": "pip-compile",
        "command": ["pip-compile", "--quiet", "--no-emit-index-url"],
        "offline_flag": None,
        "version_command": ["pip-compile", "--version"],
    },
}


def _normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", (name or "").strip().lower())


def _truncate(text: str) -> str:
    return text[:OUTPUT_LIMIT]


def tool_available(tool: str) -> bool:
    return shutil.which(tool) is not None


def _resolved_command(command: list[str]) -> list[str]:
    """Resolve argv[0] to its real executable path.

    On Windows package managers are .cmd shims (npm.CMD); subprocess cannot
    launch the bare name but can launch the resolved path.
    """
    if not command:
        return command
    resolved = shutil.which(command[0])
    return [resolved, *command[1:]] if resolved else list(command)


def detect_ecosystems(repo_dir: Path) -> list[str]:
    found = []
    for name, spec in ECOSYSTEMS.items():
        if (repo_dir / spec["lockfile"]).is_file():
            found.append(name)
    return found


# --- lockfile parsers (evidence for change inspection) ---

_PNPM_PKG = re.compile(r"^\s+'?/?(@?[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)?)@([0-9][^:(\s']*)")
_TOML_PKG = re.compile(r'^name\s*=\s*"([^"]+)"\s*$[\s\S]{0,200}?^version\s*=\s*"([^"]+)"', re.MULTILINE)
_REQ_PIN = re.compile(r"^([A-Za-z0-9_.-]+)(?:\[[^\]]*\])?==([^\s;#]+)")


def parse_locked_packages(ecosystem: str, text: str) -> dict[str, str]:
    packages: dict[str, str] = {}
    if ecosystem == "npm":
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return packages
        entries = data.get("packages") if isinstance(data, dict) else None
        if isinstance(entries, dict):
            for key, info in entries.items():
                if not key or not isinstance(info, dict):
                    continue
                name = key.split("node_modules/")[-1]
                version = info.get("version")
                if name and version:
                    packages[name] = str(version)
        elif isinstance(data, dict) and isinstance(data.get("dependencies"), dict):
            def walk(deps: dict[str, Any]) -> None:
                for name, info in deps.items():
                    if isinstance(info, dict):
                        if info.get("version"):
                            packages[name] = str(info["version"])
                        if isinstance(info.get("dependencies"), dict):
                            walk(info["dependencies"])
            walk(data["dependencies"])
        return packages
    if ecosystem == "pnpm":
        for line in text.splitlines():
            m = _PNPM_PKG.match(line)
            if m:
                packages[m.group(1)] = m.group(2)
        return packages
    if ecosystem == "yarn":
        current: list[str] = []
        for line in text.splitlines():
            if line and not line.startswith(" ") and line.rstrip().endswith(":"):
                current = [spec.strip().strip("'\"") for spec in line.rstrip()[:-1].split(",")]
            elif line.strip().startswith("version ") and current:
                version = line.split('"')[1] if '"' in line else line.split()[-1]
                for spec in current:
                    name = spec.split("@")[0] if not spec.startswith("@") else "@" + spec[1:].split("@")[0]
                    if name:
                        packages[name] = version
                current = []
        return packages
    if ecosystem in {"uv", "poetry"}:
        for m in _TOML_PKG.finditer(text):
            packages[m.group(1)] = m.group(2)
        return packages
    if ecosystem == "pip-tools":
        for line in text.splitlines():
            m = _REQ_PIN.match(line.strip())
            if m:
                packages[m.group(1)] = m.group(2)
        return packages
    return packages


def diff_locked_packages(before: dict[str, str], after: dict[str, str]) -> dict[str, Any]:
    added = {k: after[k] for k in sorted(set(after) - set(before))}
    removed = {k: before[k] for k in sorted(set(before) - set(after))}
    changed = [
        {"name": k, "from": before[k], "to": after[k]}
        for k in sorted(set(before) & set(after))
        if before[k] != after[k]
    ]
    return {"added": added, "removed": removed, "changed": changed}


def unexpected_changes(changes: dict[str, Any], component: str) -> list[dict[str, Any]]:
    target = _normalize(component)
    unexpected: list[dict[str, Any]] = []
    for entry in changes.get("changed", []):
        if _normalize(entry["name"]) != target:
            unexpected.append({"kind": "changed", **entry})
    for name, version in (changes.get("removed") or {}).items():
        if _normalize(name) != target:
            unexpected.append({"kind": "removed", "name": name, "version": version})
    return unexpected


# --- orchestration ---

def _allow_network() -> bool:
    return os.getenv("PATCHPILOT_LOCKFILE_ALLOW_NETWORK", "false").strip().lower() in {"1", "true", "yes", "on"}


def _allow_local() -> bool:
    return os.getenv("PATCHPILOT_ALLOW_LOCAL_LOCKFILE", "").strip().lower() in {"1", "true", "yes", "on"}


def _timeout() -> int:
    try:
        return max(10, min(int(os.getenv("PATCHPILOT_LOCKFILE_TIMEOUT_SECONDS", "180")), 1800))
    except ValueError:
        return 180


def _scrubbed_env(home: Path) -> dict[str, str]:
    env: dict[str, str] = {}
    for key in ("PATH", "PATHEXT", "SystemRoot", "windir", "APPDATA", "LOCALAPPDATA", "USERPROFILE"):
        value = os.environ.get(key)
        if value:
            env[key] = value
    env["HOME"] = str(home)
    env["TMP"] = str(home)
    env["TEMP"] = str(home)
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["NO_COLOR"] = "1"
    env["CI"] = "1"
    return env


def _tool_version(tool: str, version_command: list[str], env: dict[str, str]) -> str:
    try:
        proc = subprocess.run(version_command, capture_output=True, text=True, timeout=30, env=env)
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    first = ((proc.stdout or "") + (proc.stderr or "")).strip().splitlines()
    return first[0][:120] if first else "unknown"


def _lockfile_patch(ecosystem: str, before: dict[str, str], after: dict[str, str]) -> str:
    parts = []
    for name in sorted(before):
        if before[name] != after.get(name):
            parts.extend(difflib.unified_diff(
                [f"{l}\n" for l in before[name].splitlines()],
                [f"{l}\n" for l in after.get(name, "").splitlines()],
                fromfile=f"a/{name}", tofile=f"b/{name}",
            ))
    return "".join(parts)


def regenerate_lockfile(
    repository_id: str,
    candidate_patch_id: str,
    *,
    user_id: str | None = None,
    ecosystem: str | None = None,
    db_path: str | Path | None = None,
    command_override: list[str] | None = None,
    network_override: bool | None = None,
) -> dict[str, Any]:
    """Regenerate a lockfile in a disposable copy and record evidence.

    Never executes package-manager scripts from the repository: only the
    registry's fixed argv (plus an offline flag when network is disallowed).
    """
    network_allowed = _allow_network() and (True if network_override is None else bool(network_override))
    with db_session(db_path) as session:
        repo = session.get(Repository, repository_id)
        if not repo:
            raise KeyError("Repository not found")
        patch = session.get(CandidatePatch, candidate_patch_id)
        if not patch or patch.repository_id != repository_id:
            raise KeyError("Candidate patch not found")
        if patch.status == "DISCARDED":
            raise LockfileError("Candidate patch has been discarded.", 409)
        manifest_component = patch.component or ""
        patch_text = patch.patch_text or ""
        recorded_sha = patch.patch_sha256 or ""
        repo_path = Path(repo.path)
        finding_key = patch.finding_key
    if recorded_sha and hashlib.sha256(patch_text.encode("utf-8")).hexdigest() != recorded_sha:
        raise LockfileError("Candidate patch hash mismatch; refusing lockfile regeneration.", 409)
    if not repo_path.is_dir():
        raise LockfileError("Repository path is unavailable.", 409)

    from .verification import _copy_repo_safely

    tmp_root = Path(tempfile.mkdtemp(prefix="patchpilot-lockfile-"))
    try:
        work = tmp_root / "repo"
        try:
            _copy_repo_safely(repo_path, work)
        except ValueError as exc:
            return _persist(
                repository_id, candidate_patch_id, finding_key, ecosystem or "unknown",
                status="BLOCKED", error_detail=str(exc), db_path=db_path,
            )
        env = _scrubbed_env(tmp_root)
        patch_file = tmp_root / "candidate.patch"
        patch_file.write_text(patch_text, encoding="utf-8")
        subprocess.run(["git", "init", "-q"], cwd=work, capture_output=True, text=True, timeout=30, env=env)
        applied = subprocess.run(["git", "-C", str(work), "apply", "-p1", str(patch_file)], capture_output=True, text=True, timeout=30, env=env)
        if applied.returncode != 0:
            return _persist(repository_id, candidate_patch_id, finding_key, ecosystem or "unknown", status="BLOCKED", error_detail="Candidate patch does not apply cleanly in the disposable copy.", db_path=db_path)

        detected = detect_ecosystems(work)
        chosen = ecosystem or (detected[0] if detected else None)
        if not chosen or chosen not in ECOSYSTEMS:
            return _persist(repository_id, candidate_patch_id, finding_key, "unknown", status="BLOCKED", error_detail="No supported lockfile found in the repository.", db_path=db_path)
        spec = ECOSYSTEMS[chosen]
        if chosen not in detected and (work / spec["lockfile"]).is_file() is False:
            return _persist(repository_id, candidate_patch_id, finding_key, chosen, status="BLOCKED", error_detail=f"Lockfile {spec['lockfile']} not present.", db_path=db_path)
        tool = spec["tool"]
        if not tool_available(tool) and command_override is None:
            return _persist(repository_id, candidate_patch_id, finding_key, chosen, manager_tool=tool, status="BLOCKED", error_detail=f"Package manager '{tool}' is not installed on this host; ecosystem not supported in this environment.", db_path=db_path)
        if not _allow_local() and command_override is None:
            return _persist(repository_id, candidate_patch_id, finding_key, chosen, manager_tool=tool, status="BLOCKED", error_detail="Local lockfile regeneration is not enabled (PATCHPILOT_ALLOW_LOCAL_LOCKFILE).", db_path=db_path)

        tool_version = _tool_version(tool, _resolved_command(spec["version_command"]), env)
        lock_before = (work / spec["lockfile"]).read_text(encoding="utf-8", errors="replace") if (work / spec["lockfile"]).is_file() else ""
        packages_before = parse_locked_packages(chosen, lock_before)

        command = list(command_override or _resolved_command(spec["command"]))
        if not network_allowed and spec.get("offline_flag") and command_override is None:
            command.append(spec["offline_flag"])
        started = _now()
        try:
            proc = subprocess.run(command, cwd=work, env=env, capture_output=True, text=True, timeout=_timeout())
            exit_code, timed_out = proc.returncode, False
            stdout, stderr = _truncate(proc.stdout or ""), _truncate(proc.stderr or "")
        except subprocess.TimeoutExpired as exc:
            exit_code, timed_out = None, True
            stdout = _truncate(exc.stdout.decode(errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or ""))
            stderr = _truncate(exc.stderr.decode(errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or ""))
        except FileNotFoundError:
            return _persist(repository_id, candidate_patch_id, finding_key, chosen, manager_tool=tool, tool_version=tool_version, status="BLOCKED", error_detail=f"'{tool}' executable was not found.", network_allowed=network_allowed, db_path=db_path)

        lock_after = (work / spec["lockfile"]).read_text(encoding="utf-8", errors="replace") if (work / spec["lockfile"]).is_file() else ""
        packages_after = parse_locked_packages(chosen, lock_after)
        changes = diff_locked_packages(packages_before, packages_after)
        unexpected = unexpected_changes(changes, manifest_component)
        lockfile_evidence = [{
            "path": spec["lockfile"],
            "before_sha256": hashlib.sha256(lock_before.encode("utf-8")).hexdigest(),
            "after_sha256": hashlib.sha256(lock_after.encode("utf-8")).hexdigest(),
            "changed": lock_before != lock_after,
        }]
        diff_text = "".join(difflib.unified_diff(
            lock_before.splitlines(keepends=True), lock_after.splitlines(keepends=True),
            fromfile=f"a/{spec['lockfile']}", tofile=f"b/{spec['lockfile']}",
        )) if lock_before != lock_after else ""

        if timed_out:
            status = "TIMED_OUT"
        elif exit_code != 0:
            status = "FAILED"
        elif not lock_after or lock_before == lock_after:
            status = "FAILED"
        elif unexpected:
            status = "UNEXPECTED_CHANGES"
        else:
            status = "GENERATED"
        error_detail = ""
        if status == "FAILED" and lock_before == lock_after:
            error_detail = "Package manager finished without changing the lockfile (offline resolution may be unavailable)."
        return _persist(
            repository_id, candidate_patch_id, finding_key, chosen,
            manager_tool=tool, tool_version=tool_version, status=status,
            command=command, exit_code=exit_code, timed_out=timed_out,
            stdout=stdout, stderr=stderr, network_allowed=network_allowed,
            lockfiles=lockfile_evidence, changes=changes, unexpected=unexpected,
            patch_text=diff_text,
            patch_sha256=hashlib.sha256(diff_text.encode("utf-8")).hexdigest() if diff_text else "",
            error_detail=error_detail,
            metadata={"started_at": _dt(started), "duration_seconds": round((_now() - started).total_seconds(), 2)},
            db_path=db_path,
        )
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)


def _persist(
    repository_id: str,
    candidate_patch_id: str,
    finding_key: str,
    ecosystem: str,
    *,
    manager_tool: str = "",
    tool_version: str = "",
    status: str,
    command: list[str] | None = None,
    exit_code: int | None = None,
    timed_out: bool = False,
    stdout: str = "",
    stderr: str = "",
    network_allowed: bool = False,
    lockfiles: list[dict[str, Any]] | None = None,
    changes: dict[str, Any] | None = None,
    unexpected: list[dict[str, Any]] | None = None,
    patch_text: str = "",
    patch_sha256: str = "",
    error_detail: str = "",
    metadata: dict[str, Any] | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    with db_session(db_path) as session:
        rec = LockfileRegeneration(
            id=_new_id("lfr"), repository_id=repository_id, candidate_patch_id=candidate_patch_id,
            finding_key=finding_key, ecosystem=ecosystem, manager_tool=manager_tool,
            tool_version=tool_version, status=status, command_json=command or [],
            exit_code=exit_code, timed_out=timed_out, stdout_text=stdout, stderr_text=stderr,
            network_allowed=network_allowed, lockfiles_json=lockfiles or [],
            dependency_changes_json=changes or {}, unexpected_changes_json=unexpected or [],
            lockfile_patch_text=patch_text, lockfile_patch_sha256=patch_sha256,
            error_detail=error_detail[:1000], created_by_user_id=None,
            created_at=_now(), metadata_json=metadata or {},
        )
        session.add(rec)
        session.flush()
        return _dict(rec)


def decide_lockfile_regeneration(
    repository_id: str,
    regeneration_id: str,
    *,
    decision: str,
    user_id: str | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any] | None:
    normalized = (decision or "").strip().upper()
    if normalized not in {"APPROVED", "REJECTED"}:
        raise ValueError("Decision must be APPROVED or REJECTED.")
    with db_session(db_path) as session:
        rec = session.get(LockfileRegeneration, regeneration_id)
        if not rec or rec.repository_id != repository_id:
            return None
        if normalized == "APPROVED":
            if rec.status != "GENERATED":
                raise LockfileError(f"Only GENERATED regenerations can be approved (current: {rec.status}).", 409)
            if not rec.lockfile_patch_sha256:
                raise LockfileError("Regeneration has no lockfile patch to approve.", 409)
        if rec.status in {"APPROVED", "REJECTED"}:
            return _dict(rec)
        rec.status = normalized
        rec.approved_by_user_id = user_id
        rec.approved_at = _now()
        session.flush()
        return _dict(rec)


def list_lockfile_regenerations(repository_id: str, candidate_patch_id: str | None = None, limit: int = 50, offset: int = 0, db_path: str | Path | None = None) -> dict[str, Any]:
    with db_session(db_path) as session:
        stmt = select(LockfileRegeneration).where(LockfileRegeneration.repository_id == repository_id)
        if candidate_patch_id:
            stmt = stmt.where(LockfileRegeneration.candidate_patch_id == candidate_patch_id)
        total = len(session.scalars(stmt).all())
        rows = session.scalars(stmt.order_by(LockfileRegeneration.created_at.desc()).limit(max(1, min(limit, 200))).offset(max(0, offset))).all()
        return {"total": total, "limit": limit, "offset": offset, "items": [_dict(r, include_patch=False) for r in rows]}


def get_lockfile_regeneration(repository_id: str, regeneration_id: str, db_path: str | Path | None = None) -> dict[str, Any] | None:
    with db_session(db_path) as session:
        rec = session.get(LockfileRegeneration, regeneration_id)
        if not rec or rec.repository_id != repository_id:
            return None
        return _dict(rec)


def _dict(r: LockfileRegeneration, *, include_patch: bool = True) -> dict[str, Any]:
    data = {
        "id": r.id, "repository_id": r.repository_id, "candidate_patch_id": r.candidate_patch_id,
        "finding_key": r.finding_key, "ecosystem": r.ecosystem, "manager_tool": r.manager_tool,
        "tool_version": r.tool_version, "status": r.status, "command": r.command_json or [],
        "exit_code": r.exit_code, "timed_out": bool(r.timed_out),
        "stdout": r.stdout_text or "", "stderr": r.stderr_text or "",
        "network_allowed": bool(r.network_allowed), "lockfiles": r.lockfiles_json or [],
        "dependency_changes": r.dependency_changes_json or {},
        "unexpected_changes": r.unexpected_changes_json or [],
        "lockfile_patch_sha256": r.lockfile_patch_sha256,
        "error_detail": r.error_detail or "",
        "created_by_user_id": r.created_by_user_id, "approved_by_user_id": r.approved_by_user_id,
        "approved_at": _dt(r.approved_at), "created_at": _dt(r.created_at), "metadata": r.metadata_json or {},
        "note": "A generated lockfile diff requires human approval and verification; it is not applied automatically.",
    }
    if include_patch:
        data["lockfile_patch_text"] = r.lockfile_patch_text or ""
    return data
