"""Local performance measurements for documentation (not a CI gate).

Run: python scripts/benchmark.py
Writes docs/PERFORMANCE.md with measured numbers for this machine.
"""
from __future__ import annotations

import statistics
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from repository_scanner import scan_repository  # noqa: E402


def _bench(name: str, fn, repeat: int = 3) -> dict:
    samples = []
    for _ in range(repeat):
        start = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - start) * 1000)
    return {"name": name, "median_ms": round(statistics.median(samples), 2), "samples_ms": [round(s, 2) for s in samples]}


def main() -> None:
    root = Path(tempfile.mkdtemp(prefix="pp-bench-"))
    (root / "requirements.txt").write_text("".join(f"pkg{i:03d}==1.0.{i}\n" for i in range(200)), encoding="utf-8")
    (root / "app.py").write_text("x = 1\n" * 500, encoding="utf-8")
    (root / "test_app.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")

    small = Path(tempfile.mkdtemp(prefix="pp-bench-small-"))
    (small / "requirements.txt").write_text("requests==2.31.0\nflask==3.0.0\n", encoding="utf-8")

    results = [
        _bench("scan_repository small (2 deps)", lambda: scan_repository(str(small))),
        _bench("scan_repository 200 deps + 500-line module", lambda: scan_repository(str(root))),
    ]

    from fastapi.testclient import TestClient

    from app import app

    client = TestClient(app)
    reg = client.post("/api/auth/register", json={"email": "bench@example.com", "password": "password123"})
    if reg.status_code == 400:
        reg = client.post("/api/auth/login", json={"email": "bench@example.com", "password": "password123"})
    headers = {"Authorization": f"Bearer {reg.json()['token']}"}
    repo_id = client.post("/api/repositories", json={"name": "bench", "path": str(small)}, headers=headers).json()["id"]
    client.post(f"/api/repositories/{repo_id}/scans", json={"check_updates": False}, headers=headers)
    results.append(_bench("GET dashboard (1 repo)", lambda: client.get("/api/dashboard", headers=headers)))
    results.append(_bench("GET findings limit=200", lambda: client.get(f"/api/repositories/{repo_id}/findings?limit=200", headers=headers)))
    results.append(_bench("GET health-trends", lambda: client.get(f"/api/repositories/{repo_id}/health-trends", headers=headers)))

    lines = [
        "# Performance Measurements",
        "",
        "Measured locally with `python scripts/benchmark.py` (in-process scanner + TestClient).",
        "Re-run on your hardware before drawing capacity conclusions; these numbers do not transfer automatically.",
        "",
        "| Operation | Median (ms) | Samples (ms) |",
        "|---|---|---|",
    ]
    for row in results:
        lines.append(f"| {row['name']} | {row['median_ms']} | {row['samples_ms']} |")
    lines += [
        "",
        "## Notes",
        "",
        "- Scans run in the durable DB-backed worker; `scan_repository` above measures the read-only inventory pass only.",
        "- Verification jobs are bounded by `PATCHPILOT_VERIFICATION_TIMEOUT_SECONDS` and copy limits (5000 files / 200 MiB).",
        "- Indexes: findings (repo,status/severity/category), investigations/plans/patches/verifications/approvals/PRs (repo,finding/patch), notifications (repo,created), scans (repo,status started).",
    ]
    out = Path(__file__).resolve().parent.parent / "docs" / "PERFORMANCE.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(out.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
