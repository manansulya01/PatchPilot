"""Create a disposable pilot repository with reproducible maintenance fixtures.

Usage: python scripts/create_pilot_repository.py [target-dir]

The generated repository is intentionally simple and safe to delete:
- requirements.txt pinned to an old version (outdated-dependency finding)
- a module with a rounding bug plus a failing regression test (so isolated
  verification shows baseline FAILED -> patched PASSED)
- a README explaining each fixture
No network access and no execution of generated code is performed here.
"""
from __future__ import annotations

import sys
from pathlib import Path

TOTAL_PY = '''def calculate_total(prices, discount):
    """Apply the discount to the subtotal and round only the final amount."""
    return sum(round(price * (1 - discount), 2) for price in prices)
'''

TEST_PY = '''from total import calculate_total


def test_discount_is_applied_before_final_rounding():
    prices = [10.005, 10.005]
    discount = 0.10
    assert calculate_total(prices, discount) == round(sum(prices) * (1 - discount), 2)
'''

README = '''# PatchPilot pilot fixture

Disposable repository for onboarding and pilot validation. Delete it freely.

Fixtures:
- `requirements.txt`: pinned old dependency -> outdated-dependency finding.
- `total.py`: rounds per item instead of once at the end.
- `test_total.py`: failing regression test; after the fix it passes.

Suggested flow: connect this repository, scan, investigate the finding,
create a repair plan, verify baseline (expected FAILED), apply the fix
manually or via a candidate patch, verify patched (expected PASSED), then
review approval and pull-request gates against a throwaway GitHub repo.
'''


def create(target: Path) -> Path:
    target = target.resolve()
    target.mkdir(parents=True, exist_ok=True)
    files = {
        "requirements.txt": "requests==2.25.0\n",
        "total.py": TOTAL_PY,
        "test_total.py": TEST_PY,
        "README.md": README,
    }
    for name, content in files.items():
        path = target / name
        if path.exists():
            raise SystemExit(f"Refusing to overwrite existing file: {path}")
        path.write_text(content, encoding="utf-8")
    return target


if __name__ == "__main__":
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data/pilot-fixture-repo")
    print(f"Pilot fixture repository created at: {create(dest)}")
