"""``build_targets`` does not know the future is missing, and its ``as_of`` is the bars' own.

``tests/test_targets.py`` checks ``build_targets`` on short synthetic panels, which hold no
one-off closure. The December round's plant ``blind3`` replaced ``nth_session_after`` with a
``CustomBusinessDay`` over the calendar's *regular* holidays, so a target whose window spans one
of the two one-off closures in the dev window (2018-12-05, 2025-01-09) got an ``as_of`` one
session too early. Horizon 1 is unaffected, and the whole suite passed it: the trigger was absent
from every fixture, and the truncation suite starts at the loaded panel, before targets exist.

**Two properties, both on the live build** (``build_targets`` as ``volab.features.__main__`` calls
it, on the panel ``_target_panel`` derives from the real curated bars at ``dev_end``; nothing is
read past ``dev_end``, ``allow_holdout`` is never set, nothing is written):

1. *Truncation.* For each universe symbol and each horizon in ``HORIZONS``, ``build_targets`` on
   the returns panel cut to sessions ``<= t`` equals the rows of the full build whose
   ``as_of <= t``, every column, dtypes and canonical bytes (``first_difference``), except the
   value column, which is compared within ``REL_TOL`` (see ``_difference``: a rolling sum's
   rounding depends on the rows before it). A target stamped knowable at ``t`` whose window
   actually needs a later bar cannot survive this.
2. *Recount from bars.* Each target's ``as_of`` is the date of the h-th bar after its base
   session, by position in the sorted bars, not from the calendar; and its value is the sum of
   the squares of those h bars' returns. A base has a target exactly when the returns of its next
   h bars are all present (a session without a bar leaves a NaN return on the session after it,
   so a window across a hole is incomplete). The set of base sessions is compared both ways.

The value is compared with relative tolerance 1e-9 (``REL_TOL``, absolute tolerance 0).
``forward_rv_proxy`` rolls over the *reversed* series, so a value's rounding depends on the rows
AFTER its base. Measured on the three symbols' real returns: against ``math.fsum`` the rolling sum
is off by up to 6.8e-13 relative, and a build on a panel with its last rows cut differs from the
full build by up to 1.1e-12 relative over the swept cutoffs (dropping the first 50 rows
changed no value; dropping the last 50 changed between 1 and 130 of 2262 values by horizon).
1e-9 absorbs that. A one-session slip
changes a window sum by at least 1e-6 relative on most rows for h >= 2 (minimum 7e-9 for QQQ h22),
but not on every row (IWM h5 has one row at 0, h1 has two or three rows per symbol below 1e-9), so
the slip is caught because it fails on most rows, not on each one.

``_target_panel`` is inside both properties. The truncation test cuts the *bars* and derives the
returns again, so a return that reads a later close is caught. The recount derives each return
itself, ``log(close_i / close_{i-1})``, NaN where bar i-1 is not the session immediately before
bar i (adjacency by calendar position, not ``nth_session_after``).

The cutoffs come from ``cutoff_rules`` (largest moves, around gaps, half-days, around one-off
closures, first session, stride); each kind that exists is asserted to have been swept, and
``around_closures`` and ``half_days`` must exist. A cutoff counts as swept only when the full
build has a row at or before it for some horizon, since otherwise both sides are empty and nothing
was compared. ``first_session`` is therefore not required: the series' first session precedes every
target's ``as_of``, so it is always such a no-op. ``around_gaps`` is not required either: the real
bars hold no missing session after the first row, so the hole is driven synthetically below.
"""

from __future__ import annotations

import datetime as dt
import functools
import math
import os

import numpy as np
import pandas as pd
import pytest
import real_panel
from cutoff_rules import KINDS, TALLY, choose

from volab.errors import DatasetNotFound
from volab.features.__main__ import _target_panel
from volab.features.targets import HORIZONS, build_targets, target_column
from volab.identity import first_difference
from volab.panel import load_bars
from volab.sessions import get_calendar, sessions_between

