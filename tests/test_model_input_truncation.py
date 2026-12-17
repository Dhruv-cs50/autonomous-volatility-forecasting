"""What ``evaluate`` hands a model at ``t`` is the same whether the run ends at ``t`` or later.

``tests/test_walkforward.py`` and ``tests/test_model_interface.py`` check the model inputs on
synthetic panels and on one real-data byte comparison of the persisted per-origin rows. The
December round's plants ``author4`` and ``blind4`` both passed them:

* ``author4``: in ``evaluate``, when the session after the origin moved more than 3%, the last
  return handed to the models was replaced with that next-session return, read from the full
  ``panel``. The return **index** was unchanged, so ``RunAudit.record_returns`` saw nothing, and
  no fixture held a large move on the session after an origin.
* ``blind4``: ``load_for`` capped the targets at ``Q3 + 10 * IQR`` taken over the whole sample, so
  the training targets at an origin depended on later targets. The synthetic fixtures bypass
  ``load_for``, and the real-data tests that call it compare the model-free per-origin rows, whose
  columns the cap does not touch.

**The property** (the live ``load_for`` and ``evaluate`` on the real store; ``allow_holdout`` is
never set and nothing is written). For each universe symbol, horizon in ``HORIZONS_UNDER_TEST``
and origin ``t`` chosen by ``cutoff_rules``:

* run B, in this process: ``load_for`` with the real settings (reads at ``dev_end``, under
  conftest's police), then ``evaluate(..., origins=[t])``;
* run A, in a child process: ``load_for`` with a copy of the settings whose ``splits.dev_end`` is
  ``t`` (only ever earlier than the real one), then ``evaluate(..., origins=[t])``.

The cohort holds one capturing contestant (``isolated_views.Capture``): nothing is fitted. The two
outcomes must agree. If both evaluated the origin, the captured ``TrainingView`` must match in
**value**: the training frame (columns, dtypes, canonical bytes via ``first_difference``, index),
the origin's row, and the returns series (index, dtype, values). If B skipped the origin, A must
skip it too, with the same recorded reason. A mismatch names the symbol, horizon, origin, cutoff
kind and the first differing field.

**Why A is in a child, and B is not.** In one process the two runs share memory, and a memo that
ignores ``end`` is filled by whichever runs first and read by the other, so they agree and the
leak is invisible. The first version of this file ran both in this process; its reviewer measured
``blind4``'s fence memoised once per ``(symbol, horizon)`` passing the test (recomputed per call,
it failed). The same class is measured on the feature build in ``tests/test_process_isolation.py``.
Run A therefore runs in ``tests/isolated_views.py``, in one child for all symbols (it starts once
and shares the symbol-independent reads at each ``t``; every cache key includes ``end``, so a read
at one ``t`` cannot answer another), started from the same
clean slate as the LG-1.4 build children (fresh empty working directory, ``TMPDIR``, ``HOME`` and
cache, an environment with nothing from this process, ``-B``, ``sys.path`` taken from the
script's own location). The child never reads at ``dev_end``, so nothing run B computed from
later data can reach it. Run B stays here because it reads at the real ``dev_end`` and has to be
policed by conftest.

**The child is a deliberate exception to "a child never reads the store".** That rule exists
because conftest's police does not exist in a child. The child installs its own guard before any
read: ``VOLAB_HOLDOUT_UNLOCK`` must be absent from its environment, and every ``load_panel`` it
can reach is wrapped to refuse ``allow_holdout`` and any ``end`` later than the origin it is
working on. ``test_the_child_refuses_a_read_past_t`` proves the guard can fail. The child returns
its results as a pickle on stdout and writes nothing: the LG-1.4 write hook is installed in it.

**What is and is not covered.** An in-memory memo that ignores ``end`` is caught: A shares no
process with B and never reads at ``dev_end``. A cache file written during the run at a fixed
path is caught: the child cannot write it (the hook ends the process), and the child starts
before the parent loads anything at ``dev_end`` (``_run_a`` runs first, and ``_real`` asserts
it), so the parent cannot have filled the file for it. A cache left on disk by an *earlier*
process at a fixed path, read by both runs, is **not** caught; that is the limit LG-1.4 recorded
(reads are allowed). ``isolated_views``'s docstring has the same account.

**Reads are memoized, and only duplicates are removed.** In each process ``load_exogenous`` and
``load_bars`` are wrapped (``isolated_views.memoized_reads``) so an identical call (same dataset,
symbol and ``end``) is read once and handed out as a copy; a call with a different ``end`` is a
different read.

**The origins.** ``cutoff_rules.choose`` on each symbol's curated bars, kinds ``largest_moves``
(ranked on the day-over-day change of the **log** close, that is the log return, so a large move
at a high price level does not crowd out the rest) and ``strided`` (a calm origin from the middle
of the span). The test asserts that the strided kind yields an origin that is before ``dev_end``,
and evaluated, for every symbol and horizon. ``t == dev_end`` is never used: both runs would read
the same data and the comparison would be a no-op. Whether the largest-move origins reach the
trigger the plants needed is **reported, not used to choose them**: see
``test_every_largest_move_origin_is_followed_by_a_large_move``.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import functools
import json
import os
import pickle
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
import real_panel
from cutoff_rules import TALLY, choose
from isolated_views import (
    EXIT_REFUSED,
    UNLOCK_VARIABLE,
    Outcome,
    capture_at,
    memoized_reads,
)
from model_conformance import Spy, alone, make_toy, run_cohort
from test_process_isolation import _clean_slate

import volab.store as store
import volab.walkforward as wf
from volab.compare.sink import COMPARISON_LEDGER
from volab.errors import DatasetNotFound
from volab.features.targets import target_column, targets_dataset
from volab.identity import first_difference
from volab.ingest.curate import BARS_DATASET
from volab.models.base import TrainingView
from volab.panel import KEYS
from volab.paths import Tier
from volab.sessions import get_calendar, nth_session_after

HORIZONS_UNDER_TEST = (1, 5, 22, 66)
LARGEST_MOVES = 1
STRIDE = 2
# Opt-in sweep of every session in the dev window; ``tools/sweep_truncation.py --stage views``.
EXHAUSTIVE_ENV = "VOLAB_VIEWS_EXHAUSTIVE"
MINIMUM_TRAINING = 250
BIG_MOVE = 0.03
REPO = Path(__file__).resolve().parent.parent
CHILD = Path(__file__).resolve().parent / "isolated_views.py"
LEDGERS = (wf.TRIAL_LEDGER, COMPARISON_LEDGER, Path("data") / "holdout_access.jsonl")


@functools.cache
def _real(symbol: str, horizon: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """``load_for`` with the real settings (reads at ``dev_end``); read once per process."""
    settings = real_panel.settings()
    # Run A must be finished first: the child may share no on-disk state a parent read has filled.
    assert _run_a.cache_info().currsize > 0, "the parent read at dev_end before run A had finished"
    try:
        with memoized_reads():
            return wf.load_for(settings, symbol, horizon)
    except DatasetNotFound:
        pytest.fail(f"the store holds no data for {symbol} h{horizon}")


def _real_copy(symbol: str, horizon: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    panel, targets = _real(symbol, horizon)
    return panel.copy(deep=True), targets.copy(deep=True)


@functools.cache
def _closes(symbol: str) -> pd.Series:
    """The curated closes to the real ``dev_end``, read through ``store.load_panel`` itself.

    Not through ``load_bars`` or ``load_for``: the cutoff rules must not depend on a loader under
    test, so a loader that alters a close cannot hide the move from the rule that looks for it.
    """
    settings = real_panel.settings()
    try:
        frame = store.load_panel(
            BARS_DATASET,
            end=settings.splits.dev_end,
            symbols=[symbol],
            columns=(*KEYS, "close"),
            settings=settings,
        )
    except DatasetNotFound:
        pytest.fail(f"curated holds no bars for {symbol}")
    days = [pd.Timestamp(value).date() for value in frame["as_of"]]
    return pd.Series(frame["close"].to_numpy(dtype=float), index=days)


@functools.cache
def _first_target(symbol: str, horizon: int) -> dt.date:
    """The first ``as_of`` of the targets dataset, read through ``store.load_panel`` itself.

    Not through ``load_for``: this runs before the child, and ``load_for`` at ``dev_end`` must not.
    """
    settings = real_panel.settings()
    try:
        frame = store.load_panel(
            targets_dataset(horizon),
            end=settings.splits.dev_end,
            symbols=[symbol],
            columns=(*KEYS, target_column(horizon)),
            tier=Tier.FEATURES,
            settings=settings,
        )
    except DatasetNotFound:
        pytest.fail(f"the store holds no h{horizon} targets for {symbol}")
    return min(pd.Timestamp(value).date() for value in frame["as_of"])


def _cutoffs(symbol: str) -> dict[str, list[dt.date]]:
    settings = real_panel.settings()
    return choose(
        np.log(_closes(symbol)),
        calendar=get_calendar(settings),
        last=settings.splits.dev_end,
        moves=LARGEST_MOVES,
        stride=STRIDE,
        exhaustive=bool(os.environ.get(EXHAUSTIVE_ENV)),
    )


def _candidates(symbol: str) -> dict[str, list[dt.date]]:
    """The two kinds this test sweeps, restricted to origins before ``dev_end``."""
    dev_end = real_panel.settings().splits.dev_end
    found = _cutoffs(symbol)
    return {kind: [d for d in found[kind] if d < dev_end] for kind in ("largest_moves", "strided")}


# ---------------------------------------------------------------------------
# The comparison, and proof that it can fail.
# ---------------------------------------------------------------------------


def _series_difference(left: pd.Series, right: pd.Series) -> str | None:
    """Index, dtype and value, with a null equal to a null; the first disagreement, or ``None``."""
    if list(left.index) != list(right.index):
        return f"index differs: {list(left.index)[-3:]} vs {list(right.index)[-3:]}"
    if left.dtype != right.dtype:
        return f"dtype {left.dtype} vs {right.dtype}"
    for key, one, two in zip(left.index, left.to_list(), right.to_list(), strict=True):
        if not (one == two or (pd.isna(one) and pd.isna(two))):
            return f"{key}: {one!r} vs {two!r}"
    return None


def view_difference(a: TrainingView, b: TrainingView) -> str | None:
    """Where two captured views first disagree, as ``field: detail``, or ``None``."""
    for name in ("symbol", "origin", "horizon", "response", "minimum_training", "stride"):
        if getattr(a, name) != getattr(b, name):
            return f"{name}: {getattr(a, name)!r} vs {getattr(b, name)!r}"
    if list(a.training.index) != list(b.training.index):
        return "training index differs"
    detail = first_difference(a.training, b.training)
    if detail is not None:
        return f"training: {detail}"
    detail = _series_difference(a.row, b.row)
    if detail is not None:
        return f"row: {detail}"
    detail = _series_difference(a.returns, b.returns)
    if detail is not None:
        return f"returns: {detail}"
    return None


def outcome_difference(a: Outcome, b: Outcome) -> str | None:
    """The first disagreement between two outcomes (a view or a recorded skip), or ``None``."""
    if a[0] != b[0]:
        return f"one run evaluated the origin and the other skipped it ({a[0]} vs {b[0]})"
    if a[0] == "skipped":
        return None if a[1] == b[1] else f"skip reasons differ: {a[1]!r} vs {b[1]!r}"
    return view_difference(a[1], b[1])


def _toy_view() -> TrainingView:
    toy = make_toy(1)
    spy = Spy()
    run_cohort(toy, alone(spy))
    assert spy.views, "the synthetic run produced no view to doctor"
    return spy.views[-1]


def test_the_comparison_names_each_field_it_is_meant_to_see() -> None:
    """Every field and property the comparison reads can fail it, and says which one did."""
    view = _toy_view()
    assert view_difference(view, view) is None
    assert pd.notna(view.training[view.response].iloc[-1]), "the doctored cell must hold a number"

    def with_returns(change: Any) -> pd.Series:
        returns = view.returns.copy()
        return change(returns)

    def bump_last(series: pd.Series) -> pd.Series:
        series.iloc[-1] = series.iloc[-1] + 0.5
        return series

    bumped_row = view.row.copy()
    bumped_row[bumped_row.index[-1]] = 1.0 + float(
        bumped_row.iloc[-1] if pd.notna(bumped_row.iloc[-1]) else 0.0
    )
    bumped_training = view.training.copy()
    bumped_training.loc[bumped_training.index[-1], view.response] += 1.0
    retyped_row = view.row.astype("string") if view.row.dtype == object else view.row.astype(object)
    shifted_returns = view.returns.copy()
    shifted_returns.index = [day + dt.timedelta(days=1) for day in shifted_returns.index]

    doctored: dict[str, tuple[TrainingView, str]] = {
        "symbol": (dataclasses.replace(view, symbol="NOPE"), "symbol: "),
        "origin": (
            dataclasses.replace(view, origin=view.origin - dt.timedelta(days=1)),
            "origin: ",
        ),
        "horizon": (dataclasses.replace(view, horizon=view.horizon + 1), "horizon: "),
        "response": (dataclasses.replace(view, response="other"), "response: "),
        "minimum_training": (
            dataclasses.replace(view, minimum_training=view.minimum_training + 1),
            "minimum_training: ",
        ),
        "stride": (dataclasses.replace(view, stride=view.stride + 1), "stride: "),
        "training index alone": (
            dataclasses.replace(
                view, training=view.training.set_axis(range(1000, 1000 + len(view.training)))
            ),
            "training index differs",
        ),
        "training value": (dataclasses.replace(view, training=bumped_training), "training: "),
        "training dtype": (
            dataclasses.replace(
                view,
                training=view.training.assign(
                    **{view.response: view.training[view.response].astype("float32")}
                ),
            ),
            "training: ",
        ),
        "row value": (dataclasses.replace(view, row=bumped_row), "row: "),
        "row index": (
            dataclasses.replace(
                view, row=view.row.rename(index={view.row.index[-1]: "renamed_column"})
            ),
            "row: index differs",
        ),
        "row dtype": (dataclasses.replace(view, row=retyped_row), "row: "),
        "returns value, same index": (
            dataclasses.replace(view, returns=with_returns(bump_last)),
            "returns: ",
        ),
        "returns index": (dataclasses.replace(view, returns=shifted_returns), "returns: index"),
        "returns dtype": (
            dataclasses.replace(view, returns=view.returns.astype("float32")),
            "returns: dtype",
        ),
    }
    for field, (other, expected) in doctored.items():
        detail = view_difference(view, other)
        assert detail is not None, f"a doctored {field} went unseen"
        assert detail.startswith(expected), f"a doctored {field} was reported as {detail!r}"


def test_the_outcome_comparison_sees_a_skip_that_differs() -> None:
    """A skip against a view, and two skips with different reasons, are both differences."""
    view = _toy_view()
    day = view.origin
    assert outcome_difference(("view", view), ("view", view)) is None
    assert outcome_difference(("skipped", ((day, "a"),)), ("skipped", ((day, "a"),))) is None
    assert outcome_difference(("view", view), ("skipped", ((day, "a"),))) is not None
    assert outcome_difference(("skipped", ((day, "a"),)), ("skipped", ((day, "b"),))) is not None


# ---------------------------------------------------------------------------
# The child, and its guard.
# ---------------------------------------------------------------------------


def _swept(symbol: str) -> dict[str, list[dt.date]]:
    """The origins each kind sweeps: before ``dev_end`` and not before the first target.

    A load at an origin before the first target of the longest horizon has no rows to return and
    raises ``DatasetNotFound`` in either run: that is the store's contract, not a view to compare.
    """
    first_target = _first_target(symbol, max(HORIZONS_UNDER_TEST))
    swept = {
        kind: [d for d in days if d >= first_target] for kind, days in _candidates(symbol).items()
    }
    for kind, days in swept.items():
        assert days, f"{symbol}: no {kind} origin is both before dev_end and after the first target"
    return swept


def _origins(symbol: str) -> list[dt.date]:
    return sorted({day for days in _swept(symbol).values() for day in days})


def _child_command(
    plan: dict[str, list[dt.date]], horizons: tuple[int, ...], *extra: str
) -> list[str]:
    return [
        sys.executable,
        "-B",
        "-W",
        "error",
        str(CHILD),
        "--plan",
        json.dumps({symbol: [day.isoformat() for day in days] for symbol, days in plan.items()}),
        "--horizons",
        ",".join(str(h) for h in horizons),
        "--minimum-training",
        str(MINIMUM_TRAINING),
        *extra,
    ]


@functools.cache
def _run_a() -> dict[tuple[str, int, dt.date], Outcome]:
    """Run A for the whole universe in ONE child from a clean slate; its pickled outcomes.

    Cached, so the first symbol's test pays for it and the others read the result.
    """
    assert not _real.cache_info().currsize, "a parent read at dev_end came before run A started"
    plan = {symbol: _origins(symbol) for symbol in real_panel.settings().universe}
    with _clean_slate() as (slate, environment):
        finished = subprocess.run(
            _child_command(plan, HORIZONS_UNDER_TEST),
            capture_output=True,
            check=False,
            cwd=slate.cwd,
            env=environment,
        )
        assert finished.returncode == 0, (
            f"the isolated run A failed ({finished.returncode}):\n"
            f"{finished.stderr.decode(errors='replace')}"
        )
    outcomes: dict[tuple[str, int, dt.date], Outcome] = pickle.loads(finished.stdout)
    return outcomes


def test_the_child_refuses_a_read_past_t() -> None:
    """The child's own guard can fail: asked to read one day past ``t`` it must end non-zero."""
    origin = _candidates("SPY")["largest_moves"][0]
    with _clean_slate() as (slate, environment):
        finished = subprocess.run(
            _child_command({"SPY": [origin]}, (1,), "--probe-past"),
            capture_output=True,
            text=True,
            check=False,
            cwd=slate.cwd,
            env=environment,
        )
    later = origin + dt.timedelta(days=1)
    assert finished.returncode == EXIT_REFUSED, (finished.returncode, finished.stderr)
    assert f"end={later}" in finished.stderr, finished.stderr


