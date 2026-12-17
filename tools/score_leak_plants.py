"""Score the planted leaks in ``tools/leak_plants/``: which of them does the test suite notice?

The list, the predictions and the scoring rules are ``docs/leak-plant-round.md``, committed before
any plant was run. This script prints the measurements that document's results quote.

**Never in your checkout, and never near sealed data.** A plant may loosen what a read can reach,
so it runs only in a throwaway clone from which everything dated after ``dev_end`` has been
physically removed: the rows inside the archived vendor payloads as well as the raw partitions.
The clone has no remote, and carries a marker file without which every command here refuses to
run. ``require_safe`` checks all of that again, in a fresh interpreter, before each plant is
applied and after each rebuild. Children get a short allow-list of environment variables instead
of a copy of the caller's, so nothing exported in a shell can reach them. No plant touches
``store.py`` or the reveal.

**A stale store is not a catch.** A plant that changes derived data would disagree with tables
built by clean code for a reason that has nothing to do with the leak, so each patch declares the
first stage it affects, and that stage and everything after it is deleted and rebuilt under the
plant, as CI does. **A plant that changes nothing is void**, not a miss: ``live`` counts what it
changed, against the clean build for a rebuilt plant and against a clean probe run otherwise.

    uv run --locked python tools/score_leak_plants.py build --tree DIR
    uv run --locked python tools/score_leak_plants.py baseline --tree DIR
    uv run --locked python tools/score_leak_plants.py plant author1 --tree DIR
    uv run --locked python tools/score_leak_plants.py plant author1 --tree DIR --full

``--full`` runs the whole suite and not only ``TARGETED``. A plant counts as missed only after it.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import gzip
import hashlib
import io
import json
import os
import shutil
import subprocess
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

from _harness import REPO, heading, note

PLANT_DIR = REPO / "tools" / "leak_plants"
MARKER = ".leak-plant-throwaway"
DEV_END = dt.date(2025, 12, 31)
TIERS = ("raw", "curated", "features")

# The first stage each plant affects. ``None`` acts at evaluation time and needs no rebuild.
REBUILD_FROM: dict[str, str | None] = {
    "author1": "features",
    "author2": "raw",
    "author3": "features",
    "author4": None,
    "author5": None,
    "blind1": "curated",
    "blind2": "features",
    "blind3": "features",
    "blind4": None,
    "blind5": None,
    # F1-05c: written by an author who had not read the checks (docs/leak-plant-round.md).
    "variant_curate": "curated",
    "variant_load": "features",
    "variant_targets": "features",
    "variant_isolation": None,
    "variant_model_inputs": None,
    "variant_scoring": None,
    "variant_date_literal": None,
}
# Plants that change the feature table, which is what the exhaustive sweep compares.
SWEPT = ("author1", "author2", "blind1", "blind2")

# Run first, to save time. Nothing is called missed on the strength of these alone.
TARGETED = tuple(
    f"tests/test_{name}.py"
    for name in (
        "point_in_time",
        "truncation_equivalence",
        "process_isolation",
        "walkforward",
        "walkforward_cli",
        "targets",
        "features_build",
        "features_cli",
        "curate",
        "ingest_archive",
        "ingest_bars",
        "ingest_fred",
        "ingest_vix",
        "real_panel",
        "coverage_real",
        "model_interface",
        "harx",
        "compare",
    )
)

_REBUILD = {
    "raw": ("volab.ingest", "build-raw"),
    "curated": ("volab.ingest", "curate"),
    "features": ("volab.features", "build"),
}

# Evaluation on SPY at h=1: every fifth session of 2020-2021, plus every session before a move
# beyond 3%. One GARCH contestant, because only it reads the return series.
_PROBE = """
import datetime as dt, json, sys
from volab.compare.cohorts import SHOOTOUT
from volab.compare.series import loss_series
from volab.config import load_settings
from volab.models.base import Cohort
from volab.sessions import get_calendar, sessions_between
from volab import walkforward as wf
s = load_settings(); cal = get_calendar(s)
panel, targets = wf.load_for(s, "SPY", 1)
first, last = dt.date(2020, 1, 2), dt.date(2021, 12, 31)
days = sessions_between(cal, first, last)
returns = wf.returns_through(panel, s.splits.dev_end, cal, symbol="SPY")
eve = [d for d, n in zip(days, days[1:]) if abs(returns[n]) > 0.03]
origins = sorted(set(days[::5]) | set(eve))
cohort = Cohort("leak-plant-probe", SHOOTOUT.models[:4])
done = wf.evaluate(panel, targets, origins, symbol="SPY", horizon=1, calendar=cal, cohort=cohort)
# To a file, not stdout: native optimiser output flushed at exit once broke the parse (F1-05c).
open(sys.argv[1], "w").write(json.dumps({
    "forecasts": {str(r.origin): r.forecasts for r in done.results},
    "realized": {str(r.origin): r.realized for r in done.results},
    "scored": len(loss_series(done, "mse", cohort=cohort.name).origins),
    "selectable": len(wf.scoreable_origins(s, targets, first=first, last=s.splits.dev_end)),
}))
"""

_REQUIRE_SAFE = """
import os, sys
from pathlib import Path
import volab
from volab.config import load_settings
root = Path(sys.argv[1]); s = load_settings()
assert Path(volab.__file__).resolve().is_relative_to(root), volab.__file__
assert Path(s.storage_root).resolve() == root / "data", s.storage_root
assert s.splits.dev_end.isoformat() == sys.argv[2], s.splits.dev_end
"""


def environment(tree: Path) -> dict[str, str]:
    """An allow-list, never a copy of the caller's environment."""
    scratch = tree.parent / "tmp"
    scratch.mkdir(exist_ok=True)
    kept = {name: os.environ[name] for name in ("PATH", "HOME", "LANG") if name in os.environ}
    return {**kept, "TMPDIR": str(scratch), "PYTHONDONTWRITEBYTECODE": "1"}