LARGEST_MOVES = 6
STRIDE = 20
# Opt-in sweep of every session in the dev window; ``tools/sweep_truncation.py --stage targets``.
EXHAUSTIVE_ENV = "VOLAB_TARGETS_EXHAUSTIVE"
REL_TOL = 1e-9
INGESTED = dt.datetime(2025, 1, 1, tzinfo=dt.UTC)

# The two one-off closures the calendar knows inside the dev window.
CLOSURES = (dt.date(2018, 12, 5), dt.date(2025, 1, 9))


@functools.cache
def _bars(symbol: str) -> pd.DataFrame:
    """The symbol's curated bars to ``dev_end`` through the policed, bounded reader; cached.

    Called from test bodies only, so the first read happens while the holdout police are armed.
    """
    settings = real_panel.settings()
    try:
        return load_bars(settings, symbol, end=settings.splits.dev_end)
    except DatasetNotFound:
        pytest.fail(f"curated holds no bars for {symbol}")


@functools.cache
def _returns(symbol: str) -> pd.DataFrame:
    """The returns panel the real build hands ``build_targets``."""
    settings = real_panel.settings()
    bars = _bars(symbol)
    assert len(bars) > 0, f"{symbol} has no bars"
    return _target_panel(bars, settings)


@functools.cache
def _full(symbol: str, horizon: int) -> pd.DataFrame:
    calendar = get_calendar(real_panel.settings())
    return build_targets(_returns(symbol), horizon=horizon, calendar=calendar)


def _days(frame: pd.DataFrame, column: str) -> list[dt.date]:
    return [pd.Timestamp(value).date() for value in frame[column]]


def _cutoffs(symbol: str) -> dict[str, list[dt.date]]:
    settings = real_panel.settings()
    bars = _bars(symbol)
    values = pd.Series(bars["close"].to_numpy(dtype=float), index=_days(bars, "as_of"))
    return choose(
        values,
        calendar=get_calendar(settings),
        last=settings.splits.dev_end,
        moves=LARGEST_MOVES,
        stride=STRIDE,
        exhaustive=bool(os.environ.get(EXHAUSTIVE_ENV)),
    )


def _cut(frame: pd.DataFrame, day: dt.date) -> pd.DataFrame:
    keep = [d <= day for d in _days(frame, "as_of")]
    return frame[keep].reset_index(drop=True)


def _difference(actual: pd.DataFrame, expected: pd.DataFrame, horizon: int) -> str | None:
    """Every column exact (``first_difference``) except the value, which is within ``REL_TOL``.

    The value comes from a rolling sum over the reversed series, so its rounding depends on the
    rows after the base and a build on a shorter panel is not bit-for-bit the same on the same
    window (see the module docstring for the measured size), with ``as_of``, ``ts`` and the rest
    identical.
    """
    name = target_column(horizon)
    others = first_difference(actual.drop(columns=name), expected.drop(columns=name))
    if others is not None:
        return others
    if actual[name].dtype != expected[name].dtype:
        return f"{name}: dtype {actual[name].dtype} vs {expected[name].dtype}"
    close = np.isclose(actual[name], expected[name], rtol=REL_TOL, atol=0.0, equal_nan=True)
    if not close.all():
        position = int(np.argmin(close))
        one, two = actual[name].iloc[position], expected[name].iloc[position]
        return f"{name} row {position}: {one!r} vs {two!r}"
    return None


def _restricted(targets: pd.DataFrame, day: dt.date) -> pd.DataFrame:
    keep = [d <= day for d in _days(targets, "as_of")]
    return targets[keep].reset_index(drop=True)


