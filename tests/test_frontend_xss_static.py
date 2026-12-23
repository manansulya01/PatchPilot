"""Static XSS tripwire for static/app.js innerHTML templates.

Fails if a known-untrusted value is interpolated into an innerHTML template
without escapeHtml(). This is a heuristic tripwire, not a full JS parser.
"""
import re
from pathlib import Path

APP_JS = Path(__file__).resolve().parent.parent / "static" / "app.js"

UNTRUSTED_HINTS = (
    "f.", "s.", "r.", "inv.", "plan.", "d.", "item.", "n.",
    "data.explanation", "data.summary", "data.model", "e.message",
    "body", "label", "f.full_name", "r.full_name",
)


def _template_expressions(line: str) -> list[str]:
    return re.findall(r"\$\{([^}]*)\}", line)


def test_innerhtml_interpolations_are_escaped_or_safe():
    violations = []
    for number, line in enumerate(APP_JS.read_text(encoding="utf-8").splitlines(), start=1):
        if "innerHTML" not in line and "`" not in line:
            continue
        if "innerHTML" not in line:
            continue
        for expr in _template_expressions(line):
            stripped = expr.strip()
            if "escapeHtml(" in stripped:
                continue
            # Numeric/known-safe expressions: counts, diff numbers, booleans.
            if re.fullmatch(r"[\w.\[\]() ]+(\?\? 0)?", stripped) and any(
                token in stripped for token in ("diff.", "length", "Math.", "i + 1", "?? 0")
            ):
                continue
            if re.fullmatch(r"data\.changed \? \"yes\" : \"no\"", stripped):
                continue
            if any(hint in stripped for hint in UNTRUSTED_HINTS):
                violations.append(f"line {number}: ${{{stripped}}}")
    assert not violations, "Unescaped untrusted interpolation(s):\n" + "\n".join(violations)