def run(tree: Path, *command: str, check: bool = True) -> str:
    completed = subprocess.run(
        command, cwd=tree, env=environment(tree), capture_output=True, text=True, check=False
    )
    if check and completed.returncode != 0:
        note(completed.stdout[-3000:] + completed.stderr[-3000:])
        raise SystemExit(f"{' '.join(command[:4])} failed with {completed.returncode}")
    return completed.stdout


def python(tree: Path, *arguments: str, check: bool = True) -> str:
    return run(tree, str(tree / ".venv" / "bin" / "python"), *arguments, check=check)


def probe(tree: Path) -> dict:
    out = tree.parent / "probe-run.json"
    stray = python(tree, "-c", _PROBE, str(out)).strip()
    if stray:
        print("probe stdout, ignored:", " | ".join(stray.splitlines()[:5]))
    return json.loads(out.read_text())


def require_throwaway(tree: Path) -> None:
    if tree == REPO or not (tree / MARKER).is_file():
        raise SystemExit(f"{tree} is not a throwaway tree built by this script")


def require_safe(tree: Path) -> None:
    """Refuse unless nothing past ``dev_end`` exists here and ``volab`` resolves inside ``tree``."""
    require_throwaway(tree)
    late = [p for p in tree.glob("data/*/*/*/date=*") if p.name[5:] > DEV_END.isoformat()]
    if late:
        raise SystemExit(f"{len(late)} partition(s) after {DEV_END}; first {late[0].name}")
    if (tree / "data" / "holdout_access.jsonl").exists():
        raise SystemExit("the throwaway tree holds a holdout audit log")
    python(tree, "-c", _REQUIRE_SAFE, str(tree), DEV_END.isoformat())


def _us_date(text: str) -> dt.date:
    return dt.datetime.strptime(text.strip(), "%m/%d/%Y").date()


