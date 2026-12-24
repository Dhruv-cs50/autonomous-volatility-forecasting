"""The only sanctioned path in or out of the Parquet store, and the guard that seals the holdout.

Statistical corrections do not catch leakage: a strategy built on a future-looking feature can
pass every deflated-Sharpe and PBO check and still be worthless. Only the data layer can refuse,
so this module refuses. ``load_panel`` is the sole way volab reads data, and this module is the
sole place permitted to touch Parquet at all -- in either direction.

The ``write_*`` functions at the bottom are the writing half. They exist mainly to make step 9
below unreachable: every row they accept must carry an ``as_of`` equal to the partition it is
being written into, so a file that contradicts its own ``date=`` partition cannot be produced by
this package. They do not consult the holdout boundary, and must not. Ingestion has to capture
post-``dev_end`` rows or Phase 6 could never score them; the seal is on reads.

The checks run in a fixed order, because which error surfaces first is part of the contract:

0. a passed ``Settings`` whose ``dev_end`` is later than the repository's, 1. unknown symbols,
2. a reversed window, 3. the holdout boundary -- before any filesystem access, 4. no matching
files, 5. the read, 6. absent columns, 7. a naive ``ts``, 8. a null ``as_of``, then a null in
any other mandatory column, 9. partition consistency, 10. the point-in-time filter, the
irreducible-duplicate check and deduplication, 11. an empty result, 12. the post-filter ``as_of``
assertion, 13. the audit line.

Past ``dev_end`` the refusal is a function of this checkout's HEAD as well as of the arguments and
the store: step 3 asks git whether a completed reveal record is committed, so the same call can be
answered differently before and after the reveal commit (held fixed within a process by a memo).
Reads at or below ``dev_end`` are unaffected, because ``past_dev_end and _reveal_committed(...)``
short-circuits before git is asked. Every read the purity assertions take -- truncation
equivalence, the walk-forward's fresh-interpreter origins, Phase 1's extent test -- is at
``end <= dev_end`` (``walkforward.load_for`` reads at ``end == dev_end`` and nothing else), so they
ask the predicate zero times and are exactly what they were. The dependency is real only for
reads past ``dev_end``, which are otherwise refused or keyed.

Step 0 exists because every rule below it reads ``dev_end`` from the settings it was handed. A
caller who hands over a later boundary is not unlocking the holdout, it is moving it, and the
two keys are never asked for -- so nothing downstream would ever see it.

Steps 4 to 12 run inside the audit's scope, so a holdout read that is refused leaves a line
behind too, with its ``outcome`` naming the refusal. Recording only successes would leave the
sealed window open to unlimited unrecorded probing.

Step 9 deliberately precedes step 10. A file parked under the wrong ``date=`` partition would
otherwise be discarded by the filter and reported as missing data -- a plausible-looking "no
data" answer derived from corrupt storage. Checking partition consistency first turns a silent
discard into a loud failure.

Step 12 is unreachable while step 9 and the filter are both correct. It costs one comparison and
is the last thing standing if either is ever broken.
"""

from __future__ import annotations

import contextlib
import contextvars
import dataclasses
import datetime as dt
import functools
import glob
import inspect
import json
import os
import re
import secrets
import subprocess
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

import volab
from volab.config import (
    DEFAULT_CONFIG_PATH,
    HOLDOUT_UNLOCK_ENV,
    Region,
    Settings,
    Splits,
    load_settings,
)
from volab.errors import (
    DatasetNotFound,
    HoldoutViolation,
    RawOverwrite,
    SchemaError,
    UnknownSymbol,
)
from volab.jsonl import append_text
from volab.paths import (
    MANDATORY_COLUMNS,
    Tier,
    curated_path,
    dataset_glob,
    features_path,
    raw_path,
)

AUDIT_FILENAME: str = "holdout_access.jsonl"
# Written on every line of the log. The guard parses only the schemas it knows, so a future format
# re-seals rather than half-opens.
AUDIT_SCHEMA: int = 1
_KNOWN_AUDIT_SCHEMAS: frozenset[int] = frozenset({1})
# Root-relative and deliberately NOT ``storage_root``: the writer appends under the configured
# storage root and the predicate asks git for this path, and the two coincide only under the
# committed ``storage.root``. That asymmetry is what stops a ``VOLAB_STORAGE_ROOT`` or a rehearsal's
# ``tmp_path`` from forging a reveal.
REVEAL_RECORD_GIT_PATH: str = "data/holdout_access.jsonl"
_REPO_ROOT: Path = DEFAULT_CONFIG_PATH.parent.parent
_ID_PATTERN = re.compile(r"\A[0-9a-f]{32}\Z")
_REVEAL_CACHE: dict[tuple[dt.date, dt.date, dt.date], bool] = {}
_REVEAL_SCOPE: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "volab_store_reveal_scope", default=None
)

# Re-bound under the private name this module has always used; ``config`` owns the string,
# because its own refusal has to point at the same unlock.
_UNLOCK_ENV = HOLDOUT_UNLOCK_ENV
# Supplied by DuckDB's Hive partitioning, not by the file: step 9 compares the two.
_PARTITION_COLUMN = "date"
_REQUIRED_COLUMNS: tuple[str, ...] = (*MANDATORY_COLUMNS, _PARTITION_COLUMN)
# The finest key the store can tell rows apart by. Two rows tying on all of it are
# indistinguishable, so neither can be called the current one.
_FULL_KEY: tuple[str, ...] = ("symbol", "ts", "as_of", "ingested_at")
_PACKAGE_DIR = Path(volab.__file__).resolve().parent
_GIT_TIMEOUT_SECONDS = 5.0


