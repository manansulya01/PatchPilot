"""Advisory fetching helpers (best-effort, opt-in).

Currently supports OSV queries for Python (PyPI) and npm packages.
All network calls are explicit and should be triggered only by user action.
"""

from __future__ import annotations

import json
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from packaging.version import InvalidVersion, Version

OSV_QUERY_URL = "https://api.osv.dev/v1/query"
OSV_BATCH_URL = "https://api.osv.dev/v1/querybatch"
DEFAULT_TIMEOUT_SECONDS = 10
MAX_RESPONSE_BYTES = 2_000_000


def _fetch_json(url: str, payload: dict[str, Any], timeout: float = DEFAULT_TIMEOUT_SECONDS) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8")
    request = Request(
        url,
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "PatchPilot-Findings/1.0",
        },
    )
    with urlopen(request, timeout=timeout) as response:
        raw = response.read(MAX_RESPONSE_BYTES + 1)
    if len(raw) > MAX_RESPONSE_BYTES:
        raise ValueError("Advisory response exceeded size limit.")
    result = json.loads(raw.decode("utf-8"))
    if not isinstance(result, dict):
        raise ValueError("Unexpected advisory response format.")
    return result


def _affected_includes_version(affected: list[dict[str, Any]], ecosystem: str, version: str) -> bool:
    try:
        v = Version(version.lstrip("v"))
    except InvalidVersion:
        return False
    for item in affected:
        ranges = item.get("ranges", []) or []
        for r in ranges:
            if not isinstance(r, dict):
                continue
            events = r.get("events", []) or []
            introduced = None
            fixed = None
            for ev in events:
                if not isinstance(ev, dict):
                    continue
                if "introduced" in ev:
                    introduced = ev.get("introduced")
                if "fixed" in ev:
                    fixed = ev.get("fixed")
            # Simplified range check: [introduced, fixed)
            try:
                if introduced is not None and introduced != "0":
                    if v < Version(str(introduced)):
                        continue
                if fixed is not None:
                    if v >= Version(str(fixed)):
                        continue
                return True
            except InvalidVersion:
                continue
            # If only introduced/fixed info was not parseable in this way, be conservative: skip.
    return False


def query_osv_for_resolved_dependencies(
    resolved_dependencies: list[dict[str, str]],
    *,
    ecosystems: set[str] | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    max_queries: int = 50,
) -> dict[str, Any]:
    """Query OSV for vulnerabilities affecting resolved packages.

    Returns a dict with 'advisories' (list of matched advisory records) and 'errors'.
    This is best-effort; failures are recorded, not raised.
    """
    if ecosystems is None:
        ecosystems = {"python", "npm"}

    queries = []
    meta: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()
    for dep in resolved_dependencies:
        eco = str(dep.get("ecosystem", ""))
        if eco not in ecosystems:
            continue
        name = str(dep.get("name", "")).strip()
        version = str(dep.get("resolved_version", "")).strip()
        if not name or not version:
            continue
        key = (eco, name.lower(), version)
        if key in seen:
            continue
        seen.add(key)
        if eco == "python":
            osv_eco = "PyPI"
        elif eco == "npm":
            osv_eco = "npm"
        else:
            continue
        queries.append({"package": {"name": name, "ecosystem": osv_eco}, "version": version})
        meta.append({"ecosystem": eco, "name": name, "version": version})
        if len(queries) >= max_queries:
            break

    if not queries:
        return {"advisories": [], "errors": [], "queried": 0}

    advisories: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []

    # Use single-query style for clarity and per-package error handling.

    for q, m in zip(queries, meta):
        try:
            result = _fetch_json(OSV_QUERY_URL, q, timeout=timeout)
        except (HTTPError, URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError) as exc:
            errors.append({"package": m["name"], "ecosystem": m["ecosystem"], "error": type(exc).__name__})
            continue
        for vuln in result.get("vulns", []) or []:
            if not isinstance(vuln, dict):
                continue
            vuln_id = str(vuln.get("id", "unknown"))
            summary = str(vuln.get("summary") or vuln.get("details") or "")
            severity = "HIGH"  # default; could parse CVSS
            # Try to extract severity
            for sev in vuln.get("severity", []) or []:
                if isinstance(sev, dict) and isinstance(sev.get("score"), str):
                    # best effort
                    pass
            fixed_version = None
            for affected in vuln.get("affected", []) or []:
                if not isinstance(affected, dict):
                    continue
                for r in affected.get("ranges", []) or []:
                    if not isinstance(r, dict):
                        continue
                    for ev in r.get("events", []) or []:
                        if isinstance(ev, dict) and "fixed" in ev:
                            fixed_version = str(ev["fixed"])
            advisories.append({
                "advisory_id": vuln_id,
                "package": m["name"],
                "ecosystem": m["ecosystem"],
                "installed_version": m["version"],
                "fixed_version": fixed_version,
                "severity": severity,
                "summary": summary[:500],
                "source": "OSV",
                "url": f"https://osv.dev/vulnerability/{vuln_id}",
                "status": "VULNERABLE",
            })
    return {"advisories": advisories, "errors": errors, "queried": len(queries)}