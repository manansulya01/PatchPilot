"""CI failure ingestion and regression monitoring.

Facts vs inference:
- The GitHub webhook payload (workflow, run, attempt, conclusion, sha) is
  the *confirmed* failure record.
- Classification and correlation are *inferred* heuristics from bounded,
  redacted log text. They never override the confirmed conclusion and never
  modify repositories automatically.
"""
from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path
from typing import Any

from sqlalchemy import select

from .db import db_session
from .models import CIFailure, Finding, GitHubRepoLink
from .store import _dt, _new_id, _now


LOG_EXCERPT_LIMIT = 8000
MAX_LOG_BYTES = 5 * 1024 * 1024

_REDACTION_PATTERNS = (
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._~+/=-]{16,}"),
    re.compile(r"(?i)\b(api[_-]?key|token|secret|password|passwd|authorization)\b\s*[:=]\s*\S+"),
    re.compile(r"(?i)https?://[^/\s]+:[^@\s]+@[^\s]+"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
)


def redact_log_text(text: str) -> tuple[str, bool]:
    redacted = False
    out = text
    for pattern in _REDACTION_PATTERNS:
        new_out, count = pattern.subn(lambda m: (m.group(1) + " [REDACTED]") if m.groups() else "[REDACTED]", out)
        if count:
            redacted = True
            out = new_out
    return out, redacted


CLASSIFIERS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("TEST_FAILURE", re.compile(r"(?m)^(FAILED|ERROR)\s+\S+::|failed tests?|AssertionError|\d+ failed")),
    ("IMPORT_ERROR", re.compile(r"ModuleNotFoundError|ImportError")),
    ("DEPENDENCY_RESOLUTION", re.compile(r"npm ERR!|ERESOLVE|Could not resolve dependencies|ResolutionImpossible|No matching distribution")),
    ("LINT_OR_TYPE", re.compile(r"(ruff|eslint|mypy|flake8|tsc).*(error|found \d+)|error TS\d+")),
    ("TIMEOUT", re.compile(r"(timed out|timeout|Timeout of \d+)|The operation was canceled")),
    ("BUILD_ERROR", re.compile(r"error: |Compilation failed|SyntaxError|Traceback \(most recent call last\)")),
)


def classify_log(text: str) -> tuple[str, str]:
    """Return (classification, basis). Logs are untrusted data."""
    if not text:
        return "UNKNOWN", "inferred"
    for name, pattern in CLASSIFIERS:
        if pattern.search(text):
            return name, "inferred"
    return "UNKNOWN", "inferred"


def fetch_run_logs(github_full_name: str, run_id: str, token: str, transport: Any = None) -> dict[str, Any]:
    """Fetch workflow-run logs bounded and redacted (never raises raw logs)."""
    import httpx

    from .config import get_settings

    base = get_settings().github_api_base.rstrip("/")
    url = f"{base}/repos/{github_full_name}/actions/runs/{run_id}/logs"
    try:
        with httpx.Client(timeout=30.0, transport=transport, follow_redirects=False) as client:
            resp = client.get(url, headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {token}",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "PatchPilot",
            })
    except Exception as exc:
        return {"ok": False, "error": f"Log fetch failed ({type(exc).__name__}).", "log_text": "", "redacted": False}
    if resp.status_code >= 400:
        return {"ok": False, "error": f"GitHub returned HTTP {resp.status_code} for logs.", "log_text": "", "redacted": False}
    content = resp.content[:MAX_LOG_BYTES]
    text_parts: list[str] = []
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            for name in archive.namelist()[:50]:
                if name.endswith("/"):
                    continue
                with archive.open(name) as handle:
                    chunk = handle.read(200_000).decode("utf-8", errors="replace")
                text_parts.append(f"--- {name} ---\n{chunk}")
                if sum(len(p) for p in text_parts) > LOG_EXCERPT_LIMIT * 2:
                    break
    except zipfile.BadZipFile:
        text_parts.append(content.decode("utf-8", errors="replace"))
    joined = "\n".join(text_parts)
    redacted_text, redacted = redact_log_text(joined)
    return {"ok": True, "error": "", "log_text": redacted_text[:LOG_EXCERPT_LIMIT], "redacted": redacted}