@pytest.mark.parametrize("symbol", list(real_panel.settings().universe))
def test_build_targets_at_t_equals_the_full_build_up_to_t(symbol: str) -> None:
    settings = real_panel.settings()
    calendar = get_calendar(settings)
    bars = _bars(symbol)
    by_kind = _cutoffs(symbol)
    for kind in ("around_closures", "half_days", "strided", "largest_moves"):
        assert by_kind[kind], f"{symbol}: no {kind} cutoff exists, so the sweep is vacuous"

    swept: dict[str, set[dt.date]] = {kind: set() for kind in KINDS}
    disagreements: list[str] = []
    pairs = 0
    for kind, days in by_kind.items():
        for day in days:
            cut = _target_panel(_cut(bars, day), settings)
            compared = False
            for horizon in HORIZONS:
                actual = build_targets(cut, horizon=horizon, calendar=calendar)
                expected = _restricted(_full(symbol, horizon), day)
                if actual.empty and expected.empty:
                    continue
                compared = True
                pairs += 1
                difference = _difference(actual, expected, horizon)
                if difference is not None:
                    disagreements.append(f"{symbol} h{horizon} {kind} {day}: {difference}")
            if compared:
                swept[kind].add(day)

    TALLY.append((f"targets {symbol} (cutoff, horizon) pairs", pairs, disagreements))
    assert not disagreements, (
        f"build_targets at t differs from the full build up to t at {len(disagreements)} "
        f"(cutoff, horizon) pair(s), so a target stamped as known by t depends on bars after t; "
        f"first: {disagreements[0]}"
    )
    for kind in KINDS:
        if kind not in ("first_session", "around_gaps"):
            assert swept[kind], f"{symbol}: no {kind} cutoff was compared against a non-empty build"
    for kind in ("around_closures", "half_days"):
        assert swept[kind] == set(by_kind[kind]), f"{symbol}: {kind} cutoffs went unswept"


def _recount(bars: pd.DataFrame, horizon: int) -> dict[dt.date, tuple[dt.date, float]]:
    """``{base day: (as_of, value)}`` from the bars alone, by position in the sorted frame.

    Each return is derived here: ``log(close_i / close_{i-1})``, NaN for the first bar and for any
    bar whose predecessor is not the session immediately before it on the calendar.
    """
    order = bars.sort_values("as_of").reset_index(drop=True)
    days = _days(order, "as_of")
    closes = order["close"].to_numpy(dtype="float64")
    calendar = get_calendar(real_panel.settings())
    place = {d: k for k, d in enumerate(sessions_between(calendar, days[0], days[-1]))}
    squares = [math.nan] * len(days)
    for i in range(1, len(days)):
        if place[days[i]] - place[days[i - 1]] == 1:
            squares[i] = math.log(closes[i] / closes[i - 1]) ** 2
    expected: dict[dt.date, tuple[dt.date, float]] = {}
    for position in range(len(days) - horizon):
        window = squares[position + 1 : position + 1 + horizon]
        if any(math.isnan(v) for v in window):
            continue
        expected[days[position]] = (days[position + horizon], math.fsum(window))
    return expected


def _check_recount(full: pd.DataFrame, bars: pd.DataFrame, horizon: int, label: str) -> None:
    expected = _recount(bars, horizon)
    name = target_column(horizon)
    got = {
        base: (as_of, value)
        for base, as_of, value in zip(
            _days(full, "ts"), _days(full, "as_of"), full[name], strict=True
        )
    }
    assert len(got) == len(full), f"{label}: two target rows share a base session"
    assert set(got) == set(expected), (
        f"{label}: the build and the recount disagree on which sessions have a "
        f"target; build-only {sorted(set(got) - set(expected))[:3]}, "
        f"recount-only {sorted(set(expected) - set(got))[:3]}"
    )
    wrong_day = [(b, got[b][0], expected[b][0]) for b in got if got[b][0] != expected[b][0]]
    assert not wrong_day, (
        f"{label}: {len(wrong_day)} target(s) carry an as_of that is not the "
        f"h-th bar after their base session; first (base, built, recounted): {wrong_day[0]}"
    )
    wrong_value = [b for b in got if got[b][1] != pytest.approx(expected[b][1], rel=REL_TOL, abs=0)]
    assert not wrong_value, (
        f"{label}: {len(wrong_value)} target value(s) differ from the sum of the "
        f"squared returns of their h bars; first base {wrong_value[0]}"
    )


@pytest.mark.parametrize("horizon", HORIZONS)
@pytest.mark.parametrize("symbol", list(real_panel.settings().universe))
def test_each_target_is_the_next_h_bars_counted_from_the_bars(symbol: str, horizon: int) -> None:
    full = _full(symbol, horizon)
    assert len(full) > 0, f"{symbol} h{horizon}: no targets were built"
    _check_recount(full, _bars(symbol), horizon, f"{symbol} h{horizon}")