def prune_payload(path: Path) -> int:
    """Drop every row of one archived payload dated after ``dev_end``; how many went."""
    source, body = path.parts[-3], gzip.decompress(path.read_bytes())
    if source.startswith("nasdaq"):
        document = json.loads(body)
        data = document.get("data") or {}
        bars = source == "nasdaq_bars"
        table = data.get("tradesTable" if bars else "dividends") or {}
        field = "date" if bars else "exOrEffDate"
        rows = table.get("rows") or []
        kept = [row for row in rows if _us_date(str(row[field])) <= DEV_END]
        if rows:
            table["rows"] = kept
        # Summary fields that quote the latest dividend. No parser reads them.
        for name in [key for key in data if key not in ("tradesTable", "dividends", "symbol")]:
            del data[name]
        pruned = json.dumps(document).encode()
    else:
        head, *rest = csv.reader(io.StringIO(body.decode("utf-8-sig")))
        rows = [row for row in rest if row and row[0].strip()]
        fred = source == "fred"
        # A FRED value is knowable the session after its date, so its cut is a day earlier.
        cut = DEV_END - dt.timedelta(days=1) if fred else DEV_END
        day = (lambda text: dt.date.fromisoformat(text.strip())) if fred else _us_date
        kept = [row for row in rows if day(row[0]) <= cut]
        buffer = io.StringIO()
        csv.writer(buffer, lineterminator="\n").writerows([head, *kept])
        pruned = buffer.getvalue().encode()
    path.write_bytes(gzip.compress(pruned, mtime=0))
    return len(rows) - len(kept)


def rebuild(tree: Path, stage: str) -> None:
    """Delete ``stage`` and everything after it, then build them again as CI does."""
    for tier in TIERS[TIERS.index(stage) :]:
        for dataset in (tree / "data" / tier).iterdir():
            if dataset.is_dir():
                shutil.rmtree(dataset)
    for tier in TIERS[TIERS.index(stage) :]:
        python(tree, "-m", *_REBUILD[tier])
        if tier == "raw":
            # A FRED value lagged past the boundary lands here; nothing may read it.
            for partition in tree.glob("data/raw/*/*/date=*"):
                if partition.name[5:] > DEV_END.isoformat():
                    shutil.rmtree(partition)
        require_safe(tree)


def digests(root: Path) -> dict[str, str]:
    """Every partition under ``root`` by relative path, with a digest of its bytes."""
    return {
        str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
        for tier in ("curated", "features")
        for path in sorted((root / tier).rglob("*.parquet"))
    }


def changed_partitions(tree: Path) -> Counter[str]:
    """Partitions, per dataset, that differ from the clean build's."""
    here, clean = digests(tree / "data"), digests(tree.parent / "clean_data")
    moved = [name for name in here.keys() | clean.keys() if here.get(name) != clean.get(name)]
    return Counter("/".join(name.split("/")[:2]) for name in moved)


def restore(tree: Path) -> None:
    """Back to the clean commit and the clean build, with nothing left in the scratch TMPDIR."""
    run(tree, "git", "checkout", "-q", "--", "src")
    run(tree, "git", "clean", "-fdq", "src")
    shutil.rmtree(tree.parent / "tmp", ignore_errors=True)
    for tier in TIERS:
        shutil.rmtree(tree / "data" / tier, ignore_errors=True)
        # An APFS clone: no bytes are copied until something writes.
        run(tree, "cp", "-Rc", str(tree.parent / "clean_data" / tier), str(tree / "data" / tier))
    run(tree, "git", "checkout", "-q", "--", "data")
    require_safe(tree)


def pytest(tree: Path, files: Sequence[str]) -> tuple[list[str], str]:
    """The failing tests and the summary line. The log is kept beside the tree."""
    output = python(tree, "-m", "pytest", "-q", "-rfEs", *files, check=False)
    lines = [line for line in output.splitlines() if line.strip()]
    if not lines or not any(word in lines[-1] for word in (" passed", " failed", " error")):
        note(output[-3000:])
        raise SystemExit("pytest did not finish")
    failing = [ln.split(" - ")[0] for ln in lines if ln.startswith(("FAILED", "ERROR"))]
    return failing, lines[-1].split(" in ")[0]