def test_the_child_refuses_to_write_a_file() -> None:
    """The LG-1.4 write hook is armed in the child: opening a file for writing ends it."""
    with _clean_slate() as (slate, environment):
        finished = subprocess.run(
            _child_command({"SPY": [dt.date(2020, 3, 13)]}, (1,), "--probe-write"),
            capture_output=True,
            text=True,
            check=False,
            cwd=slate.cwd,
            env=environment,
        )
    assert finished.returncode == EXIT_REFUSED, (finished.returncode, finished.stderr)
    assert "must not write" in finished.stderr


def test_the_child_refuses_to_start_with_the_holdout_key_in_its_environment() -> None:
    origin = _candidates("SPY")["largest_moves"][0]
    with _clean_slate() as (slate, environment):
        environment[UNLOCK_VARIABLE] = "1"
        finished = subprocess.run(
            _child_command({"SPY": [origin]}, (1,)),
            capture_output=True,
            text=True,
            check=False,
            cwd=slate.cwd,
            env=environment,
        )
    assert finished.returncode == EXIT_REFUSED, (finished.returncode, finished.stderr)
    assert UNLOCK_VARIABLE in finished.stderr


def test_the_guard_refuses_what_it_is_meant_to() -> None:
    from isolated_views import refusal

    day = dt.date(2020, 1, 2)
    assert refusal(day, False, day) is None
    assert refusal(day - dt.timedelta(days=1), False, day) is None
    assert "later than" in (refusal(day + dt.timedelta(days=1), False, day) or "")
    assert "allow_holdout" in (refusal(day, True, day) or "")
    assert "before any origin" in (refusal(day, False, None) or "")
    assert refusal(None, False, day) is not None
    assert "plain date" in (refusal(pd.Timestamp(day), False, day) or "")