@pytest.mark.parametrize("symbol", list(real_panel.settings().universe))
def test_the_live_sweep_reaches_a_target_that_spans_each_closure(symbol: str) -> None:
    """Anti-vacuity: for every horizon above 1 the recount sees a target straddling each closure."""
    calendar = get_calendar(real_panel.settings())
    adhoc = {stamp.date() for stamp in calendar.adhoc_holidays}
    assert set(CLOSURES) <= adhoc, "the calendar no longer lists the closures this test names"
    for closure in CLOSURES:
        for horizon in HORIZONS[1:]:
            full = _full(symbol, horizon)
            spanned = sum(
                1
                for b, a in zip(_days(full, "ts"), _days(full, "as_of"), strict=True)
                if b < closure < a
            )
            assert spanned > 0, f"no {symbol} h{horizon} target straddles {closure}"


def _synthetic_bars(days: list[dt.date], skip: frozenset[dt.date] = frozenset()) -> pd.DataFrame:
    """Bars-shaped frame with the columns ``_target_panel`` reads; ``skip`` days have no bar."""
    kept = [d for d in days if d not in skip]
    return pd.DataFrame(
        {
            "symbol": ["SPY"] * len(kept),
            "ts": pd.to_datetime([dt.datetime(d.year, d.month, d.day) for d in kept]).tz_localize(
                "UTC"
            ),
            "as_of": kept,
            "ingested_at": pd.to_datetime([INGESTED] * len(kept)),
            "close": [100.0 * math.exp(0.01 * ((k * 7) % 11 - 5)) for k in range(len(kept))],
        }
    )


def _window(closure: dt.date) -> list[dt.date]:
    calendar = get_calendar(real_panel.settings())
    days = sessions_between(calendar, closure - dt.timedelta(days=20), closure + dt.timedelta(30))
    assert closure not in days
    return days


@pytest.mark.parametrize("closure", CLOSURES)
@pytest.mark.parametrize("horizon", (2, 5))
def test_a_target_spanning_a_one_off_closure_lands_on_the_bar_after_it(
    closure: dt.date, horizon: int
) -> None:
    """The trigger without the store: synthetic bars on the real calendar around a closure.

    The closure is in the calendar's ``adhoc_holidays`` and has no row. A base session just before
    it with ``horizon`` >= 2 must get the ``as_of`` of the ``horizon``-th bar after it, which is a
    session later than counting the closure as a business day would give.
    """
    settings = real_panel.settings()
    days = _window(closure)
    bars = _synthetic_bars(days)
    out = build_targets(
        _target_panel(bars, settings), horizon=horizon, calendar=get_calendar(settings)
    )
    before = [d for d in days if d < closure][-1]
    row = out[[d == before for d in _days(out, "ts")]]
    assert len(row) == 1
    assert _days(row, "as_of") == [days[days.index(before) + horizon]]
    _check_recount(out, bars, horizon, f"synthetic {closure} h{horizon}")


def test_a_missing_bar_next_to_a_closure_omits_the_windows_across_it() -> None:
    """A hole made in the bars, driven through ``_target_panel`` itself, omits windows across it."""
    settings = real_panel.settings()
    closure = CLOSURES[1]
    days = _window(closure)
    hole = [d for d in days if d > closure][1]
    bars = _synthetic_bars(days, frozenset({hole}))
    full = _synthetic_bars(days)
    horizon = 3
    out = build_targets(
        _target_panel(bars, settings), horizon=horizon, calendar=get_calendar(settings)
    )
    _check_recount(out, bars, horizon, "synthetic hole")
    whole = build_targets(
        _target_panel(full, settings), horizon=horizon, calendar=get_calendar(settings)
    )
    assert len(whole) > len(out), "the hole omitted no target, so the test is vacuous"
    assert not any(b < hole < a for b, a in zip(_days(out, "ts"), _days(out, "as_of"), strict=True))
