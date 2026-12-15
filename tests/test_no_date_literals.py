"""LG-2.2: no hard-coded dates in model, walk-forward or scoring code.

Covers every ``.py`` under ``src/volab/models``, ``walkforward`` (forecasting), ``evaluators`` and
``compare`` (scoring and loss comparison). It fails on a ``date``/``datetime``/``Timestamp``/
``datetime64`` call whose arguments are all constants, and on any string constant that is an
ISO date (``YYYY-MM-DD``, optionally with a time).

**This is a lint against hard-coded dates, not a leak test.** It catches the ``author5`` shape,
a rule keyed to a window chosen after the event, and nothing else. A hindsight choice written any
other way, such as a tuned threshold or a date read from a file, stays uncaught.

It has its own allow-list; it is not the holdout ratchet's ``ALLOWED``.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import volab

_ROOT = Path(volab.__file__).resolve().parent
_PACKAGES = ("models", "walkforward", "evaluators", "compare")
_CALLS = {"date", "datetime", "Timestamp", "datetime64"}
_ISO = re.compile(r"\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2})?)?")

# (file relative to src/volab, unparsed call) -> reason. Keep this short.
ALLOWED = {
    (f"{package}/__main__.py", "dt.date(2021, 1, 4)"): "CLI default first origin, not model logic"
    for package in ("walkforward", "compare", "evaluators")
}


def _findings(path: Path) -> list[tuple[str, int, str]]:
    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Call):
            name = (
                node.func.attr
                if isinstance(node.func, ast.Attribute)
                else getattr(node.func, "id", "")
            )
            args = [*node.args, *(keyword.value for keyword in node.keywords)]
            if name in _CALLS and args and all(isinstance(a, ast.Constant) for a in args):
                found.append((path.relative_to(_ROOT).as_posix(), node.lineno, ast.unparse(node)))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if _ISO.fullmatch(node.value):
                found.append((path.relative_to(_ROOT).as_posix(), node.lineno, repr(node.value)))
    return found


def test_no_date_literals_in_model_walkforward_or_scoring_code() -> None:
    files = [p for package in _PACKAGES for p in sorted((_ROOT / package).rglob("*.py"))]
    assert files
    bad = [f for p in files for f in _findings(p) if (f[0], f[2]) not in ALLOWED]
    assert not bad, "hard-coded date literals: " + "; ".join(f"{p}:{n} {s}" for p, n, s in bad)


def test_every_allowed_entry_still_matches_something() -> None:
    """A stale allow-list entry would silently widen the ban."""
    seen = {
        (p, s)
        for package in _PACKAGES
        for f in (_ROOT / package).rglob("*.py")
        for p, _, s in _findings(f)
    }
    assert set(ALLOWED) <= seen