def build(tree: Path) -> None:
    if tree.exists():
        raise SystemExit(f"{tree} already exists")
    tree.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "clone", "-q", "--no-hardlinks", str(REPO), str(tree)], check=True)
    run(tree, "git", "remote", "remove", "origin")
    (tree / MARKER).touch()
    removed = sum(prune_payload(p) for p in sorted(tree.glob("data/vendor_payloads/*/*/*.gz")))
    # R239: the audit log is tracked since the 2026-12-14 reveal. It records reads, holds no market
    # data, and require_safe still refuses any tree that keeps it, so the clone drops it here.
    if (tree / "data" / "holdout_access.jsonl").exists():
        run(tree, "git", "rm", "-q", "data/holdout_access.jsonl")
    run(tree, "git", "add", "-A", "data/vendor_payloads", MARKER)
    identity = ("-c", "user.name=throwaway", "-c", "user.email=throwaway@example.invalid")
    run(tree, "git", *identity, "commit", "-qm", "throwaway: sealed rows removed")
    run(tree, "uv", "sync", "--locked", "-q")
    require_safe(tree)
    rebuild(tree, "raw")
    clean = tree.parent / "clean_data"
    clean.mkdir()
    for tier in TIERS:
        run(tree, "cp", "-Rc", str(tree / "data" / tier), str(clean / tier))
    heading("THE THROWAWAY TREE")
    print(f"vendor rows dated after {DEV_END} removed: {removed}")
    here, real = digests(clean), digests(REPO / "data")
    differing = sum(here.get(name) != real.get(name) for name in here.keys() | real.keys())
    print(
        f"curated and feature partitions: {len(here)}; differing from the real store: {differing}"
    )


def baseline(tree: Path) -> None:
    restore(tree)
    (tree.parent / "probe.json").write_text(json.dumps(probe(tree)))
    failing, summary = pytest(tree, ())
    heading("BASELINE, NO PLANT, WHOLE SUITE")
    print(summary)
    for name in failing:
        print(f"  {name}")
    (tree.parent / "baseline.json").write_text(json.dumps(failing))


def plant(tree: Path, name: str, *, full: bool, tests: Sequence[str] = ()) -> None:
    ignored = set(json.loads((tree.parent / "baseline.json").read_text()))
    restore(tree)
    patch = PLANT_DIR / f"{name}.patch"
    run(tree, "patch", "-p1", "--batch", "-s", "-i", str(patch))
    marked = run(tree, "grep", "-rl", f"LEAK PLANT {name}", "src").split()
    heading(f"{name.upper()}: {', '.join(marked)}")
    stage = REBUILD_FROM[name]
    if stage is None:
        clean = json.loads((tree.parent / "probe.json").read_text())
        planted = probe(tree)
        for model in next(iter(clean["forecasts"].values())):
            moved = sum(
                planted["forecasts"].get(day, {}).get(model) != values[model]
                for day, values in clean["forecasts"].items()
            )
            print(f"live: {model} forecast differs at {moved} of {len(clean['forecasts'])} origins")
        outcomes = sum(
            planted["realized"].get(d) != value for d, value in clean["realized"].items()
        )
        print(f"live: scored outcome differs at {outcomes}")
        print(f"live: origins in the loss series {clean['scored']} -> {planted['scored']}")
        print(f"live: scoreable origins {clean['selectable']} -> {planted['selectable']}")
    else:
        rebuild(tree, stage)
        moved_by_dataset = dict(sorted(changed_partitions(tree).items()))
        print(f"live: rebuilt from {stage}; partitions changed: {moved_by_dataset}")
    failing, summary = pytest(tree, () if full else (tuple(tests) or TARGETED))
    caught = [test for test in failing if test not in ignored]
    print(f"{'whole suite' if full else 'targeted files'}: {summary}; noticed by {len(caught)}")
    for test in caught:
        print(f"  {test}")
    if name in SWEPT and not full:
        print("exhaustive sweep, SPY:", end=" ")
        sweep = ("tools/sweep_truncation.py", "--tier", "real", "--exhaustive")
        print(python(tree, *sweep).splitlines()[1])
    restore(tree)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("build", "baseline", "plant"))
    parser.add_argument("name", nargs="?", choices=tuple(REBUILD_FROM))
    parser.add_argument("--tree", type=Path, required=True)
    parser.add_argument("--full", action="store_true", help="the whole suite, not TARGETED")
    parser.add_argument(
        "--tests", nargs="+", default=(), help="these test files instead of TARGETED (R239)"
    )
    arguments = parser.parse_args(argv)
    tree = arguments.tree.resolve()
    if arguments.command == "build":
        build(tree)
        return 0
    require_throwaway(tree)
    if arguments.command == "baseline":
        baseline(tree)
    elif arguments.name is None:
        parser.error("plant needs a name")
    else:
        plant(tree, arguments.name, full=arguments.full, tests=arguments.tests)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