# ---------------------------------------------------------------------------
# The property on the real store.
# ---------------------------------------------------------------------------


def _ledger_bytes() -> tuple[bytes | None, ...]:
    """The ledgers' bytes; ``None`` if one is absent, so absent before and after agree."""
    return tuple((REPO / path).read_bytes() if (REPO / path).exists() else None for path in LEDGERS)


@pytest.mark.parametrize("symbol", list(real_panel.settings().universe))
def test_the_views_at_t_equal_the_views_from_a_run_whose_dev_end_is_t(symbol: str) -> None:
    settings = real_panel.settings()
    ledgers = _ledger_bytes()
    isolated_all = _run_a()  # first: the child starts before any parent read at dev_end
    by_kind = _swept(symbol)
    origins = _origins(symbol)

    reference: dict[tuple[int, dt.date], Outcome] = {}
    for horizon in HORIZONS_UNDER_TEST:
        panel, targets = _real_copy(symbol, horizon)
        for origin in origins:
            reference[(horizon, origin)] = capture_at(
                panel,
                targets,
                symbol=symbol,
                horizon=horizon,
                origin=origin,
                minimum_training=MINIMUM_TRAINING,
                settings=settings,
            )
    isolated = {
        (horizon, origin): outcome
        for (name, horizon, origin), outcome in isolated_all.items()
        if name == symbol
    }
    assert set(isolated) == set(reference), f"{symbol}: the child answered a different set"

    compared: dict[str, set[tuple[int, dt.date]]] = {kind: set() for kind in by_kind}
    skipped_agreed = 0
    disagreements: list[str] = []
    for kind, days in by_kind.items():
        for horizon in HORIZONS_UNDER_TEST:
            for origin in days:
                one, other = isolated[(horizon, origin)], reference[(horizon, origin)]
                difference = outcome_difference(one, other)
                if difference is not None:
                    disagreements.append(
                        f"{symbol} h{horizon} origin {origin} ({kind}): {difference}"
                    )
                elif other[0] == "view":
                    compared[kind].add((horizon, origin))
                else:
                    skipped_agreed += 1

    TALLY.append(
        (
            f"views {symbol} (horizon, origin) pairs",
            len(HORIZONS_UNDER_TEST) * sum(len(days) for days in by_kind.values()),
            disagreements,
        )
    )
    assert not disagreements, (
        f"{len(disagreements)} (horizon, origin) pair(s) were handed a different view, or a "
        f"different skip, by a run that ends at t and a run that reads on to dev_end, so what a "
        f"model sees at t depends on data after t; first: {disagreements[0]}"
    )
    for kind, done in compared.items():
        for horizon in HORIZONS_UNDER_TEST:
            assert any(h == horizon for h, _ in done), (
                f"{symbol} h{horizon}: no {kind} origin was evaluated by both runs and compared"
            )
    assert _ledger_bytes() == ledgers, "the sweep wrote to a ledger"


def test_every_largest_move_origin_is_followed_by_a_large_move() -> None:
    """Evidence, not selection: the swept largest-move origins sit before a move over ``BIG_MOVE``.

    The origins were chosen from the log closes alone, by ``cutoff_rules``; this counts them
    afterwards and asserts that **every** one is followed by a next-session return larger than
    ``BIG_MOVE``, which is the trigger ``author4`` needed.
    """
    _run_a()  # the child goes before any parent read at dev_end
    settings = real_panel.settings()
    calendar = get_calendar(settings)
    missing: list[str] = []
    swept = 0
    for symbol in settings.universe:
        panel, _ = _real_copy(symbol, 1)
        returns = wf.returns_through(panel, settings.splits.dev_end, calendar, symbol=symbol)
        for origin in _candidates(symbol)["largest_moves"]:
            swept += 1
            after = returns.get(nth_session_after(calendar, origin, 1))
            if after is None or not abs(after) > BIG_MOVE:
                missing.append(f"{symbol} {origin}: next-session return {after!r}")
    assert swept > 0
    assert not missing, f"largest-move origins with no move over {BIG_MOVE} after them: {missing}"