def _unlock_granted(allow_holdout: bool) -> bool:
    """Both keys, or nothing: an explicit argument *and* an explicit environment variable.

    Deliberately a plain module-level function, called by name rather than bound or aliased
    anywhere, so that the test suite's policing fixture can replace it and be sure every
    unlock attempt goes through its replacement.
    """
    return allow_holdout and os.environ.get(_UNLOCK_ENV) == "1"


def _matching_files(patterns: list[str]) -> list[str]:
    """Expand the scan patterns into the files to read.

    DuckDB raises on a pattern matching nothing; we'd rather say ``DatasetNotFound``, so the
    existence question is asked first and separately. The expansion is then what gets scanned,
    which also keeps one scope spanning several per-symbol patterns from aborting on the symbols
    that happen to have no files.

    A set, because overlapping patterns must not read a file twice. ``symbols=["SPY", "SPY"]``
    yields two identical patterns from ``dataset_glob``, DuckDB does not collapse a repeated
    path, and every row would then tie on the whole key -- accusing the store of a corruption
    that is really a slip in the caller's list. De-duplicated here rather than at the symbol
    check, so no other route to overlapping patterns can get around it.
    """
    return sorted({path for pattern in patterns for path in glob.glob(pattern)})


@functools.cache
def _scan_connection() -> duckdb.DuckDBPyConnection:
    """The one DuckDB connection ``_scan`` reads through, with the external file cache off.

    Not ``duckdb.sql``, whose process-wide default connection has that cache on. It keeps every
    distinct Parquet file read, bounded only by ``memory_limit`` (80% of RAM by default) -- so a
    process that reads many stores holds them all. CI's ``pytest`` step has died this way: one
    run killed with exit 137, three more losing the runner, consistent with memory starvation.
    The diagnosis on an 8 GB Mac measured the cache at roughly ten times on-disk size, and a peak
    of about 1.9 GB with it off at no measurable read-speed cost; no committed test reproduces
    those numbers. A private connection rather than a ``SET`` on the
    default one, so the setting neither depends on nor leaks into anyone else's DuckDB use.
    Nothing reads the store from threads; if that changes, take a ``.cursor()`` per call.
    """
    # Shared by every read in the process: a test that SETs on it must RESET in a finally.
    return duckdb.connect(config={"enable_external_file_cache": False})


def _scan(patterns: list[str]) -> pd.DataFrame:
    """Read every row under ``patterns``, with the Hive ``date`` partition value attached.

    By name, so a scope whose files predate a column added to their dataset reads that column as
    null for their rows, instead of raising or dropping it from every row by file order (R241).
    Step 5 reads every partition whatever ``end`` is, so old and new files always meet here. A
    file missing ``as_of`` reads it as null too, which step 8 refuses.
    """
    relation = _scan_connection().sql(
        "SELECT * FROM read_parquet($patterns, hive_partitioning := true, union_by_name := true)",
        params={"patterns": patterns},
    )
    return relation.df()


def _as_dates(column: pd.Series[Any]) -> pd.Series[Any]:
    """Normalise a date-ish column to ``datetime.date`` objects.

    ``as_of`` arrives from Parquet as ``date32`` while the Hive ``date`` value arrives from
    DuckDB's own partition-type inference. Both are converted here, in one place, so that a
    dtype mismatch can never make the step 9 comparison vacuously true.
    """
    return pd.to_datetime(column).dt.date


def _caller_frame() -> tuple[str, int]:
    """The first frame outside the volab package: who asked for the holdout, and where."""
    for frame in inspect.stack():
        if not Path(frame.filename).resolve().is_relative_to(_PACKAGE_DIR):
            module = str(frame.frame.f_globals.get("__name__", "unknown"))
            return module, frame.lineno
    return "unknown", 0


