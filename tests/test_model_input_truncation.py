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

**The property** (the live ``load_for`` and ``evaluate`` on the real store, read to ``dev_end``
and no further; ``allow_holdout`` is never set and nothing is written). For each universe symbol,
horizon in ``HORIZONS_UNDER_TEST`` and origin ``t`` chosen by ``cutoff_rules``:

* run B: ``load_for`` with the real settings, then ``evaluate(..., origins=[t])``;
* run A: ``load_for`` with a copy of the settings whose ``splits.dev_end`` is ``t`` (only ever
  moved earlier, asserted), then ``evaluate(..., origins=[t])``.

The cohort holds one capturing contestant (``model_conformance.Spy``): nothing is fitted, so the
test costs the loads. The two ``TrainingView`` captured must agree in **value**, not only index:
the training frame (columns, dtypes, canonical bytes via ``first_difference``, index), the
origin's row, and the returns series (index, dtype and values). A mismatch names the symbol,
horizon, origin, cutoff kind and the first differing field.

``load_for`` has no ``end`` parameter and gets none (its docstring says why), so run A moves
``dev_end`` itself. That also exercises the on-disk readers at ``t``, which is the point.

**What this does not cover.** It runs in the test process. A cache that lives on disk and is
seeded by an earlier run is the class ``tests/test_process_isolation.py`` and the isolated build
children cover (LG-1.4), and the store is never read by a child: a child that read it would be
a second route to the sealed data. Both reads here are made by this process, so a cache that
lives in this process, or a file one load writes and the next reads, is exactly what the equality
of A and B can see; a cache written by a *previous* process and read by both runs identically is
not.

**Reads are memoized, and only duplicates are removed.** ``load_exogenous`` and ``load_bars`` are
wrapped (``_memoized_reads``) so an identical call (same dataset, symbol and ``end``) is read from
the store once per process and handed out as a copy. A call with a different ``end`` is a
different read, so run A's reads at ``t`` are real reads at ``t``. Without the wrapper the same
sweep reads the exogenous series once per symbol and horizon rather than once per ``t``.

**The origins.** ``cutoff_rules.choose`` on each symbol's curated closes, kinds ``largest_moves``
and ``strided``. ``LARGEST_MOVES`` and ``STRIDE`` are as small as the read cost allows; the other
kinds are covered by the earlier truncation stories, and the first session has no history. An
origin is dropped before run A if run B does not evaluate it (too little history), and one that B
evaluates but A does not fails. ``t == dev_end`` is never used: both runs would load the same
data and the comparison would be a no-op. Whether the origins reach the trigger the plants needed
is **reported, not used to choose them**: see
``test_the_origins_include_sessions_before_a_large_move``.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import functools
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from unittest import mock

import pandas as pd
import pytest
import real_panel
from cutoff_rules import choose
from model_conformance import Spy, alone, make_toy, run_cohort

import volab.panel as panel_module
import volab.walkforward as wf
from volab.compare.sink import COMPARISON_LEDGER
from volab.config import Settings
from volab.errors import DatasetNotFound
from volab.identity import first_difference
from volab.models.base import TrainingView
from volab.sessions import get_calendar, nth_session_after

HORIZONS_UNDER_TEST = (1, 22)
# Measured on the real store: the rules give each symbol 2 largest-move origins (the session of
# the largest close change and the one before it) and 1 strided origin that has history, so 9
# (symbol, origin) pairs and 5 distinct origins; each is a real read at its own ``dev_end``. All 6
# largest-move origins are followed by a session that moves more than 3%.
LARGEST_MOVES = 1
STRIDE = 2
MINIMUM_TRAINING = 250
BIG_MOVE = 0.03
REPO = Path(__file__).resolve().parent.parent

_BARS: dict[tuple[str, dt.date], pd.DataFrame] = {}
_EXOGENOUS: dict[tuple[str, tuple[str, ...], str, dt.date], pd.DataFrame | None] = {}


