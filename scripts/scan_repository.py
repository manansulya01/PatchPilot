from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from repository_scanner import scan_repository
from dependency_updates import check_dependency_updates
from findings.engine import build_findings


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Read-only inventory of supported software repository manifests."
    )
    parser.add_argument("repository", type=Path, help="Path to a local repository directory")
    parser.add_argument("--max-files", type=int, default=10000)
    parser.add_argument("--max-file-bytes", type=int, default=1_000_000)
    parser.add_argument("--output", type=Path, help="Optional path for the JSON report")
    parser.add_argument("--check-updates", action="store_true", help="Opt in to public PyPI/npm registry lookups for resolved packages")
    parser.add_argument("--max-update-checks", type=int, default=100, help="Maximum registry lookups (1–200; default: 100)")
    parser.add_argument("--findings", action="store_true", help="Generate deterministic maintenance findings from the inventory")
    args = parser.parse_args()

    try:
        report = scan_repository(
            args.repository,
            max_files=args.max_files,
            max_file_bytes=args.max_file_bytes,
        )
        if args.check_updates:
            report["dependency_updates"] = check_dependency_updates(
                report["resolved_dependencies"], max_checks=args.max_update_checks
            )
        if args.findings:
            report["findings_report"] = build_findings(
                report,
                dependency_updates=report.get("dependency_updates"),
            )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

    rendered = json.dumps(report, indent=2, ensure_ascii=False)
    if args.output:
        args.output.write_text(rendered + "\n", encoding="utf-8")
        print(f"PatchPilot inventory saved to {args.output}")
    else:
        print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
