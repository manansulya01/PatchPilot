from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .config import get_settings  # noqa: F401  (kept for parity with callers/tests that patch settings)


def _safe_name(value: str) -> str:
    v = re.sub(r"[^a-zA-Z0-9._-]+", "-", value).strip("-")
    return v[:120] or "repo"


def workspace_root() -> Path:
    root = Path("data/github_workspaces").resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


# The askpass helper deliberately contains NO secret material. The token is
# passed only through the clone subprocess environment
# (PATCHPILOT_GIT_TOKEN) and read by this script at prompt time, so a leaked
# or leftover helper file cannot disclose credentials.
ASKPASS_SCRIPT = '''import os
import sys

prompt = sys.argv[1] if len(sys.argv) > 1 else ""
if "sername" in prompt:
    print("x-access-token")
else:
    print(os.environ.get("PATCHPILOT_GIT_TOKEN", ""))
'''


def askpass_command(script_path: Path) -> str:
    return f'"{sys.executable}" "{script_path}"'


def _validate_clone_url(clone_url: str) -> None:
    if not clone_url:
        raise ValueError("clone_url is required")
    # Only allow https or file urls for safety
    if not (clone_url.startswith("https://") or clone_url.startswith("file://")):
        raise ValueError("Only https:// or file:// clone URLs are allowed")
    parsed = urlparse(clone_url)
    if parsed.username or parsed.password:
        # Credentials embedded in the URL would be persisted in .git/config
        # inside the cloned workspace. Refuse them; use a token instead.
        raise ValueError("Clone URLs with embedded credentials are not allowed")


def materialize_repo(*, user_id: str, link_id: str, full_name: str, clone_url: str, default_branch: str | None = None, token: str | None = None) -> dict[str, Any]:
    _validate_clone_url(clone_url)
    root = workspace_root()
    target = (root / _safe_name(user_id) / _safe_name(link_id)).resolve()
    if root not in target.parents:
        raise ValueError("Invalid workspace path")
    target.parent.mkdir(parents=True, exist_ok=True)
    import uuid as _uuid

    tmp = target.with_name(f"{target.name}.tmp-{_uuid.uuid4().hex[:12]}")
    backup = target.with_name(f"{target.name}.bak-{_uuid.uuid4().hex[:12]}")

    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    env.pop("PATCHPILOT_GIT_TOKEN", None)
    askpass = None
    try:
        cmd = ["git", "-c", "protocol.file.allow=always", "clone", "--depth", "1"]
        if default_branch:
            cmd += ["--branch", default_branch]
        if token and clone_url.startswith("https://"):
            askpass = target.parent / f".askpass-{_safe_name(link_id)}.py"
            askpass.write_text(ASKPASS_SCRIPT, encoding="utf-8")
            env["GIT_ASKPASS"] = askpass_command(askpass)
            env["GIT_USERNAME"] = "x-access-token"
            env["PATCHPILOT_GIT_TOKEN"] = token
        cmd += [clone_url, str(tmp)]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120, env=env)
        except subprocess.TimeoutExpired:
            raise RuntimeError("git clone timed out after 120 seconds") from None
        except FileNotFoundError:
            raise RuntimeError("git executable not found on PATH") from None
        if proc.returncode != 0:
            stderr = (proc.stderr or proc.stdout or "").strip()
            # redact token if somehow present
            if token:
                stderr = stderr.replace(token, "***")
            raise RuntimeError(f"git clone failed: {stderr[:500]}")
        if target.exists():
            # refresh: replace existing
            if backup.exists():
                shutil.rmtree(backup, ignore_errors=True)
            target.replace(backup)
            try:
                tmp.replace(target)
                shutil.rmtree(backup, ignore_errors=True)
            except Exception:
                if backup.exists() and not target.exists():
                    backup.replace(target)
                raise
        else:
            tmp.replace(target)
        # get commit sha
        sha = subprocess.run(["git", "-C", str(target), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=30)
        commit = sha.stdout.strip() if sha.returncode == 0 else None
        return {"path": str(target), "commit_sha": commit}
    finally:
        if askpass and askpass.exists():
            try:
                askpass.unlink()
            except Exception:
                pass
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)
        if backup.exists():
            shutil.rmtree(backup, ignore_errors=True)