@contextmanager
def _memoized_reads() -> Iterator[None]:
    """Read each ``(dataset, symbol or series, end)`` once per process; same calls, no repeats."""
    real_bars, real_exogenous = panel_module.load_bars, panel_module.load_exogenous

    def bars(settings: Settings, symbol: str, *, end: dt.date) -> pd.DataFrame:
        key = (symbol, end)
        if key not in _BARS:
            _BARS[key] = real_bars(settings, symbol, end=end)
        return _BARS[key].copy(deep=True)

    def exogenous(
        settings: Settings,
        dataset: str,
        series: Any,
        column: str,
        *,
        end: dt.date,
        report: Callable[[str], None] | None = None,
    ) -> pd.DataFrame | None:
        key = (dataset, tuple(series), column, end)
        if key not in _EXOGENOUS:
            _EXOGENOUS[key] = real_exogenous(settings, dataset, series, column, end=end)
        cached = _EXOGENOUS[key]
        return None if cached is None else cached.copy(deep=True)

    with (
        mock.patch.object(panel_module, "load_bars", bars),
        mock.patch.object(panel_module, "load_exogenous", exogenous),
    ):
        yield


@functools.cache
def _loaded(symbol: str, horizon: int, end: dt.date) -> tuple[pd.DataFrame, pd.DataFrame]:
    """``load_for`` as the harness calls it, with ``dev_end`` set to ``end`` (never later)."""
    real = real_panel.settings()
    assert end <= real.splits.dev_end, f"{end} is later than the real dev_end {real.splits.dev_end}"
    settings = dataclasses.replace(real, splits=dataclasses.replace(real.splits, dev_end=end))
    assert settings.splits.dev_end == end
    try:
        with _memoized_reads():
            return wf.load_for(settings, symbol, horizon)
    except DatasetNotFound:
        pytest.fail(f"the store holds no data for {symbol} h{horizon} at {end}")


def _loaded_copy(symbol: str, horizon: int, end: dt.date) -> tuple[pd.DataFrame, pd.DataFrame]:
    panel, targets = _loaded(symbol, horizon, end)
    return panel.copy(deep=True), targets.copy(deep=True)


@functools.cache
def _bars(symbol: str) -> pd.DataFrame:
    """The curated bars to the real ``dev_end``; the rules read them, not the loader under test."""
    settings = real_panel.settings()
    try:
        with _memoized_reads():
            return panel_module.load_bars(settings, symbol, end=settings.splits.dev_end)
    except DatasetNotFound:
        pytest.fail(f"curated holds no bars for {symbol}")


def _cutoffs(symbol: str) -> dict[str, list[dt.date]]:
    settings = real_panel.settings()
    bars = _bars(symbol)
    days = [pd.Timestamp(value).date() for value in bars["as_of"]]
    values = pd.Series(bars["close"].to_numpy(dtype=float), index=days)
    return choose(
        values,
        calendar=get_calendar(settings),
        last=settings.splits.dev_end,
        moves=LARGEST_MOVES,
        stride=STRIDE,
    )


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


def _view_at(
    panel: pd.DataFrame, targets: pd.DataFrame, symbol: str, horizon: int, origin: dt.date
) -> TrainingView | None:
    """The one view ``evaluate`` hands the spy at ``origin``, or ``None`` if it is not evaluated.

    Asserts the spy captured exactly one view when the origin was evaluated and none when it was
    skipped, so a count that drifted from the evaluation cannot pass quietly.
    """
    spy = Spy()
    evaluation = wf.evaluate(
        panel,
        targets,
        [origin],
        symbol=symbol,
        horizon=horizon,
        calendar=get_calendar(real_panel.settings()),
        minimum_training=MINIMUM_TRAINING,
        cohort=alone(spy),
    )
    if evaluation.skipped:
        assert not spy.views, f"{symbol} h{horizon} {origin}: skipped, yet the spy saw a view"
        return None
    assert len(spy.views) == 1, (
        f"{symbol} h{horizon} {origin}: the spy captured {len(spy.views)} views, expected 1"
    )
    assert spy.views[0].origin == origin
    return spy.views[0]


def _toy_view() -> TrainingView:
    toy = make_toy(1)
    spy = Spy()
    run_cohort(toy, alone(spy))
    assert spy.views, "the synthetic run produced no view to doctor"
    return spy.views[-1]


