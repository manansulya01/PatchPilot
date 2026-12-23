from __future__ import annotations

import hashlib
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from sqlalchemy import select

from .config import get_settings
from .db import db_session
from .models import CandidatePatch, Repository, VerificationRun
from .store import _new_id, _now, _dt


ALLOWED_CHECKS: dict[str, dict[str, Any]] = {
    "pytest": {
        "description": "Run the repository test suite with pytest.",
        "local": [sys.executable, "-m", "pytest", "-q"],
        "docker": ["python", "-m", "pytest", "-q"],
    },
    "python_compile": {
        "description": "Byte-compile all Python sources without executing repository code.",
        "local": [sys.executable, "-m", "compileall", "-q", "."],
        "docker": ["python", "-m", "compileall", "-q", "."],
    },
}

OUTPUT_LIMIT = 8000
MAX_COPY_FILES = 5000
MAX_COPY_BYTES = 200 * 1024 * 1024
IGNORE_NAMES = {".git", ".hg", ".svn", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}


def _env_flag(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


def _backend_choice() -> str:
    choice = os.getenv("PATCHPILOT_VERIFICATION_BACKEND", "auto").strip().lower()
    return choice if choice in {"auto", "docker", "local"} else "auto"


def _docker_available() -> bool:
    docker = shutil.which("docker")
    if not docker:
        return False
    try:
        proc = subprocess.run([docker, "info"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return False
    return proc.returncode == 0


def _docker_version() -> str | None:
    docker = shutil.which("docker")
    if not docker:
        return None
    try:
        proc = subprocess.run([docker, "--version"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    first = (proc.stdout or "").strip().splitlines()
    return first[0] if first else None


def _truncate_output(text: str) -> tuple[str, bool]:
    if len(text) <= OUTPUT_LIMIT:
        return text, False
    return text[:OUTPUT_LIMIT], True


def _decode_output(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def _scrubbed_env(home: Path) -> dict[str, str]:
    env: dict[str, str] = {}
    for key in ("PATH", "PATHEXT", "SystemRoot", "windir"):
        value = os.environ.get(key)
        if value:
            env[key] = value
    env["HOME"] = str(home)
    env["TMP"] = str(home)
    env["TEMP"] = str(home)
    env["PYTHONNOUSERSITE"] = "1"
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["NO_COLOR"] = "1"
    return env


def _docker_command(name: str, copy_dir: Path, argv: list[str], image: str, user: str | None = None) -> list[str]:
    cmd = [
        "docker", "run", "--rm",
        "--name", name,
        "--label", "patchpilot.verification=true",
        "--network", "none",
        "--memory", "512m",
        "--cpus", "1",
        "--pids-limit", "128",
        "--ulimit", "nofile=256:256",
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "--read-only",
        "--tmpfs", "/tmp:size=256m,mode=1777",
        "--stop-timeout", "5",
        "-v", f"{copy_dir}:/work:rw",
        "-w", "/work",
        "-e", "PYTHONNOUSERSITE=1",
        "-e", "GIT_TERMINAL_PROMPT=0",
    ]
    if user:
        cmd += ["--user", user]
    cmd += [image, *argv]
    return cmd


def _check_copy_limits(src: Path) -> str | None:
    file_count = 0
    total_bytes = 0
    for root, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if d not in IGNORE_NAMES]
        for name in dirs + files:
            if (Path(root) / name).is_symlink():
                return "Repository contains symbolic links; refusing to copy it for verification."
        for name in files:
            file_count += 1
            try:
                total_bytes += (Path(root) / name).stat().st_size
            except OSError:
                continue
            if file_count > MAX_COPY_FILES:
                return f"Repository exceeds the verification copy limit of {MAX_COPY_FILES} files."
            if total_bytes > MAX_COPY_BYTES:
                return f"Repository exceeds the verification copy limit of {MAX_COPY_BYTES} bytes."
    return None


def _copy_repo_safely(src: Path, dest: Path) -> None:
    """Copy a repository tree, refusing any symlinks (dirs or files).

    shutil.copytree(symlinks=False) dereferences links, which would pull
    content from outside the repository into the disposable workspace.
    Refuse instead so verification never reads or writes outside the copy.
    """
    src_resolved = src.resolve()
    for root, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if d not in IGNORE_NAMES]
        for name in dirs + files:
            entry = Path(root) / name
            if entry.is_symlink():
                raise ValueError(f"Repository contains a symbolic link ({name}); refusing to copy it for verification.")
            try:
                resolved = entry.resolve()
            except OSError as exc:
                raise ValueError(f"Repository entry could not be resolved safely ({name}).") from exc
            if src_resolved not in resolved.parents and resolved != src_resolved:
                raise ValueError(f"Repository entry escapes the repository root ({name}); refusing to copy it.")
    shutil.copytree(
        src, dest, symlinks=False,
        ignore=shutil.ignore_patterns(*IGNORE_NAMES),
    )
    # Post-copy invariant: nothing in the copy is a symlink.
    for root, dirs, files in os.walk(dest):
        for name in dirs + files:
            if (Path(root) / name).is_symlink():
                raise ValueError("Verification copy unexpectedly contains a symbolic link; refusing to execute.")


def enqueue_verification(
    repository_id: str,
    candidate_patch_id: str,
    *,
    check_name: str = "pytest",
    mode: str = "patched",
    user_id: str | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Create a durable QUEUED verification run without executing it.

    The dedicated verification worker (or an inline drain in tests) claims
    it atomically. Payload validation mirrors create_and_run_verification.
    """
    if check_name not in ALLOWED_CHECKS:
        allowed = ", ".join(sorted(ALLOWED_CHECKS))
        raise ValueError(f"Unknown verification check '{check_name}'. Allowed checks: {allowed}.")
    if mode not in {"patched", "baseline"}:
        raise ValueError("Verification mode must be 'patched' or 'baseline'.")
    now = _now()
    with db_session(db_path) as session:
        repo = session.get(Repository, repository_id)
        if not repo:
            raise KeyError("Repository not found")
        patch = session.get(CandidatePatch, candidate_patch_id)
        if not patch or patch.repository_id != repository_id:
            raise KeyError("Candidate patch not found")
        run = VerificationRun(
            id=_new_id("ver"),
            repository_id=repository_id,
            candidate_patch_id=patch.id,
            repair_plan_id=patch.repair_plan_id,
            finding_key=patch.finding_key,
            check_name=check_name,
            mode=mode,
            status="QUEUED",
            runner_kind="not_run",
            isolation_level="none",
            patch_sha256=patch.patch_sha256,
            command_json=[],
            attempt_count=0,
            max_attempts=3,
            environment_json={
                "backend_choice": _backend_choice(),
                "platform": platform.platform(),
                "python_version": sys.version.split()[0],
                "docker_version": _docker_version(),
                "mode": mode,
                "check_name": check_name,
                "queued": True,
            },
            triggered_by_user_id=user_id,
            created_at=now,
            metadata_json={"base_commit_sha": patch.base_commit_sha},
        )
        session.add(run)
        session.flush()
        return _run_dict(run)


def claim_next_verification(worker_id: str, *, db_path: str | Path | None = None, now: Any = None) -> dict[str, Any] | None:
    """Atomically lease the oldest QUEUED run (conditional UPDATE)."""
    from datetime import timedelta as _td

    from sqlalchemy import update as _update

    current = now or _now()
    lease_seconds = int(get_settings().verification_lease_seconds)
    lease_expires = current + _td(seconds=lease_seconds)
    with db_session(db_path) as session:
        candidate = session.scalar(
            select(VerificationRun.id)
            .where(VerificationRun.status == "QUEUED")
            .order_by(VerificationRun.created_at.asc())
            .limit(1)
        )
        if not candidate:
            return None
        result = session.execute(
            _update(VerificationRun)
            .where(VerificationRun.id == candidate, VerificationRun.status == "QUEUED")
            .values(
                status="RUNNING",
                worker_id=worker_id,
                lease_expires_at=lease_expires,
                heartbeat_at=current,
                started_at=current,
                attempt_count=VerificationRun.attempt_count + 1,
            )
        )
        if not result.rowcount:
            return None
        session.flush()
        rec = session.get(VerificationRun, candidate)
        return _run_dict(rec) if rec else None


def heartbeat_verification(run_id: str, worker_id: str, *, db_path: str | Path | None = None) -> bool:
    from datetime import timedelta as _td

    current = _now()
    lease_expires = current + _td(seconds=int(get_settings().verification_lease_seconds))
    with db_session(db_path) as session:
        rec = session.get(VerificationRun, run_id)
        if not rec or rec.status != "RUNNING" or rec.worker_id != worker_id:
            return False
        rec.heartbeat_at = current
        rec.lease_expires_at = lease_expires
        session.flush()
        return True


def recover_stale_verifications(*, db_path: str | Path | None = None, now: Any = None) -> int:
    """Requeue RUNNING runs whose lease expired; fail exhausted attempts."""
    current = now or _now()
    recovered = 0
    with db_session(db_path) as session:
        rows = session.scalars(
            select(VerificationRun).where(
                VerificationRun.status == "RUNNING",
                VerificationRun.lease_expires_at.isnot(None),
                VerificationRun.lease_expires_at <= current,
            )
        ).all()
        for rec in rows:
            if (rec.attempt_count or 0) < (rec.max_attempts or 3):
                rec.status = "QUEUED"
                rec.worker_id = None
                rec.lease_expires_at = None
                rec.error_detail = "Lease expired; run requeued for retry."
            else:
                rec.status = "ERROR"
                rec.completed_at = current
                rec.lease_expires_at = None
                rec.error_detail = "Worker lease expired and retry attempts exhausted."
            recovered += 1
    return recovered


def execute_claimed_verification(
    run: dict[str, Any],
    *,
    worker_id: str | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Execute one already-claimed run (used by the dedicated worker)."""
    with db_session(db_path) as session:
        repo = session.get(Repository, run["repository_id"])
        patch = session.get(CandidatePatch, run["candidate_patch_id"])
        if not repo or not patch:
            raise KeyError("Verification repository or patch not found")
        repo_path = Path(repo.path)
        patch_status = patch.status
        patch_text = patch.patch_text or ""
        patch_validation = patch.validation_json or {}
        recorded_patch_sha = patch.patch_sha256 or ""
    outcome = _execute(
        run_id=run["id"],
        repo_path=repo_path,
        patch_status=patch_status,
        patch_text=patch_text,
        patch_validation=patch_validation,
        check_name=run["check_name"],
        mode=run["mode"],
        recorded_patch_sha=recorded_patch_sha,
    )
    return _finish_run(run["id"], outcome, db_path=db_path)


def drain_verifications(
    worker_id: str,
    *,
    max_jobs: int = 10,
    db_path: str | Path | None = None,
) -> int:
    """Claim and execute up to max_jobs queued runs (worker loop helper)."""
    recover_stale_verifications(db_path=db_path)
    done = 0
    for _ in range(max(0, int(max_jobs))):
        claimed = claim_next_verification(worker_id, db_path=db_path)
        if not claimed:
            break
        execute_claimed_verification(claimed, worker_id=worker_id, db_path=db_path)
        done += 1
    return done


def create_and_run_verification(
    repository_id: str,
    candidate_patch_id: str,
    *,
    check_name: str = "pytest",
    mode: str = "patched",
    user_id: str | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Run an allowlisted verification check for a candidate patch.

    The check executes in a disposable copy of the repository (patch
    applied only inside the copy for mode="patched"). Results are stored
    as bounded, typed evidence; a pass means only that this recorded check
    passed in this recorded environment.
    """
    if check_name not in ALLOWED_CHECKS:
        allowed = ", ".join(sorted(ALLOWED_CHECKS))
        raise ValueError(f"Unknown verification check '{check_name}'. Allowed checks: {allowed}.")
    if mode not in {"patched", "baseline"}:
        raise ValueError("Verification mode must be 'patched' or 'baseline'.")

    now = _now()
    with db_session(db_path) as session:
        repo = session.get(Repository, repository_id)
        if not repo:
            raise KeyError("Repository not found")
        patch = session.get(CandidatePatch, candidate_patch_id)
        if not patch or patch.repository_id != repository_id:
            raise KeyError("Candidate patch not found")
        run = VerificationRun(
            id=_new_id("ver"),
            repository_id=repository_id,
            candidate_patch_id=patch.id,
            repair_plan_id=patch.repair_plan_id,
            finding_key=patch.finding_key,
            check_name=check_name,
            mode=mode,
            status="QUEUED",
            runner_kind="not_run",
            isolation_level="none",
            patch_sha256=patch.patch_sha256,
            command_json=[],
            environment_json={
                "backend_choice": _backend_choice(),
                "platform": platform.platform(),
                "python_version": sys.version.split()[0],
                "docker_version": _docker_version(),
                "mode": mode,
                "check_name": check_name,
            },
            triggered_by_user_id=user_id,
            created_at=now,
            metadata_json={"base_commit_sha": patch.base_commit_sha},
        )
        session.add(run)
        session.flush()
        run_id = run.id
        repo_path = Path(repo.path)
        patch_status = patch.status
        patch_text = patch.patch_text or ""
        patch_validation = patch.validation_json or {}
        recorded_patch_sha = patch.patch_sha256 or ""

    outcome = _execute(
        run_id=run_id,
        repo_path=repo_path,
        patch_status=patch_status,
        patch_text=patch_text,
        patch_validation=patch_validation,
        check_name=check_name,
        mode=mode,
        recorded_patch_sha=recorded_patch_sha,
    )
    return _finish_run(run_id, outcome, db_path=db_path)


def _execute(
    *,
    run_id: str,
    repo_path: Path,
    patch_status: str,
    patch_text: str,
    patch_validation: dict[str, Any],
    check_name: str,
    mode: str,
    recorded_patch_sha: str = "",
) -> dict[str, Any]:
    started = time.monotonic()
    started_at = _now()
    base: dict[str, Any] = {
        "status": "ERROR",
        "runner_kind": "not_run",
        "isolation_level": "none",
        "command": [],
        "exit_code": None,
        "timed_out": False,
        "stdout": "",
        "stderr": "",
        "error_detail": "",
        "environment": {},
        "started_at": started_at,
    }

    def done(**updates: Any) -> dict[str, Any]:
        result = {**base, **updates}
        result["duration_ms"] = round((time.monotonic() - started) * 1000)
        result["completed_at"] = _now()
        return result

    if patch_status == "DISCARDED":
        return done(status="BLOCKED", error_detail="Candidate patch has been discarded; verification refused.")
    if recorded_patch_sha:
        actual_sha = hashlib.sha256((patch_text or "").encode("utf-8")).hexdigest()
        if actual_sha != recorded_patch_sha:
            return done(status="BLOCKED", error_detail="Candidate patch content hash does not match the recorded patch SHA-256; verification refused until a clean patch is generated.")
    apply_check = (patch_validation.get("apply_check") or {}) if isinstance(patch_validation, dict) else {}
    if apply_check.get("status") == "FAILED":
        return done(status="BLOCKED", error_detail="Candidate patch failed its recorded apply validation; verification refused until a clean patch is generated.")
    if not repo_path.is_dir():
        return done(status="BLOCKED", error_detail="Repository path is unavailable for verification.")

    choice = _backend_choice()
    docker_ok = _docker_available() if choice in {"auto", "docker"} else False
    local_allowed = _env_flag("PATCHPILOT_ALLOW_LOCAL_VERIFICATION")
    runner: str | None = None
    if choice == "local":
        if not local_allowed:
            return done(status="BLOCKED", error_detail="Local verification backend selected but PATCHPILOT_ALLOW_LOCAL_VERIFICATION is not enabled.")
        runner = "local"
    elif choice == "docker":
        if not docker_ok:
            return done(status="BLOCKED", error_detail="Docker verification backend selected but Docker is unavailable on this host.")
        runner = "docker"
    elif docker_ok:
        runner = "docker"
    elif local_allowed:
        runner = "local"
    else:
        return done(
            status="BLOCKED",
            error_detail="No isolated verification backend is available and local-copy execution is not explicitly allowed (PATCHPILOT_ALLOW_LOCAL_VERIFICATION).",
        )

    limit_error = _check_copy_limits(repo_path)
    if limit_error:
        return done(status="BLOCKED", error_detail=limit_error)

    settings = get_settings()
    timeout_seconds = int(settings.verification_timeout_seconds)
    tmp_root = Path(tempfile.mkdtemp(prefix="patchpilot-verify-"))
    try:
        work = tmp_root / "repo"
        try:
            _copy_repo_safely(repo_path, work)
        except ValueError as exc:
            return done(status="BLOCKED", error_detail=str(exc))
        env = _scrubbed_env(tmp_root)
        if mode == "patched":
            patch_file = tmp_root / "candidate.patch"
            patch_file.write_text(patch_text, encoding="utf-8")
            init = subprocess.run(["git", "init", "-q"], cwd=work, capture_output=True, text=True, timeout=30, env=env)
            if init.returncode != 0:
                return done(status="ERROR", error_detail="Failed to initialize disposable verification copy.", stderr=_truncate_output(_decode_output(init.stderr))[0])
            applied = subprocess.run(
                ["git", "-C", str(work), "apply", "-p1", str(patch_file)],
                capture_output=True, text=True, timeout=30, env=env,
            )
            if applied.returncode != 0:
                detail = _truncate_output((_decode_output(applied.stderr) or _decode_output(applied.stdout)).strip())[0]
                return done(status="ERROR", runner_kind=f"{runner}_disposable_copy", isolation_level="docker_container" if runner == "docker" else "temp_copy_process", error_detail=f"Candidate patch failed to apply in the disposable copy: {detail[:400]}")
        check = ALLOWED_CHECKS[check_name]
        if runner == "docker":
            image = settings.verification_image
            container_name = "patchpilot-verify-" + re.sub(r"[^a-zA-Z0-9-]", "-", run_id.lower())[:48]
            command = _docker_command(container_name, work, list(check["docker"]), image, user=settings.verification_container_user or None)
            runner_kind = "docker_container"
            isolation = "docker_container"
            environment = {"docker_image": image, "container_name": container_name, "network": "none", "container_user": settings.verification_container_user or "image_default"}
        else:
            command = list(check["local"])
            runner_kind = "local_copy_subprocess"
            isolation = "temp_copy_process"
            environment = {"note": "Local-copy backend executes in a disposable temp copy on this host; it is not container isolation. Enable only for trusted/dev repositories."}
        base_env = environment
        try:
            if runner == "docker":
                proc = subprocess.run(command, capture_output=True, text=True, timeout=timeout_seconds)
            else:
                proc = subprocess.run(command, cwd=work, env=env, capture_output=True, text=True, timeout=timeout_seconds)
            stdout, stdout_trunc = _truncate_output(_decode_output(proc.stdout))
            stderr, stderr_trunc = _truncate_output(_decode_output(proc.stderr))
            return done(
                status="PASSED" if proc.returncode == 0 else "FAILED",
                runner_kind=runner_kind,
                isolation_level=isolation,
                command=command,
                exit_code=proc.returncode,
                stdout=stdout,
                stderr=stderr,
                stdout_truncated=stdout_trunc,
                stderr_truncated=stderr_trunc,
                environment=base_env,
            )
        except subprocess.TimeoutExpired as exc:
            if runner == "docker":
                try:
                    subprocess.run(["docker", "kill", container_name], capture_output=True, text=True, timeout=10)
                except Exception:
                    pass
            stdout, stdout_trunc = _truncate_output(_decode_output(getattr(exc, "stdout", None)))
            stderr, stderr_trunc = _truncate_output(_decode_output(getattr(exc, "stderr", None)))
            return done(
                status="TIMED_OUT",
                runner_kind=runner_kind,
                isolation_level=isolation,
                command=command,
                exit_code=None,
                timed_out=True,
                stdout=stdout,
                stderr=stderr,
                stdout_truncated=stdout_trunc,
                stderr_truncated=stderr_trunc,
                environment=base_env,
                error_detail=f"Verification timed out after {timeout_seconds} seconds.",
            )
        except FileNotFoundError:
            return done(status="ERROR", runner_kind=runner_kind, isolation_level=isolation, command=command, error_detail="Verification executable not found.", environment=base_env)
    except Exception as exc:
        return done(status="ERROR", error_detail=f"Verification setup failed ({type(exc).__name__}).")
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)


def _finish_run(run_id: str, outcome: dict[str, Any], db_path: str | Path | None = None) -> dict[str, Any]:
    with db_session(db_path) as session:
        run = session.get(VerificationRun, run_id)
        if not run:
            raise KeyError("Verification run not found")
        # Idempotency guard: a terminal run is never overwritten by a late
        # or duplicate worker completion.
        if run.status in {"PASSED", "FAILED", "TIMED_OUT", "BLOCKED", "ERROR", "CANCELLED"} and run.completed_at is not None:
            return _run_dict(run)
        run.status = outcome.get("status") or "ERROR"
        run.runner_kind = outcome.get("runner_kind") or "not_run"
        run.isolation_level = outcome.get("isolation_level") or "none"
        run.command_json = outcome.get("command") or []
        run.exit_code = outcome.get("exit_code")
        run.timed_out = bool(outcome.get("timed_out"))
        run.stdout_text = outcome.get("stdout") or ""
        run.stderr_text = outcome.get("stderr") or ""
        run.stdout_truncated = bool(outcome.get("stdout_truncated"))
        run.stderr_truncated = bool(outcome.get("stderr_truncated"))
        run.error_detail = outcome.get("error_detail") or ""
        run.duration_ms = outcome.get("duration_ms")
        run.started_at = outcome.get("started_at")
        run.completed_at = outcome.get("completed_at")
        env = dict(run.environment_json or {})
        env.update(outcome.get("environment") or {})
        env["final_status"] = run.status
        run.environment_json = env
        run.lease_expires_at = None
        session.flush()
        data = _run_dict(run)
    try:
        from .store import record_notification_event
        severity = "INFO" if data["status"] == "PASSED" else "HIGH" if data["status"] in {"FAILED", "TIMED_OUT", "ERROR"} else "MEDIUM"
        record_notification_event(
            data["repository_id"], "verification.completed", severity=severity,
            title=f"Verification {data['status'].lower()} ({data['check_name']})",
            body=f"Verification run {data['id']} finished as {data['status']} for patch {data['candidate_patch_id']}.",
            payload={"verification_run_id": data["id"], "status": data["status"], "check_name": data["check_name"], "patch_sha256": data["patch_sha256"]},
            user_id=data.get("triggered_by_user_id"), db_path=db_path,
        )
    except Exception:
        pass
    return data


def cancel_verification(repository_id: str, run_id: str, db_path: str | Path | None = None) -> dict[str, Any] | None:
    """Cancel a QUEUED run. RUNNING runs cannot be cancelled in place (they
    hold a lease); they are bounded by the execution timeout and lease
    recovery, so cancellation is refused with guidance instead of pretending
    to stop an executing subprocess."""
    with db_session(db_path) as session:
        rec = session.get(VerificationRun, run_id)
        if not rec or rec.repository_id != repository_id:
            return None
        if rec.status == "QUEUED":
            rec.status = "CANCELLED"
            rec.completed_at = _now()
            rec.error_detail = "Cancelled by maintainer before execution."
            session.flush()
            return _run_dict(rec)
        if rec.status == "RUNNING":
            raise VerificationCancelError(f"Run is executing under a lease and cannot be cancelled in place; it will stop at its timeout ({get_settings().verification_timeout_seconds}s) or be recovered if the worker dies.")
        return _run_dict(rec)


class VerificationCancelError(RuntimeError):
    pass


def list_verifications(
    repository_id: str,
    candidate_patch_id: str | None = None,
    limit: int = 50,
    offset: int = 0,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    with db_session(db_path) as session:
        stmt = select(VerificationRun).where(VerificationRun.repository_id == repository_id)
        if candidate_patch_id:
            stmt = stmt.where(VerificationRun.candidate_patch_id == candidate_patch_id)
        total = len(session.scalars(stmt).all())
        rows = session.scalars(
            stmt.order_by(VerificationRun.created_at.desc()).limit(max(1, min(limit, 200))).offset(max(0, offset))
        ).all()
        return {"total": total, "limit": limit, "offset": offset, "items": [_run_dict(r) for r in rows]}


def count_active_verifications(candidate_patch_id: str, db_path: str | Path | None = None) -> int:
    from sqlalchemy import func as _func

    with db_session(db_path) as session:
        return int(session.scalar(
            select(_func.count()).select_from(VerificationRun).where(
                VerificationRun.candidate_patch_id == candidate_patch_id,
                VerificationRun.status.in_(["QUEUED", "RUNNING"]),
            )
        ) or 0)


def get_verification(repository_id: str, run_id: str, db_path: str | Path | None = None) -> dict[str, Any] | None:
    with db_session(db_path) as session:
        rec = session.get(VerificationRun, run_id)
        if not rec or rec.repository_id != repository_id:
            return None
        return _run_dict(rec)


def _run_dict(r: VerificationRun) -> dict[str, Any]:
    return {
        "id": r.id,
        "repository_id": r.repository_id,
        "candidate_patch_id": r.candidate_patch_id,
        "repair_plan_id": r.repair_plan_id,
        "finding_key": r.finding_key,
        "check_name": r.check_name,
        "mode": r.mode,
        "status": r.status,
        "runner_kind": r.runner_kind,
        "isolation_level": r.isolation_level,
        "patch_sha256": r.patch_sha256,
        "command": r.command_json or [],
        "exit_code": r.exit_code,
        "timed_out": bool(r.timed_out),
        "stdout": r.stdout_text or "",
        "stderr": r.stderr_text or "",
        "stdout_truncated": bool(r.stdout_truncated),
        "stderr_truncated": bool(r.stderr_truncated),
        "error_detail": r.error_detail or "",
        "duration_ms": r.duration_ms,
        "started_at": _dt(r.started_at),
        "completed_at": _dt(r.completed_at),
        "environment": r.environment_json or {},
        "triggered_by_user_id": r.triggered_by_user_id,
        "worker_id": r.worker_id,
        "lease_expires_at": _dt(r.lease_expires_at),
        "heartbeat_at": _dt(r.heartbeat_at),
        "attempt_count": int(r.attempt_count or 0),
        "max_attempts": int(r.max_attempts or 3),
        "created_at": _dt(r.created_at),
        "metadata": r.metadata_json or {},
        "note": "A PASSED result means only that this recorded check passed in this recorded environment; it does not prove the patch is bug-free or secure.",
    }