def _git_state(scope: Path | None = None) -> tuple[str, bool | None]:
    """The commit the read happened at and whether the tree was dirty.

    Falls back to ``("unknown", None)``: an audit line that cannot name the commit still beats
    no audit line.

    ``scope`` is the directory the dirtiness question is asked about, defaulting to the package
    itself -- which is the right scope for this module's audit stamp, where the question is
    whether the *read path* was modified. It is the wrong scope for a provenance claim about a
    whole run: a reviewer measured that with the default, an edit to ``config/base.yaml`` (which
    carries ``splits.dev_end`` and the universe) or to ``tests/`` reads as clean, so a line
    claiming to identify the code that ran would not. ``volab.walkforward`` passes the repository
    root for that reason. The parameter exists rather than a second ``git`` call because the two
    fixes below -- the lock flag and the pathspec -- cost this project an hour and a measurement
    respectively, and a copy is a place to forget them.
    """

    def run(*args: str) -> str | None:
        try:
            completed = subprocess.run(
                # ``--no-optional-locks`` is load-bearing, not tidiness. ``git status`` otherwise
                # takes ``index.lock`` to refresh the index, and this runs on every audited read
                # -- so a suite run would contend with a developer's own commit. Worse, the
                # timeout below kills git mid-refresh and leaves a zero-byte ``index.lock``
                # behind, which blocks every later commit until someone removes it by hand.
                # Measured in this repository: ``git status --porcelain`` takes 3.06s against a
                # 5.0s timeout, so the margin is 1.6x on 24,218 raw partitions over an
                # iCloud-synced directory. That lock cost this project roughly an hour before the
                # flag was traced as the cause. The flag makes the call read-only.
                ["git", "--no-optional-locks", *args],
                cwd=_PACKAGE_DIR if scope is None else scope,
                capture_output=True,
                text=True,
                check=False,
                timeout=_GIT_TIMEOUT_SECONDS,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        return None if completed.returncode != 0 else completed.stdout.strip()

    sha = run("rev-parse", "HEAD")
    if sha is None:
        return "unknown", None
    # The pathspec is a cost fix, not a correctness one. The untracked walk is the whole
    # expense -- ``!data/**/`` in .gitignore forces git across 80,742 files -- and the derivable
    # tiers cannot tell us anything about reproducibility that the commit does not. Measured
    # here: 2.70s unscoped against the 5.0s timeout, 0.018s scoped, and both still report a
    # tracked modification and an untracked file. ``-uno`` would be wrong: it drops the
    # untracked signal entirely.
    status = run(
        "status",
        "--porcelain",
        "--",
        ".",
        ":(exclude)data/raw",
        ":(exclude)data/curated",
        ":(exclude)data/features",
    )
    return sha, None if status is None else bool(status)


def git_state(scope: Path | None = None) -> tuple[str, bool | None]:
    """The commit the caller ran at, and whether the tree was dirty. Public, deliberately.

    ``_git_state`` is this module's own name for it and stays private because the audit stamp
    uses it with the package scope. This wrapper exists because the import ratchet in
    ``tests/test_import_discipline.py`` forbids any module outside ``store.py`` from importing a
    **private** name from here -- on the grounds that a private store helper reads Parquet with
    none of ``load_panel``'s guard. That rule is right and is not being weakened: the ratchet
    caught ``volab.walkforward`` importing ``_git_state`` and failed, which is the ratchet
    working.

    The resolution is a sanctioned public accessor rather than an exemption, because this
    particular helper touches **no Parquet at all** -- it runs ``git`` -- so the reasoning behind
    the ban does not reach it. It stays here rather than moving to a module of its own so that
    the two fixes it carries, ``--no-optional-locks`` and the pathspec, remain in one place
    beside the tests that pin them.
    """
    return _git_state(scope)


def _read_limit(splits: Splits, *, revealed: bool, unlocked: bool) -> dt.date:
    """The latest ``as_of`` this call may see. The whole seal, as one date.

    Three regions, three values, and the order is the precedence: a committed reveal makes the
    holdout ordinary history and the live region readable; the two keys open the sealed window and
    **stop at its end**; neither leaves ``dev_end``. Pure and total, so the twelve cells of
    (region x state) are a table a test can assert rather than a shape a reader must trust.
    """
    if revealed:
        return dt.date.max
    if unlocked:
        return splits.holdout_end
    return splits.dev_end


def read_limit(splits: Splits) -> dt.date:
    """The latest ``as_of`` a keyless read of ``splits`` may see; ``date.max`` once revealed.

    For the daily job's three stages only (``ingest``, ``features``, ``daily.forecast``), which
    bound their reads to ``min(--as-of, read_limit(splits))``; a caller scan in
    ``tests/test_store_seal.py`` keeps it so. Research reads stay at ``dev_end`` and never ask.
    Asked about the caller's splits, as ``load_panel`` asks; it holds no key and lifts nothing.
    """
    return _read_limit(splits, revealed=_reveal_committed(splits), unlocked=False)


def _is_iso_date(value: object, expected: dt.date) -> bool:
    # Compared as strings: ``date.fromisoformat`` accepts ``20251231``, which is not what a
    # record that pins a date is allowed to say.
    return isinstance(value, str) and value == expected.isoformat()


def _completed_reveal_in(text: str, splits: Splits) -> bool:
    """Pure. Does ``text`` hold an ordered, well-formed reveal pair scoped to ``splits``?

    True iff some ``reveal_open`` line pinning exactly ``splits``' three dates is followed, strictly
    later, by a ``reveal_complete`` line with the same 32-hex ``reveal_id``. Anything it cannot
    fully validate is skipped, and it never raises: a corrupt log must become "not revealed", not
    an exception on a read path.
    """
    opened: set[str] = set()
    for line in text.split("\n"):
        try:
            record = json.loads(line)
            if not isinstance(record, dict):
                continue
            schema = record.get("schema")
            # ``type`` rather than ``isinstance``: ``True`` and ``1.0`` both equal 1.
            if type(schema) is not int or schema not in _KNOWN_AUDIT_SCHEMAS:
                continue
            reveal_id = record.get("reveal_id")
            if not isinstance(reveal_id, str) or _ID_PATTERN.match(reveal_id) is None:
                continue
            kind = record.get("kind")
            if (
                kind == "reveal_open"
                and _is_iso_date(record.get("dev_end"), splits.dev_end)
                and _is_iso_date(record.get("holdout_start"), splits.holdout_start)
                and _is_iso_date(record.get("holdout_end"), splits.holdout_end)
            ):
                opened.add(reveal_id)
            elif kind == "reveal_complete" and reveal_id in opened:
                return True
        except Exception:  # ValueError, RecursionError, anything: this must not raise
            continue
    return False


def _reveal_committed_in(repo_root: Path, splits: Splits) -> bool:
    """One ``git cat-file`` against ``repo_root``'s HEAD, then ``_completed_reveal_in``.

    Every failure mode is False -- non-zero exit, ``OSError``, ``SubprocessError``, the timeout,
    a directory that is not a repository, a blob that is not text. Takes a root for testability;
    ``load_panel`` never calls it. HEAD and one subprocess, deliberately: asking all of history
    would let a record that was committed and then reverted keep the seal open forever.
    """
    try:
        completed = subprocess.run(
            # ``--no-optional-locks`` copied from ``_git_state``: see the comment there.
            [
                "git",
                "--no-optional-locks",
                "-C",
                str(repo_root),
                "cat-file",
                "blob",
                f"HEAD:{REVEAL_RECORD_GIT_PATH}",
            ],
            capture_output=True,
            check=False,
            timeout=_GIT_TIMEOUT_SECONDS,
        )
        if completed.returncode != 0:
            return False
        # Bytes, decoded here: ``text=True`` would raise ``UnicodeDecodeError`` on a binary blob.
        return _completed_reveal_in(completed.stdout.decode("utf-8", errors="replace"), splits)
    except Exception:  # this predicate must never raise; every failure means sealed
        return False


def _reveal_committed(splits: Splits) -> bool:
    """Memoised ``_reveal_committed_in(_REPO_ROOT, splits)``, keyed on the three dates.

    Asked about the **caller's** effective splits, so only a record scoped to them lifts anything.
    A cached False is fail-closed (restart the process after the reveal); a cached True matches the
    one-way lifecycle. There is no way, public or private, to set the answer to True.

    A plain module-level function, called by name and never bound or aliased anywhere, for the
    reason ``_unlock_granted`` is: the suite's policing fixture replaces it and must be sure
    every question about the seal's state goes through its replacement.
    """
    key = (splits.dev_end, splits.holdout_start, splits.holdout_end)
    if key not in _REVEAL_CACHE:
        _REVEAL_CACHE[key] = _reveal_committed_in(_REPO_ROOT, splits)
    return _REVEAL_CACHE[key]


def _reset_reveal_cache() -> None:
    """Forget the memo, forcing the next question back to git. It can only cause a re-derivation.

    Exists for the tests. Calling it from production code would make a reveal commit landing
    mid-process visible and break the per-process consistency the memo provides; the witness
    ``test_the_cache_reset_is_reachable_only_from_the_tests`` (W23) fails if any call site or
    mention appears under ``src/volab``, so that cannot happen quietly.
    """
    _REVEAL_CACHE.clear()


def reveal_is_committed() -> bool:
    """Whether this checkout's HEAD holds a completed reveal record for the repository's splits.

    Public on ``git_state``'s precedent: it runs ``git`` and reads no Parquet, so the import
    ratchet's reasoning does not reach it. Read-only; it lifts nothing.
    """
    return _reveal_committed(load_settings().splits)


def _append_audit(settings: Settings, record: dict[str, Any]) -> None:
    """Append one JSON object and flush it to the kernel, then fsync.

    The ONLY function in this package that appends to the log (``audit_tally`` only reads it), so
    a second writer with a different ordering cannot grow. ``flush`` buys durability across
    process death and ``fsync`` asks for it across power loss; measured, 0.070 ms against 0.053 ms
    for flush alone. Through ``append_text``, so a torn final line left by a killed writer gets a
    newline before this record rather than swallowing it, which would hide a look from
    ``audit_tally`` (R235).
    """
    append_text(
        settings.storage_root / AUDIT_FILENAME,
        json.dumps({"schema": AUDIT_SCHEMA, **record}) + "\n",
    )


@dataclasses.dataclass(frozen=True)
class AuditTally:
    """What the audit log holds. Read-only; nothing here lifts anything."""

    looks: int
    looks_closed: int
    attempts: tuple[str, ...]
    completed: frozenset[str]


def audit_tally(settings: Settings) -> AuditTally:
    """Count the sealed looks and the reveal attempts in ``settings``' audit log.

    Reads the log under ``storage_root``, which is where the writer appends -- not the committed
    blob the predicate asks git about. It therefore sees the attempt in progress, whose lines are
    not yet committed, which is the whole reason the write-up can report its own figures. Skips
    anything it cannot parse, exactly as ``_completed_reveal_in`` does, and never raises.

    Two numbers and not one: ``looks`` is the number of sealed reads, ``attempts`` the number of
    reveals begun. With one attempt spanning many reads they differ, and only the second is the
    "k" in "the k-th completed". Opens the log for reading, so it is the second function that
    names ``AUDIT_FILENAME``; it writes nothing and cannot touch the record the predicate reads.
    """
    path = settings.storage_root / AUDIT_FILENAME
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    looks = looks_closed = 0
    attempts: list[str] = []
    opened: set[str] = set()
    completed: set[str] = set()
    for line in text.split("\n"):
        try:
            record = json.loads(line)
            if not isinstance(record, dict):
                continue
            schema = record.get("schema")
            if type(schema) is not int or schema not in _KNOWN_AUDIT_SCHEMAS:
                continue
            kind = record.get("kind")
            if kind == "look_open":
                looks += 1
            elif kind == "look_close":
                looks_closed += 1
            elif kind in ("reveal_open", "reveal_complete"):
                reveal_id = record.get("reveal_id")
                if not isinstance(reveal_id, str) or _ID_PATTERN.match(reveal_id) is None:
                    continue
                if kind == "reveal_open":
                    if reveal_id not in opened:
                        attempts.append(reveal_id)
                    opened.add(reveal_id)
                elif reveal_id in opened:
                    completed.add(reveal_id)
        except Exception:  # anything: a tally of a corrupt log must not raise
            continue
    return AuditTally(looks, looks_closed, tuple(attempts), frozenset(completed))


def _now() -> str:
    return dt.datetime.now(dt.UTC).isoformat()


def _open_look(
    settings: Settings,
    *,
    dataset: str,
    tier: Tier,
    end: dt.date,
    start: dt.date | None,
    symbols: Sequence[str] | None,
) -> str:
    """Write and flush the ``look_open`` line and return its ``look_id``. Runs ``_git_state``."""
    caller_module, caller_lineno = _caller_frame()
    git_sha, git_dirty = _git_state()
    look_id = secrets.token_hex(16)
    _append_audit(
        settings,
        {
            "kind": "look_open",
            "look_id": look_id,
            "reveal_id": _REVEAL_SCOPE.get(),
            "ts": _now(),
            "dataset": dataset,
            "tier": tier.value,
            "end": end.isoformat(),
            "start": None if start is None else start.isoformat(),
            "symbols": None if symbols is None else list(symbols),
            "caller_module": caller_module,
            "caller_lineno": caller_lineno,
            "git_sha": git_sha,
            "git_dirty": git_dirty,
        },
    )
    return look_id


def _close_look(settings: Settings, *, look_id: str, outcome: str) -> None:
    """Write and flush the ``look_close`` line. Runs no git: the sha is on the open line."""
    _append_audit(
        settings,
        {
            "kind": "look_close",
            "look_id": look_id,
            "reveal_id": _REVEAL_SCOPE.get(),
            "ts": _now(),
            "outcome": outcome,
        },
    )


def record_reveal_opened(settings: Settings, *, details: Mapping[str, Any]) -> str:
    """Write and flush the ``reveal_open`` line, pinning ``settings.splits``; return its id.

    ``details`` is the reveal's evidence and is opaque to the guard.
    """
    reveal_id = secrets.token_hex(16)
    git_sha, git_dirty = _git_state()
    _append_audit(
        settings,
        {
            "kind": "reveal_open",
            "reveal_id": reveal_id,
            "ts": _now(),
            "dev_end": settings.splits.dev_end.isoformat(),
            "holdout_start": settings.splits.holdout_start.isoformat(),
            "holdout_end": settings.splits.holdout_end.isoformat(),
            "git_sha": git_sha,
            "git_dirty": git_dirty,
            "details": dict(details),
        },
    )
    return reveal_id


def record_reveal_completed(
    settings: Settings, reveal_id: str, *, details: Mapping[str, Any] | None = None
) -> None:
    """Write and flush the ``reveal_complete`` line for ``reveal_id``."""
    git_sha, git_dirty = _git_state()
    _append_audit(
        settings,
        {
            "kind": "reveal_complete",
            "reveal_id": reveal_id,
            "ts": _now(),
            "git_sha": git_sha,
            "git_dirty": git_dirty,
            "details": {} if details is None else dict(details),
        },
    )


@contextlib.contextmanager
def reveal_scope(reveal_id: str) -> Iterator[None]:
    """Attribute every look taken inside to ``reveal_id``.

    A context manager rather than a ``load_panel`` parameter: the reveal's reads go through
    ``volab.panel`` and ``volab.walkforward``, so a parameter would be threaded through four more
    signatures, and the guarded function's signature stays as it is. It labels lines and changes
    no bound. Re-entry with a different id raises ``RuntimeError``: one reveal event is one scope.
    """
    current = _REVEAL_SCOPE.get()
    if current is not None and current != reveal_id:
        raise RuntimeError(f"already inside reveal scope {current}; refusing to enter {reveal_id}")
    token = _REVEAL_SCOPE.set(reveal_id)
    try:
        yield
    finally:
        _REVEAL_SCOPE.reset(token)


def load_panel(
    dataset: str,
    *,
    end: dt.date,
    symbols: Sequence[str] | None = None,
    start: dt.date | None = None,
    columns: Sequence[str] | None = None,
    tier: Tier = Tier.CURATED,
    allow_holdout: bool = False,
    settings: Settings | None = None,
) -> pd.DataFrame:
    """Read a point-in-time panel, refusing anything that could leak the future.

    ``end`` is required and keyword-only: there is no "all data" sentinel, because the one
    request this layer exists to interrogate is "how far forward may I see?". Filtering keys on
    ``as_of``, never on ``ts``. The window is never silently clipped and an unexpectedly empty
    result is raised rather than returned.

    Reading past ``settings.splits.dev_end`` needs both ``allow_holdout=True`` and
    ``VOLAB_HOLDOUT_UNLOCK=1``, and leaves an audit line behind.

    A ``settings`` argument may be more conservative than the repository's configuration but
    never less: a ``dev_end`` later than the configured one is refused outright.
    """
    # 0. The guard's premise is that ``dev_end`` is the repository's own boundary. A hand-built
    #    Settings that moves it forward would walk straight past the seal without asking for a
    #    key, so ``_unlock_granted`` would never be called and nothing -- not this module, not
    #    the suite's policing fixture -- would intercept it. Checked before every other rule,
    #    so no path can reach the boundary test with a boundary the caller chose. An earlier
    #    ``dev_end`` is more conservative, and allowed.
    if settings is None:
        resolved = configured = load_settings()
    else:
        resolved = settings
        configured = load_settings()
        if resolved.splits.dev_end > configured.splits.dev_end:
            raise HoldoutViolation(
                f"the settings passed to load_panel carry splits.dev_end "
                f"{resolved.splits.dev_end}, later than the repository's configured dev_end "
                f"{configured.splits.dev_end}: moving the holdout boundary is not a way to read "
                f"past it. Unlock the window with allow_holdout=True and {_UNLOCK_ENV}=1 instead."
            )

    # 0b. ``holdout_end`` is load-bearing for read permission: it is where the two keys stop. A
    #     caller whose Settings carry a *later* one would widen what the keys reach into the live
    #     region, before the reveal, without adding a key. So it is clamped to the repository's,
    #     never later -- the direction is the opposite of ``config``'s refusal of an *earlier*
    #     one, which protects "a date the file seals must not silently become live"; this protects
    #     "the window the keys open must not extend past the sealed window". Clamped rather than
    #     refused, unlike step 0: the bound is computed in exactly one place, so the ``min`` is a
    #     complete fix with a conservative reading, and a refusal would also turn away a hand-built
    #     Splits whose ``holdout_end`` is later than the repository's even for a dev read, which
    #     asks for no permission at all. (``Splits.holdout_end`` is a required field since
    #     567616c; it once defaulted to ``dt.date.max``, which was the original reason.) It clips
    #     the caller's *permission*, in the safe direction only; the request itself is still
    #     refused loudly below. ``effective`` is used for all four things that
    #     follow -- the dev test, the predicate, the bound and the refusal's wording -- so none of
    #     them can disagree about where the regions are.
    effective = dataclasses.replace(
        resolved.splits,
        holdout_end=min(resolved.splits.holdout_end, configured.splits.holdout_end),
    )

    # 1. Symbols must name the configured universe or the exogenous series. A bare string would
    #    otherwise be iterated into single characters here instead of reaching dataset_glob's own
    #    refusal.
    if isinstance(symbols, str):
        raise ValueError(f"symbols must be a sequence of names, not a bare string: {symbols!r}")
    if symbols is not None:
        unknown = sorted(set(symbols) - set(resolved.universe) - set(resolved.exogenous))
        if unknown:
            raise UnknownSymbol(
                f"symbol(s) {unknown} are in neither the configured universe "
                f"{list(resolved.universe)} nor the exogenous series {list(resolved.exogenous)}"
            )

    # The same shape rules for columns: a bare string would be iterated into single characters
    # and an empty selection would return a frame with no columns. ``len`` rather than
    # truthiness, so a numpy array or ``pd.Index`` is judged by size, not by an ambiguous bool.
    if isinstance(columns, str):
        raise ValueError(f"columns must be a sequence of names, not a bare string: {columns!r}")
    if columns is not None and len(columns) == 0:
        raise ValueError("columns must not be empty; pass None to return every column")

    # 2. A reversed window is the caller's own mistake, not a data fault: a plain ValueError.
    if start is not None and end < start:
        raise ValueError(f"end {end} precedes start {start}")

    # 3. The seal, before any filesystem access whatsoever. One bound, one comparison: the three
    #    regions are the three values the bound can take, not three branches. Short-circuits are
    #    load-bearing: ``and`` keeps git and the keys off the dev path, and ``not revealed and``
    #    means the keys are not asked at all once a reveal is committed. The predicate is asked
    #    about ``effective`` -- the caller's own clamped splits -- never the repository's, which is
    #    the whole of the lift's scoping: a record pinning other dates says nothing about these.
    past_dev_end = end > effective.dev_end
    revealed = past_dev_end and _reveal_committed(effective)
    unlocked = past_dev_end and not revealed and _unlock_granted(allow_holdout)
    limit = _read_limit(effective, revealed=revealed, unlocked=unlocked)
    if end > limit:
        if effective.region_of(end) is Region.HOLDOUT:
            raise HoldoutViolation(
                f"end {end} is past dev_end {effective.dev_end}; reading the holdout window "
                f"needs both allow_holdout=True and {_UNLOCK_ENV}=1"
            )
        raise HoldoutViolation(
            f"end {end} is past dev_end {effective.dev_end}, in the live region (after "
            f"holdout_end {effective.holdout_end}): it is unreachable until a completed reveal "
            "record is committed, and no argument and no environment variable opens it"
        )
    audited = past_dev_end and not revealed
    # A look that cannot be logged does not happen: no ``suppress`` here, so an unwritable log
    # stops the read before step 4 touches the filesystem.
    look_id = (
        _open_look(resolved, dataset=dataset, tier=tier, end=end, start=start, symbols=symbols)
        if audited
        else ""
    )

    # Steps 4 to 12 run inside the audit's scope: once the seal has been opened for a look, the
    # attempt is closed out whether it succeeds or fails. The exception is re-raised untouched;
    # nothing here swallows or rewrites a refusal.
    try:
        # 4. Nothing to read is a missing dataset, not an empty answer. ``symbols=None`` means
        #    the configured universe, not every directory on disk: a typo'd or decommissioned
        #    ticker directory must not silently join the panel. Finding files for only some of
        #    the universe is not an error; finding them for none of it is.
        scope_symbols = resolved.universe if symbols is None else symbols
        patterns = dataset_glob(resolved.storage_root, tier, dataset, scope_symbols)
        matched = _matching_files(patterns)
        if not matched:
            scope = (
                f"universe {list(resolved.universe)}"
                if symbols is None
                else f"symbol(s) {list(symbols)}"
            )
            raise DatasetNotFound(
                f"no files match {tier.value}/{dataset} for {scope} under {resolved.storage_root}"
            )

        # 5. The read. No projection or partition pushdown, deliberately: steps 6 to 12 need
        #    ``ts``, ``as_of``, ``ingested_at`` and ``date`` whatever the caller asked for, so
        #    honouring a narrow projection here would quietly disable the checks the caller
        #    relies on, and step 9 must see rows the window excludes, so partitions are not
        #    pruned on ``end`` either. ``columns`` is applied at the very end instead.
        #    Correctness never depends on pruning.
        #    The matched files are handed over rather than the patterns: one scope now spans
        #    several per-symbol patterns, and DuckDB raises on any single pattern that matches
        #    nothing, so a universe symbol with no files would abort a scan the union answered.
        frame = _scan(matched)

        # 6. Every mandatory column, the partition value, and whatever the caller asked for.
        missing = [name for name in _REQUIRED_COLUMNS if name not in frame.columns]
        if missing:
            raise SchemaError(f"{tier.value}/{dataset} is missing mandatory column(s) {missing}")
        if columns is not None:
            absent = [name for name in columns if name not in frame.columns]
            if absent:
                raise SchemaError(f"{tier.value}/{dataset} has no requested column(s) {absent}")

        # 7. A naive ts cannot be placed on a timeline, so it cannot be trusted on one.
        if not isinstance(frame["ts"].dtype, pd.DatetimeTZDtype):
            raise SchemaError(
                f"{tier.value}/{dataset} column 'ts' must be timezone-aware, "
                f"got dtype {frame['ts'].dtype}"
            )

        # 8. as_of is what the guard asserts on; a null one cannot be asserted on at all.
        null_as_of = int(frame["as_of"].isna().sum())
        if null_as_of:
            raise HoldoutViolation(
                f"{tier.value}/{dataset} has {null_as_of} row(s) with a null as_of; "
                "point-in-time filtering cannot be verified"
            )
        # The other key columns get the same refusal as a data fault: the by-name read (R241)
        # fills a column a file lacks with nulls, and a row without its key cannot be placed.
        for name in _REQUIRED_COLUMNS:
            nulls = int(frame[name].isna().sum())
            if nulls:
                raise SchemaError(
                    f"{tier.value}/{dataset} has {nulls} row(s) with a null {name}; "
                    "a row must carry every mandatory column"
                )

        # 9. Assertion e1, BEFORE the filter: a row whose as_of contradicts its own partition
        #    means the store is corrupt. Filtering first would discard the evidence and report
        #    no data.
        as_of = _as_dates(frame["as_of"])
        partition = _as_dates(frame[_PARTITION_COLUMN])
        mismatched = as_of != partition
        if bool(mismatched.any()):
            first = frame.loc[mismatched, ["as_of", _PARTITION_COLUMN]].iloc[0]
            raise HoldoutViolation(
                f"{int(mismatched.sum())} row(s) in {tier.value}/{dataset} carry an as_of that "
                f"contradicts their date= partition, first as_of {first['as_of']} under "
                f"date={first[_PARTITION_COLUMN]}"
            )

        # 10. Point-in-time filter on as_of, then one row per (symbol, ts): the latest vintage
        #     at or before ``end`` wins. ``as_of`` leads the sort because it, not
        #     ``ingested_at``, is the point-in-time axis -- two rows sharing (symbol, ts) with
        #     different as_of are a designed-for case, one file per vintage in its own date=
        #     partition, and a revision backfilled after a later vintage was ingested must not
        #     supersede it. ``ingested_at`` breaks ties within one vintage, and nothing else.
        window = as_of <= end
        if start is not None:
            window &= as_of >= start
        frame = frame[window]

        # Rows tying on the whole key are indistinguishable, so no rule can name the current
        # one. Dropping one silently would be truncation for a dataset whose true grain is
        # finer than (symbol, ts) -- a silently wrong number, which this layer refuses to
        # produce. The store is declared corrupt instead.
        tied = frame.duplicated(list(_FULL_KEY), keep=False)
        if bool(tied.any()):
            first = frame.loc[tied, list(_FULL_KEY)].iloc[0]
            raise SchemaError(
                f"{int(tied.sum())} row(s) in {tier.value}/{dataset} tie on all of "
                f"{list(_FULL_KEY)}, first symbol {first['symbol']!r} ts {first['ts']} "
                f"as_of {first['as_of']} ingested_at {first['ingested_at']}: the store cannot "
                "say which of them is current"
            )

        frame = frame.sort_values(["as_of", "ingested_at"], kind="stable").drop_duplicates(
            ["symbol", "ts"], keep="last"
        )
        frame = frame.sort_values(["symbol", "ts"]).reset_index(drop=True)

        # 11. An empty frame is never returned where the caller expected rows.
        if frame.empty:
            window_text = f"up to {end}" if start is None else f"{start} to {end}"
            raise DatasetNotFound(f"no rows in {tier.value}/{dataset} have an as_of {window_text}")

        # 12. Assertion e2: what is about to be returned cannot see past end.
        maximum = _as_dates(frame["as_of"]).max()
        if maximum > end:
            raise HoldoutViolation(
                f"post-filter assertion failed: max(as_of) {maximum} exceeds end {end}"
            )
    except Exception as exc:
        # An unwritable audit log must not displace the refusal it was recording: the caller
        # has to see why the read was refused. On the success path below there is no exception
        # to protect, so a failure to record surfaces there instead of being swallowed.
        if audited:
            with contextlib.suppress(Exception):
                _close_look(resolved, look_id=look_id, outcome=type(exc).__name__)
        raise

    # 13. An unlocked read is closed out before the rows leave this function.
    if audited:
        _close_look(resolved, look_id=look_id, outcome="success")

    # Timestamps come back in UTC whatever the host's timezone is. DuckDB renders a TIMESTAMP
    # WITH TIME ZONE in its session timezone, which defaults to the system's, so the same read on
    # a laptop in America/Los_Angeles and on CI in UTC would otherwise return identical instants
    # under different dtypes -- ``datetime64[us, America/Los_Angeles]`` against
    # ``datetime64[us, UTC]``. The instants were always right; the dtype was not reproducible,
    # and for a project whose claim rests on reproducibility that is the same kind of defect. A
    # naive column is left alone rather than localised, because assuming a naive timestamp is UTC
    # is exactly the silent repair this layer refuses to make.
    aware = {
        name: frame[name].dt.tz_convert("UTC")
        for name in ("ts", "ingested_at")
        if isinstance(frame[name].dtype, pd.DatetimeTZDtype)
    }
    if aware:
        frame = frame.assign(**aware)

    # Last operation before returning, so every check above saw the full schema. The Hive
    # ``date`` column is a partition artefact duplicating ``as_of``; it is not part of the contract.
    if columns is None:
        return frame.drop(columns=[_PARTITION_COLUMN])
    return frame[list(columns)]


def _pinned_schema(frame: pd.DataFrame) -> pa.Schema:
    """The frame's own Arrow schema with the mandatory columns' types pinned.

    ``as_of`` must land as ``date32`` and the two timestamps as microsecond timestamps, because
    that is what ``tests/conftest.py`` writes and what ``_as_dates`` expects to read back. Left
    to inference, a column of ``datetime.date`` objects arrives as a string or an object column
    and step 9's comparison would be reading a different type than it was written as. Payload
    columns keep whatever Arrow infers.
    """
    inferred = pa.Schema.from_pandas(frame, preserve_index=False)
    zone = frame["ts"].dt.tz
    pinned = {
        "as_of": pa.date32(),
        "ts": pa.timestamp("us", tz=str(zone)),
        "ingested_at": pa.timestamp("us", tz="UTC"),
    }
    return pa.schema(
        [pa.field(field.name, pinned.get(field.name, field.type)) for field in inferred]
    )


def _write(frame: pd.DataFrame, path: Path, *, as_of: dt.date, allow_overwrite: bool) -> Path:
    """Validate ``frame`` against ``as_of`` and write it to ``path``, atomically.

    The checks run in a fixed order, for the same reason ``load_panel``'s do: which error a
    caller sees is part of the contract. Emptiness is judged before any dtype, because an empty
    frame's columns carry no usable dtype -- pandas gives ``float64`` to an empty list -- so a
    dtype complaint about a frame with no rows would name the wrong fault.
    """
    # ``datetime`` is a subclass of ``date``, so mypy accepts one here and the path builders
    # would silently emit ``date=2023-06-15T12:00:00`` -- a partition ``parse_path`` rejects and
    # Hive partitioning misreads. Phase 0 deferred this as a latent builder defect; it was
    # unreachable while nothing under ``src/`` wrote files, and this function is what makes it
    # reachable, so it is refused here rather than left to produce a corrupt partition.
    if isinstance(as_of, dt.datetime):
        raise SchemaError(f"as_of must be a plain date, not a datetime: {as_of!r}")

    missing = [name for name in MANDATORY_COLUMNS if name not in frame.columns]
    if missing:
        raise SchemaError(f"cannot write {path}: missing mandatory column(s) {missing}")

    if frame.empty:
        raise SchemaError(f"cannot write {path}: the frame has no rows")

    if not isinstance(frame["ts"].dtype, pd.DatetimeTZDtype):
        raise SchemaError(
            f"cannot write {path}: column 'ts' must be timezone-aware, "
            f"got dtype {frame['ts'].dtype}"
        )

    null_as_of = int(frame["as_of"].isna().sum())
    if null_as_of:
        raise SchemaError(f"cannot write {path}: {null_as_of} row(s) have a null as_of")

    # The whole reason this function exists. A row whose as_of disagrees with the partition it is
    # being written into is what load_panel step 9 raises on at read time; refusing it here means
    # that step can never fire on data this package wrote.
    disagreeing = _as_dates(frame["as_of"]) != as_of
    if bool(disagreeing.any()):
        first = frame.loc[disagreeing, "as_of"].iloc[0]
        raise SchemaError(
            f"cannot write {path}: {int(disagreeing.sum())} row(s) carry an as_of that "
            f"contradicts the partition being written, first {first} under date={as_of}"
        )

    # Checked after validation, deliberately: a schema fault is a code defect, while a collision
    # is often expected operational state -- a resumed backfill meeting work it already did. The
    # defect is the more useful thing to report first, and nothing has reached disk either way,
    # because the write below goes to a temp file and is renamed into place.
    if path.exists() and not allow_overwrite:
        raise RawOverwrite(
            f"{path} already exists and raw files are immutable; a second ingest of the same "
            "source, symbol and date within one second collides on the filename stamp"
        )

    table = pa.Table.from_pandas(frame, schema=_pinned_schema(frame), preserve_index=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Written beside the destination and moved into place, so a crash or a full disk leaves the
    # partition either absent or complete -- never a truncated Parquet file for a later read to
    # trip over. os.replace is atomic within a filesystem, and the temp file shares the directory
    # precisely to guarantee that.
    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=".part-", suffix=".parquet.tmp")
    os.close(descriptor)
    temporary = Path(name)
    try:
        pq.write_table(table, temporary)
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    return path


def write_raw(
    frame: pd.DataFrame,
    *,
    source: str,
    symbol: str,
    as_of: dt.date,
    ingested_at: dt.datetime,
    settings: Settings | None = None,
) -> Path:
    """Write one immutable raw partition and return its path.

    Refuses to replace an existing file: raw is the archive of what a vendor served, and for a
    trailing-window source it is the only copy of sessions that can no longer be refetched.
    """
    resolved = load_settings() if settings is None else settings
    path = raw_path(resolved.storage_root, source, symbol, as_of, ingested_at)
    return _write(frame, path, as_of=as_of, allow_overwrite=False)


def write_curated(
    frame: pd.DataFrame,
    *,
    dataset: str,
    symbol: str,
    as_of: dt.date,
    settings: Settings | None = None,
) -> Path:
    """Write one curated partition and return its path, replacing any existing file.

    Curated data is a deterministic derivation of raw, so overwriting is what makes a rebuild
    idempotent rather than a conflict.
    """
    resolved = load_settings() if settings is None else settings
    path = curated_path(resolved.storage_root, dataset, symbol, as_of)
    return _write(frame, path, as_of=as_of, allow_overwrite=True)


def write_features(
    frame: pd.DataFrame,
    *,
    feature_set: str,
    symbol: str,
    as_of: dt.date,
    settings: Settings | None = None,
) -> Path:
    """Write one feature partition and return its path, replacing any existing file."""
    resolved = load_settings() if settings is None else settings
    path = features_path(resolved.storage_root, feature_set, symbol, as_of)
    return _write(frame, path, as_of=as_of, allow_overwrite=True)