def ingest_workflow_run_event(payload: dict[str, Any], *, db_path: str | Path | None = None, log_result: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Record a workflow_run failure from a verified webhook payload.

    Never triggers scans or repository changes; only stores evidence.
    """
    repo = payload.get("repository") or {}
    gh_repo_id = str(repo.get("id") or "")
    full_name = str(repo.get("full_name") or "")
    run = payload.get("workflow_run") or {}
    if not gh_repo_id or not run:
        return None
    conclusion = str(run.get("conclusion") or "")
    if conclusion not in {"failure", "timed_out", "startup_failure", "action_required"}:
        return None
    run_id = str(run.get("id") or "")
    if not run_id:
        return None
    attempt = int(run.get("run_attempt") or 1)
    workflow_name = str((payload.get("workflow") or {}).get("name") or run.get("name") or "")
    head_sha = str(run.get("head_sha") or "")
    head_branch = str(run.get("head_branch") or "")
    html_url = str(run.get("html_url") or "")

    with db_session(db_path) as session:
        existing = session.scalar(
            select(CIFailure).where(
                CIFailure.github_repo_id == gh_repo_id,
                CIFailure.run_id == run_id,
                CIFailure.run_attempt == attempt,
            )
        )
        if existing:
            return {**_dict(existing), "duplicate": True}
        link = session.scalar(
            select(GitHubRepoLink)
            .where(GitHubRepoLink.github_repo_id == gh_repo_id)
            .order_by(GitHubRepoLink.updated_at.desc())
        )
        repository_id = link.local_repository_id if link else None
        user_id = link.user_id if link else None

        log_text = ""
        logs_fetched = False
        log_redacted = False
        if log_result and log_result.get("ok"):
            log_text = str(log_result.get("log_text") or "")
            logs_fetched = True
            log_redacted = bool(log_result.get("redacted"))

        classification, basis = classify_log(log_text)
        if not log_text:
            basis = "inferred"
            classification = "UNKNOWN"
        related_finding_keys: list[str] = []
        correlation_basis: str | None = None
        if repository_id and log_text:
            findings = session.scalars(select(Finding).where(Finding.repository_id == repository_id)).all()
            lowered = log_text.lower()
            for finding in findings:
                component = (finding.affected_component or "").split(" ")[0].strip().lower()
                if component and len(component) > 2 and component in lowered:
                    related_finding_keys.append(finding.finding_key)
            if related_finding_keys:
                correlation_basis = "component_mention_in_log"
        elif repository_id and head_sha:
            patches = session.scalars(
                select(Finding).where(Finding.repository_id == repository_id)
            ).all()
            for finding in patches:
                if finding.latest_scan_id and head_sha.startswith(finding.latest_scan_id[:8]):
                    related_finding_keys.append(finding.finding_key)
            if related_finding_keys:
                correlation_basis = "scan_sha_prefix_match"

        rec = CIFailure(
            id=_new_id("ci"), repository_id=repository_id, user_id=user_id,
            github_repo_id=gh_repo_id, github_full_name=full_name,
            workflow_name=workflow_name, run_id=run_id, run_attempt=attempt,
            head_branch=head_branch, head_sha=head_sha, conclusion=conclusion,
            html_url=html_url,
            status="CORRELATED" if related_finding_keys else "RECORDED",
            classification=classification, classification_basis=basis,
            logs_fetched=logs_fetched, log_excerpt=log_text, log_redacted=log_redacted,
            related_finding_keys_json=related_finding_keys,
            correlation_basis=correlation_basis,
            created_at=_now(),
            metadata_json={"event": payload.get("action") or "completed", "run_event": str(run.get("event") or "")},
        )
        session.add(rec)
        session.flush()
        data = _dict(rec)
    return data


def attach_logs_to_failure(
    repository_id: str,
    failure_id: str,
    user_id: str,
    *,
    db_path: str | Path | None = None,
    transport: Any = None,
) -> dict[str, Any] | None:
    """Fetch bounded, redacted logs for a recorded failure and re-derive
    classification/correlation. Never modifies repositories."""
    from .github_store import find_link_for_local_repository, get_connection_token_by_id

    with db_session(db_path) as session:
        rec = session.get(CIFailure, failure_id)
        if not rec or rec.repository_id != repository_id:
            return None
        if rec.logs_fetched:
            return _dict(rec)
        full_name = rec.github_full_name
        run_id = rec.run_id
        gh_repo_id = rec.github_repo_id
    link = find_link_for_local_repository(repository_id, user_id, db_path=db_path)
    token = get_connection_token_by_id(str(link.get("connection_id") or ""), db_path=db_path) if link else None
    if not token:
        raise ValueError("No active GitHub connection token is available to fetch CI logs.")
    result = fetch_run_logs(full_name, run_id, token, transport=transport)
    if not result.get("ok"):
        raise ValueError(str(result.get("error") or "Log fetch failed."))
    log_text = str(result.get("log_text") or "")
    classification, basis = classify_log(log_text)
    with db_session(db_path) as session:
        rec = session.get(CIFailure, failure_id)
        if not rec:
            return None
        rec.logs_fetched = True
        rec.log_excerpt = log_text
        rec.log_redacted = bool(result.get("redacted"))
        rec.classification = classification
        rec.classification_basis = basis
        findings = session.scalars(select(Finding).where(Finding.repository_id == repository_id)).all()
        lowered = log_text.lower()
        keys = []
        for finding in findings:
            component = (finding.affected_component or "").split(" ")[0].strip().lower()
            if component and len(component) > 2 and component in lowered:
                keys.append(finding.finding_key)
        if keys:
            rec.related_finding_keys_json = keys
            rec.correlation_basis = "component_mention_in_log"
            rec.status = "CORRELATED"
        session.flush()
        return _dict(rec)


def list_ci_failures(repository_id: str, limit: int = 50, offset: int = 0, db_path: str | Path | None = None) -> dict[str, Any]:
    with db_session(db_path) as session:
        stmt = select(CIFailure).where(CIFailure.repository_id == repository_id)
        total = len(session.scalars(stmt).all())
        rows = session.scalars(stmt.order_by(CIFailure.created_at.desc()).limit(max(1, min(limit, 200))).offset(max(0, offset))).all()
        return {"total": total, "limit": limit, "offset": offset, "items": [_dict(r) for r in rows]}


def get_ci_failure(repository_id: str, failure_id: str, db_path: str | Path | None = None) -> dict[str, Any] | None:
    with db_session(db_path) as session:
        rec = session.get(CIFailure, failure_id)
        if not rec or rec.repository_id != repository_id:
            return None
        return _dict(rec)


def regression_history(repository_id: str, db_path: str | Path | None = None) -> dict[str, Any]:
    """Group recorded CI failures by workflow to show recurring regressions."""
    with db_session(db_path) as session:
        rows = session.scalars(
            select(CIFailure).where(CIFailure.repository_id == repository_id).order_by(CIFailure.created_at.asc())
        ).all()
        by_workflow: dict[str, list[CIFailure]] = {}
        for row in rows:
            by_workflow.setdefault(row.workflow_name or "(unknown)", []).append(row)
        groups = []
        for workflow, items in by_workflow.items():
            first, last = items[0], items[-1]
            groups.append({
                "workflow_name": workflow,
                "failure_count": len(items),
                "first_seen_at": _dt(first.created_at),
                "last_seen_at": _dt(last.created_at),
                "latest_run_id": last.run_id,
                "latest_sha": last.head_sha,
                "classifications": sorted({i.classification for i in items}),
                "related_finding_keys": sorted({k for i in items for k in (i.related_finding_keys_json or [])}),
                "recurring": len(items) > 1,
            })
        return {"repository_id": repository_id, "total_failures": len(rows), "workflows": groups}


def _dict(r: CIFailure) -> dict[str, Any]:
    if r.logs_fetched and r.classification != "UNKNOWN":
        classification_confidence = "MEDIUM"
    elif r.logs_fetched:
        classification_confidence = "LOW"
    else:
        classification_confidence = "NONE"
    correlation_confidence = "MEDIUM" if (r.related_finding_keys_json or []) else "NONE"
    return {
        "id": r.id,
        "repository_id": r.repository_id,
        "user_id": r.user_id,
        "github_repo_id": r.github_repo_id,
        "github_full_name": r.github_full_name,
        "workflow_name": r.workflow_name,
        "run_id": r.run_id,
        "run_attempt": r.run_attempt,
        "head_branch": r.head_branch,
        "head_sha": r.head_sha,
        "conclusion": r.conclusion,
        "html_url": r.html_url,
        "status": r.status,
        "classification": r.classification,
        "classification_basis": r.classification_basis,
        "logs_fetched": bool(r.logs_fetched),
        "log_excerpt": r.log_excerpt or "",
        "log_redacted": bool(r.log_redacted),
        "related_finding_keys": r.related_finding_keys_json or [],
        "correlation_basis": r.correlation_basis,
        "confidence": {
            "failure_exists": "CONFIRMED",
            "classification": classification_confidence,
            "correlation": correlation_confidence,
            "root_cause": "HYPOTHESIS" if (r.related_finding_keys_json or []) else "UNKNOWN",
        },
        "evidence_levels": {
            "failure": "confirmed_github_fact",
            "classification": "inferred_from_redacted_log" if r.logs_fetched else "not_observed",
            "correlation": "inferred_heuristic" if (r.related_finding_keys_json or []) else "none",
            "root_cause": "hypothesis_requires_human_confirmation" if (r.related_finding_keys_json or []) else "unknown",
        },
        "created_at": _dt(r.created_at),
        "metadata": r.metadata_json or {},
        "note": "Conclusion is a confirmed GitHub fact; classification and correlation are inferred from redacted logs and never modify repositories.",
    }
