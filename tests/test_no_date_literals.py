"""LG-2.2: no hard-coded dates in model, walk-forward or scoring code.

Covers every ``.py`` under ``src/volab/models``, ``walkforward`` (forecasting), ``evaluators`` and
``compare`` (scoring and loss comparison). It fails on a ``date``/``datetime``/``Timestamp``/
``datetime64`` call whose arguments are all constants, and on any string constant that is an
ISO date (``YYYY-MM-DD``, optionally with a time). A constant here is a literal, a tuple of
literals, or a name the same module binds to one, passed directly or star-unpacked (F1-05c's
``dt.date(*_FIRST_TRUSTED)``).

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


def _is_constant(node: ast.expr) -> bool:
    return isinstance(node, ast.Constant) or (
        isinstance(node, ast.Tuple) and all(isinstance(e, ast.Constant) for e in node.elts)
    )


def _module_constants(tree: ast.Module) -> set[str]:
    """Names bound at module level to a constant or a tuple of constants (F1-05c)."""
    names = set()
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign) and _is_constant(stmt.value):
            names |= {t.id for t in stmt.targets if isinstance(t, ast.Name)}
        elif (
            isinstance(stmt, ast.AnnAssign)
            and isinstance(stmt.target, ast.Name)
            and stmt.value
            and _is_constant(stmt.value)
        ):
            names.add(stmt.target.id)
    return names


def _scan(source: str) -> list[tuple[int, str]]:
    # shortcut: names are resolved only within the module; a constant imported from another
    # module still passes. Upgrade if a plant or a review shows that shape.
    tree = ast.parse(source)
    constants = _module_constants(tree)

    def constant(arg: ast.expr) -> bool:
        if isinstance(arg, ast.Starred):
            arg = arg.value
        return _is_constant(arg) or (isinstance(arg, ast.Name) and arg.id in constants)

    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = (
                node.func.attr
                if isinstance(node.func, ast.Attribute)
                else getattr(node.func, "id", "")
            )
            args = [*node.args, *(keyword.value for keyword in node.keywords)]
            if name in _CALLS and args and all(constant(a) for a in args):
                found.append((node.lineno, ast.unparse(node)))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if _ISO.fullmatch(node.value):
                found.append((node.lineno, repr(node.value)))
    return found


def _findings(path: Path) -> list[tuple[str, int, str]]:
    relative = path.relative_to(_ROOT).as_posix()
    return [(relative, line, text) for line, text in _scan(path.read_text(encoding="utf-8"))]


def test_no_date_literals_in_model_walkforward_or_scoring_code() -> None:
    files = [p for package in _PACKAGES for p in sorted((_ROOT / package).rglob("*.py"))]
    assert files
    bad = [f for p in files for f in _findings(p) if (f[0], f[2]) not in ALLOWED]
    assert not bad, "hard-coded date literals: " + "; ".join(f"{p}:{n} {s}" for p, n, s in bad)


def test_constants_passed_through_names_or_star_args_are_caught() -> None:
    """F1-05c: ``variant_date_literal`` wrote ``dt.date(*_FIRST_TRUSTED)`` and passed the lint."""
    source = (
        "import datetime as dt\n"
        "_FIRST: tuple[int, int, int] = (2017, 1, 3)\n"
        "_YEAR = 2017\n"
        "a = dt.date(*_FIRST)\n"
        "b = dt.date(_YEAR, 1, 3)\n"
        "c = dt.date(*(2017, 1, 3))\n"
        "def f(day):\n"
        "    return dt.date(*day), dt.date(day.year, 1, 3)\n"
    )
    assert [line for line, _ in _scan(source)] == [4, 5, 6]


def test_every_allowed_entry_still_matches_something() -> None:
    """A stale allow-list entry would silently widen the ban."""
    seen = {
        (p, s)
        for package in _PACKAGES
        for f in (_ROOT / package).rglob("*.py")
        for p, _, s in _findings(f)
    }
    assert set(ALLOWED) <= seen
