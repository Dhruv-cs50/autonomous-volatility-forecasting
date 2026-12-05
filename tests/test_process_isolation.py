"""E2's class, closed: each build gets a process, so cross-call state cannot survive between them.

Truncation equivalence is the primary point-in-time test, and it does not catch E2. It cannot,
in-process: a memoised full-sample statistic filled on the full-panel run is reused by the
truncated run, so the two builds agree by sharing an answer rather than by both being honest.
Phase 1 measured that escape at **0 of 100** point-in-time failures.

This file closes it by running each side of the comparison in a fresh interpreter. The claim is
not that a particular spelling is forbidden; it is that **no state can reach the second build
from the first**, whatever the spelling, because there is no first build in that process.

**Why this rather than an AST ban on module-level mutable state in the feature package**, which
was the cheaper candidate and was rejected on a measurement rather than on taste. The ban is
blind to state parked on an object the engine is *handed*. ``get_calendar`` is
``lru_cache(maxsize=8)``d and returns the same calendar to every caller, and that object accepts
arbitrary attributes:

```
attribute set on calendar: OK -> {'scale': 1.234}
same object from a second get_calendar: True
memo survives the second call: {'scale': 1.234}
__slots__? ()
```

So a memo written by ``build_features`` survives into the next call with no module-level name in
``src/volab/features/`` at all, and ``test_a_memo_on_the_calendar_defeats_a_package_scoped_ast_ban``
below demonstrates exactly that. A construct scan is sound about the construct it names; it is
the scope that fails here, and widening the scope to "every object any feature function can
reach" is not an AST question any more. Subprocess isolation is behavioural and does not care
where the state was parked.

What it costs: two interpreter starts per cutoff, measured at roughly a second each, so the
sweep here is a handful of cutoffs rather than the hundreds truncation equivalence sweeps
in-process. The two tests are complementary in exactly that way -- breadth in-process, depth
across processes.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import isolated_build
import memo_plant
import pytest
import stray_write_plant
from test_truncation_equivalence import Synthetic, _synthetic, informative_cutoffs

import volab.features.build as build_module
from volab.config import load_settings
from volab.panel import truncate
from volab.sessions import get_calendar

CHILD = Path(__file__).resolve().parent / "isolated_build.py"

# Three cutoffs, spread across the fixture's window. Few, because each costs two interpreter
# starts; enough that a plant visible only at one position cannot slip through all of them.
CUTOFF_COUNT = 3


@pytest.fixture(autouse=True)
def _temp_directory_of_the_test(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Point this process's temp directory at the test's own, so an in-process build that writes
    a cache file (a planted one, say) leaves nothing in the machine's real temp directory.
    The children are unaffected: each is given a temp directory of its own."""
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))


@pytest.fixture(scope="module")
def synthetic() -> Synthetic:
    return _synthetic(get_calendar(load_settings()))


def _cutoffs(synthetic: Synthetic) -> list[dt.date]:
    informative = informative_cutoffs(synthetic.panel, synthetic.sessions)
    step = len(informative) // (CUTOFF_COUNT + 1)
    return [informative[step * (index + 1)] for index in range(CUTOFF_COUNT)]


@dataclass(frozen=True)
class Slate:
    """The clean directories one child gets. Never shared between two children."""

    root: Path
    cwd: Path
    tmp: Path
    home: Path
    cache: Path


# Parent variables a child is given, besides the directory variables set below. Found by trying:
# with none at all the child starts, reads the panel and builds the same table, so the list is
# empty. It stays a tuple of names so a future need is added here, visibly.
ALLOWED_PARENT_ENVIRONMENT: tuple[str, ...] = ()


@contextmanager
def _clean_slate() -> Iterator[tuple[Slate, dict[str, str]]]:
    """A new empty working directory, temp directory, home and cache, and the environment for them.

    Removed afterwards, so a stray file left by one child cannot be read by the next even if the
    hook failed to stop it. Resolved, because the temp directory is a symlink on macOS and the
    child reports resolved paths.
    """
    with tempfile.TemporaryDirectory(prefix="volab-child-") as raw:
        root = Path(raw).resolve()
        slate = Slate(*(root / name for name in ("", "cwd", "tmp", "home", "cache")))
        for directory in (slate.cwd, slate.tmp, slate.home, slate.cache):
            directory.mkdir()
        environment = {name: os.environ[name] for name in ALLOWED_PARENT_ENVIRONMENT}
        environment.update(
            TMPDIR=str(slate.tmp),
            HOME=str(slate.home),
            XDG_CACHE_HOME=str(slate.cache),
            PYTHONDONTWRITEBYTECODE="1",
        )
        yield slate, environment