def test_the_comparison_names_each_field_it_is_meant_to_see() -> None:
    """Every field the property compares can fail it, including a value under an unchanged index."""
    view = _toy_view()
    assert view_difference(view, view) is None

    returns = view.returns.copy()
    returns.iloc[-1] = returns.iloc[-1] + 0.5
    row = view.row.copy()
    row[row.index[-1]] = 1.0 + float(row.iloc[-1] if pd.notna(row.iloc[-1]) else 0.0)
    column = view.response
    assert pd.notna(view.training[column].iloc[-1]), "the doctored cell must hold a number"

    training = view.training.copy()
    training.loc[training.index[-1], column] = training[column].iloc[-1] + 1.0
    retyped = view.training.assign(**{column: view.training[column].astype("float32")})
    shifted = view.returns.copy()
    shifted.index = [day + dt.timedelta(days=1) for day in shifted.index]

    doctored = {
        "returns": dataclasses.replace(view, returns=returns),
        "row": dataclasses.replace(view, row=row),
        "training": dataclasses.replace(view, training=training),
        "dtype": dataclasses.replace(view, training=retyped),
        "index": dataclasses.replace(view, returns=shifted),
        "origin": dataclasses.replace(view, origin=view.origin - dt.timedelta(days=1)),
    }
    for field, other in doctored.items():
        detail = view_difference(view, other)
        assert detail is not None, f"a doctored {field} went unseen"
    assert (view_difference(view, doctored["returns"]) or "").startswith("returns: ")
    assert (view_difference(view, doctored["row"]) or "").startswith("row: ")
    assert (view_difference(view, doctored["training"]) or "").startswith("training: ")


# ---------------------------------------------------------------------------
# The property on the real store.
# ---------------------------------------------------------------------------


def _ledger_bytes() -> tuple[bytes, bytes]:
    return (
        (REPO / wf.TRIAL_LEDGER).read_bytes(),
        (REPO / COMPARISON_LEDGER).read_bytes(),
    )


@pytest.mark.parametrize("symbol", list(real_panel.settings().universe))
def test_the_views_at_t_equal_the_views_from_a_run_whose_dev_end_is_t(symbol: str) -> None:
    settings = real_panel.settings()
    dev_end = settings.splits.dev_end
    ledgers = _ledger_bytes()
    by_kind = _cutoffs(symbol)
    for kind in ("largest_moves", "strided"):
        assert by_kind[kind], f"{symbol}: no {kind} cutoff exists, so the sweep is vacuous"

    evaluated: dict[str, set[tuple[int, dt.date]]] = {"largest_moves": set(), "strided": set()}
    disagreements: list[str] = []
    for horizon in HORIZONS_UNDER_TEST:
        full_panel, full_targets = _loaded_copy(symbol, horizon, dev_end)
        for kind in evaluated:
            for origin in by_kind[kind]:
                if origin >= dev_end:
                    continue  # at dev_end both runs read the same data: a no-op
                reference = _view_at(full_panel, full_targets, symbol, horizon, origin)
                if reference is None:
                    continue  # too little history to be evaluated at all
                panel, targets = _loaded_copy(symbol, horizon, origin)
                cut = _view_at(panel, targets, symbol, horizon, origin)
                label = f"{symbol} h{horizon} origin {origin} ({kind})"
                if cut is None:
                    disagreements.append(f"{label}: evaluated with the full load, skipped at t")
                    continue
                evaluated[kind].add((horizon, origin))
                difference = view_difference(cut, reference)
                if difference is not None:
                    disagreements.append(f"{label}: {difference}")

    assert not disagreements, (
        f"{len(disagreements)} (horizon, origin) pair(s) were handed a different view by a run "
        f"that ends at t and a run that reads on to dev_end, so what a model sees at t depends "
        f"on data after t; first: {disagreements[0]}"
    )
    for kind, done in evaluated.items():
        for horizon in HORIZONS_UNDER_TEST:
            assert any(h == horizon for h, _ in done), (
                f"{symbol} h{horizon}: no {kind} origin was evaluated and compared"
            )
    assert _ledger_bytes() == ledgers, "the sweep wrote to a ledger"


def test_the_origins_include_sessions_before_a_large_move() -> None:
    """Evidence only: the trigger the plants needed is among the origins swept, not a filter.

    Counts the swept ``largest_moves`` origins whose next session's return exceeds ``BIG_MOVE``.
    The origins were chosen by ``cutoff_rules`` from the closes alone; this counts them after.
    """
    settings = real_panel.settings()
    calendar = get_calendar(settings)
    total = 0
    swept = 0
    for symbol in settings.universe:
        panel, _ = _loaded_copy(symbol, 1, settings.splits.dev_end)
        returns = wf.returns_through(panel, settings.splits.dev_end, calendar, symbol=symbol)
        for origin in _cutoffs(symbol)["largest_moves"]:
            if origin >= settings.splits.dev_end:
                continue
            swept += 1
            after = returns.get(nth_session_after(calendar, origin, 1))
            if after is not None and abs(after) > BIG_MOVE:
                total += 1
    assert swept > 0
    assert total > 0, f"none of the {swept} swept largest-move origins precedes a move > {BIG_MOVE}"