def _run_child(*arguments: str) -> tuple[subprocess.CompletedProcess[str], Slate]:
    """The child, from a clean slate. ``-W error`` because pytest's filters do not reach it.

    ``-B`` and ``PYTHONDONTWRITEBYTECODE`` keep the child from writing ``.pyc`` files, which the
    child's write-audit hook would otherwise refuse.
    """
    with _clean_slate() as (slate, environment):
        finished = subprocess.run(
            [sys.executable, "-B", "-W", "error", str(CHILD), *arguments],
            capture_output=True,
            text=True,
            check=False,
            cwd=slate.cwd,
            env=environment,
        )
    return finished, slate


def _build_in_a_child(
    panel_path: Path, cutoff: dt.date, side: str, plant: str
) -> dict[str, object]:
    """One build, in a process of its own, from a clean slate of its own."""
    finished, _ = _run_child(str(panel_path), cutoff.isoformat(), side, f"--plant={plant}")
    assert finished.returncode == 0, (
        f"the isolated build failed for {side} at {cutoff}:\n{finished.stderr}"
    )
    payload: dict[str, object] = json.loads(finished.stdout)
    return payload


@pytest.fixture(scope="module")
def panel_file(synthetic: Synthetic, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The panel, handed to the children as a file.

    Written by the parent on purpose: a child that read the store itself would be reading without
    ``conftest``'s autouse holdout police, which does not exist in that process. Pickle rather
    than Parquet so the panel's dtypes cross unchanged -- the comparison downstream is byte-exact
    and a Parquet round trip has its own documented asymmetries.
    """
    path = tmp_path_factory.mktemp("isolation") / "panel.pkl"
    synthetic.panel.to_pickle(path)
    return path


def test_the_isolated_build_agrees_with_an_in_process_one_on_clean_code(
    synthetic: Synthetic, panel_file: Path
) -> None:
    """Anti-vacuity: the child must compute the same table the suite does.

    Without this, a child that silently built something else -- a different calendar, a panel
    mangled by the pickle, an import of some other ``volab`` -- would make every comparison below
    pass by comparing two wrong answers to each other.
    """
    cutoff = _cutoffs(synthetic)[0]
    from volab.identity import canonical_bytes

    table = build_module.build_features(
        truncate(synthetic.panel, cutoff), through=cutoff, calendar=get_calendar(load_settings())
    )
    import hashlib

    here = {
        str(column): hashlib.sha256(canonical_bytes(table[column])).hexdigest()
        for column in table.columns
    }
    there = _build_in_a_child(panel_file, cutoff, "truncated", "none")
    assert there["rows"] == len(table)
    assert there["columns"] == here, "the isolated build is not computing the suite's table"


def test_truncation_equivalence_holds_across_process_boundaries(
    synthetic: Synthetic, panel_file: Path
) -> None:
    """The clean row: honest code agrees whether or not the two builds share a process."""
    for cutoff in _cutoffs(synthetic):
        full = _build_in_a_child(panel_file, cutoff, "full", "none")
        cut = _build_in_a_child(panel_file, cutoff, "truncated", "none")
        assert full == cut, f"clean code disagreed across processes at {cutoff}"


def test_a_memoised_full_sample_statistic_escapes_an_in_process_comparison(
    synthetic: Synthetic,
) -> None:
    """E2 escaping, measured here rather than quoted from Phase 1.

    Both builds in one process, full panel first. The second build hits the cache the first one
    filled, so it is normalised by a statistic computed over rows it was never handed -- and the
    two tables agree, which is precisely how the escape passes for honest.

    This test asserts the escape, so it fails the day the escape stops working. That is
    deliberate: the subprocess test below is only worth its cost while this one holds, and a
    guarantee whose justification has quietly evaporated is the thing this project refuses.
    """
    from volab.identity import first_difference

    calendar = get_calendar(load_settings())
    cutoff = _cutoffs(synthetic)[0]

    memo_plant.reset()
    original = build_module.rv_proxy
    try:
        build_module.rv_proxy = memo_plant.memoised_rv_proxy
        # Full panel first: the cache is filled from the whole span.
        full = build_module.build_features(synthetic.panel, through=cutoff, calendar=calendar)
        # Truncated second, in the same process: the cache is reused.
        cut = build_module.build_features(
            truncate(synthetic.panel, cutoff), through=cutoff, calendar=calendar
        )
    finally:
        build_module.rv_proxy = original
        memo_plant.reset()

    assert first_difference(full, cut) is None, (
        "the memoised statistic no longer escapes an in-process comparison, so the subprocess "
        "test below is no longer justified by it; re-measure before relying on either"
    )


def test_process_isolation_catches_the_memoised_statistic_that_escapes_in_process(
    synthetic: Synthetic, panel_file: Path
) -> None:
    """The red case for E2's whole class. Same plant, one process each, caught.

    Nothing about the plant changed between this test and the one above it. The only difference
    is how many interpreters the comparison spans, which is the entire claim.
    """
    caught: list[dt.date] = []
    for cutoff in _cutoffs(synthetic):
        full = _build_in_a_child(panel_file, cutoff, "full", "memo")
        cut = _build_in_a_child(panel_file, cutoff, "truncated", "memo")
        if full != cut:
            caught.append(cutoff)
    assert caught == _cutoffs(synthetic), (
        f"the memoised statistic survived process isolation at "
        f"{sorted(set(_cutoffs(synthetic)) - set(caught))}"
    )


def test_a_memo_on_the_calendar_defeats_a_package_scoped_ast_ban() -> None:
    """Why the AST ban was rejected: cross-call state need not live in the package at all.

    ``get_calendar`` is memoised and hands every caller the same object, and that object takes
    arbitrary attributes. A scan over ``src/volab/features/`` cannot see a memo parked there,
    because there is no module-level name in the package to see. Run rather than reasoned about,
    since ``__slots__`` being ``()`` on the class makes the opposite look plausible.

    Nothing is left behind: the attribute is removed again, and the three dicts a package-scoped
    ban would have had to outlaw -- ``IV_SERIES``, ``FRED_SERIES`` and ``HAR_WINDOWS``, all
    constants -- are named here so the cost side of that rejected option is on the record too.
    """
    settings = load_settings()
    calendar = get_calendar(settings)
    assert getattr(type(calendar), "__slots__", None) == (), "the premise of this test changed"

    marker = "_volab_isolation_probe"
    assert not hasattr(calendar, marker)
    try:
        setattr(calendar, marker, {"scale": 1.234})
        again = get_calendar(settings)
        assert again is calendar, "get_calendar stopped handing back one shared object"
        assert getattr(again, marker) == {"scale": 1.234}, (
            "state no longer survives on the calendar, so a package-scoped AST ban may now be "
            "sufficient; re-measure before swapping the mechanism"
        )
    finally:
        delattr(calendar, marker)

    from volab.features.har import HAR_WINDOWS

    assert isinstance(build_module.IV_SERIES, dict)
    assert isinstance(build_module.FRED_SERIES, dict)
    assert isinstance(HAR_WINDOWS, dict)


def test_a_child_starts_from_a_clean_slate(
    panel_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The child's directories are the fresh ones, and the parent's environment does not leak in."""
    monkeypatch.setenv("VOLAB_PARENT_ONLY", "leaked")
    reports = []
    for _ in range(2):
        finished, slate = _run_child(str(panel_file), "2024-06-03", "full", "--probe")
        assert finished.returncode == 0, finished.stderr
        reports.append((json.loads(finished.stdout), slate))

    for report, slate in reports:
        assert report["cwd"] == str(slate.cwd)
        assert report["tmp"] == str(slate.tmp)
        assert report["home"] == str(slate.home)
        environment = report["environment"]
        assert environment["XDG_CACHE_HOME"] == str(slate.cache)
        assert "VOLAB_PARENT_ONLY" not in environment
        assert set(environment) <= {
            "TMPDIR",
            "HOME",
            "XDG_CACHE_HOME",
            "PYTHONDONTWRITEBYTECODE",
            "LC_CTYPE",  # added by Python's own locale coercion (PEP 538) on start
            "__CF_USER_TEXT_ENCODING",  # added by macOS
        }
    assert reports[0][1].root != reports[1][1].root, "two children shared a directory"


@pytest.mark.parametrize("plant", ["stray", "swallowed"])
def test_a_build_that_writes_a_file_is_refused_and_the_path_is_named(
    synthetic: Synthetic, panel_file: Path, plant: str
) -> None:
    """The red case for the hook: it can fail, and the failure says which file.

    ``stray`` writes a file into the child's temp directory in the middle of the build, which is
    exactly what a hidden on-disk cache does. ``swallowed`` does the same inside a broad
    ``except`` that hides any error, the usual shape of a best-effort cache; a hook that merely
    raised would let that child finish and exit 0. The child must be ended with the hook's exit
    code, and the path must be readable from what it printed.
    """
    cutoff = _cutoffs(synthetic)[0]
    finished, slate = _run_child(str(panel_file), cutoff.isoformat(), "full", f"--plant={plant}")
    assert finished.returncode == isolated_build.EXIT_REFUSED, finished.stderr
    assert "must not write to disk" in finished.stderr
    assert str(slate.tmp / stray_write_plant.STRAY_NAME) in finished.stderr


# What ``--probe-events`` must run on every platform; ``chflags`` is added where ``os`` has it.
PROBE_OPERATIONS = [
    "open_w",
    "open_a",
    "open_x",
    "mkdir",
    "rmdir",
    "rename",
    "replace",
    "unlink",
    "symlink",
    "link",
    "truncate",
    "chmod",
    "utime",
    "copyfile",
    "sqlite3",
    "subprocess",
    "system",
    "posix_spawn",
    "fork",
    "ctypes",
]


def test_the_hook_refuses_the_real_events_python_emits() -> None:
    """Run real operations in a child and check the hook refuses each, by Python's own names.

    The parametrized tests below hand-build their events, so a misspelled event name in the
    refusal list would pass them. Here the events are the ones Python really raises.
    """
    finished, _ = _run_child("unused", "2024-06-03", "full", "--probe-events")
    assert finished.returncode == 0, finished.stderr
    report = json.loads(finished.stdout)
    expected = set(PROBE_OPERATIONS) | ({"chflags"} if hasattr(os, "chflags") else set())
    assert set(report) == expected, "the probe skipped, or invented, an operation"
    assert [name for name, refused in report.items() if not refused] == []


@pytest.mark.parametrize(
    ("event", "args"),
    [
        ("open", ("/x/f", "w", 0)),
        ("open", ("/x/f", "a", 0)),
        ("open", ("/x/f", "r+", 0)),
        ("open", ("/x/f", None, os.O_WRONLY)),
        ("open", ("/x/f", None, os.O_RDONLY | os.O_CREAT)),
        ("os.mkdir", ("/x/d", 511, -1)),
        ("os.rename", ("/x/a", "/x/b", -1, -1)),
        ("os.remove", ("/x/f", -1)),
        ("os.rmdir", ("/x/d", -1)),
        ("os.symlink", ("/x/a", "/x/b", -1)),
        ("os.truncate", ("/x/f", 0)),
        ("shutil.copyfile", ("/x/a", "/x/b")),
        ("subprocess.Popen", ("/x/prog", ["prog"], None, None)),
        ("os.system", (b"/x/prog",)),
    ],
)
def test_the_refusal_rule_covers_each_kind_of_write(event: str, args: tuple[object, ...]) -> None:
    reason = isolated_build.write_refusal(event, args)
    assert reason is not None and "/x/" in reason


def test_ctypes_is_refused_only_late() -> None:
    """Refusing it earlier breaks the imports (``ctypes.dlopen`` fires during them)."""
    assert isolated_build.write_refusal("ctypes.dlopen", ("lib",)) is None
    assert isolated_build.write_refusal("ctypes.dlopen", ("lib",), late=True) is not None


@pytest.mark.parametrize(
    ("event", "args"),
    [
        ("open", ("/x/f", "r", 0)),
        ("open", ("/x/f", "rb", 0)),
        ("open", ("/x/f", None, os.O_RDONLY)),
        ("open", (7, "r", 0)),
        ("os.listdir", ("/x",)),
        ("import", ("json", None, None, None, None)),
    ],
)
def test_the_audit_hook_allows_reads_and_everything_else(
    event: str, args: tuple[object, ...]
) -> None:
    assert isolated_build.write_refusal(event, args) is None
