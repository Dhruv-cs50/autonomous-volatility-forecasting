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

The value is compared with relative tolerance 1e-9: ``forward_rv_proxy`` sums with a rolling
window, ``math.fsum`` here, and the two differ by a few units of 1e-16 relative, while a
one-session slip changes a sum of squared returns by a whole squared return (order 1e-5 relative
to the sum or more).

The cutoffs come from ``cutoff_rules`` (largest moves, around gaps, half-days, around one-off
closures, first session, stride); each kind that exists is asserted to have been swept, and
``around_closures`` and ``half_days`` must exist.
"""

from __future__ import annotations

import datetime as dt
import functools
import math

import exchange_calendars as xcals
import numpy as np
import pandas as pd
import pytest
import real_panel
from cutoff_rules import KINDS, choose

from volab.errors import DatasetNotFound
from volab.features.__main__ import _target_panel
from volab.features.targets import HORIZONS, RETURN_COLUMN, build_targets, target_column
from volab.identity import first_difference
from volab.panel import load_bars
from volab.sessions import get_calendar, sessions_between

LARGEST_MOVES = 6
STRIDE = 20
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
    )


def _cut(panel: pd.DataFrame, day: dt.date) -> pd.DataFrame:
    keep = [d <= day for d in _days(panel, "as_of")]
    return panel[keep].reset_index(drop=True)


def _difference(actual: pd.DataFrame, expected: pd.DataFrame, horizon: int) -> str | None:
    """Every column exact (``first_difference``) except the value, which is within ``REL_TOL``.

    The value comes from a rolling sum whose rounding depends on the rows before it, so a build
    on a shorter panel is not bit-for-bit the same on the same window: measured differences of
    about 1e-13 relative, with ``as_of``, ``ts`` and the rest identical.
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
    returns = _returns(symbol)
    by_kind = _cutoffs(symbol)
    for kind in ("around_closures", "half_days", "first_session", "strided", "largest_moves"):
        assert by_kind[kind], f"{symbol}: no {kind} cutoff exists, so the sweep is vacuous"

    swept: dict[str, set[dt.date]] = {kind: set() for kind in KINDS}
    disagreements: list[str] = []
    for kind, days in by_kind.items():
        for day in days:
            cut = _cut(returns, day)
            for horizon in HORIZONS:
                actual = build_targets(cut, horizon=horizon, calendar=calendar)
                expected = _restricted(_full(symbol, horizon), day)
                if actual.empty and expected.empty:
                    continue
                difference = _difference(actual, expected, horizon)
                if difference is not None:
                    disagreements.append(f"{symbol} h{horizon} {kind} {day}: {difference}")
            swept[kind].add(day)

    assert not disagreements, (
        f"build_targets at t differs from the full build up to t at {len(disagreements)} "
        f"(cutoff, horizon) pair(s), so a target stamped as known by t depends on bars after t; "
        f"first: {disagreements[0]}"
    )
    for kind, days in by_kind.items():
        assert swept[kind] == set(days), f"{symbol}: {kind} cutoffs went unswept"


def _recount(
    bars: pd.DataFrame, returns: pd.DataFrame, horizon: int
) -> dict[dt.date, tuple[dt.date, float]]:
    """``{base day: (as_of, value)}`` from the bars alone, by position in the sorted frame."""
    order = bars.sort_values("as_of").reset_index(drop=True)
    days = _days(order, "as_of")
    by_day = dict(zip(_days(returns, "as_of"), returns[RETURN_COLUMN], strict=True))
    squares = [by_day[d] ** 2 for d in days]
    expected: dict[dt.date, tuple[dt.date, float]] = {}
    for position in range(len(days) - horizon):
        window = squares[position + 1 : position + 1 + horizon]
        if any(math.isnan(v) for v in window):
            continue
        expected[days[position]] = (days[position + horizon], math.fsum(window))
    return expected


@pytest.mark.parametrize("horizon", HORIZONS)
@pytest.mark.parametrize("symbol", list(real_panel.settings().universe))
def test_each_target_is_the_next_h_bars_counted_from_the_bars(symbol: str, horizon: int) -> None:
    full = _full(symbol, horizon)
    assert len(full) > 0, f"{symbol} h{horizon}: no targets were built"
    expected = _recount(_bars(symbol), _returns(symbol), horizon)
    name = target_column(horizon)
    got = {
        base: (as_of, value)
        for base, as_of, value in zip(
            _days(full, "ts"), _days(full, "as_of"), full[name], strict=True
        )
    }
    assert set(got) == set(expected), (
        f"{symbol} h{horizon}: the build and the recount disagree on which sessions have a "
        f"target; build-only {sorted(set(got) - set(expected))[:3]}, "
        f"recount-only {sorted(set(expected) - set(got))[:3]}"
    )
    wrong_day = [(b, got[b][0], expected[b][0]) for b in got if got[b][0] != expected[b][0]]
    assert not wrong_day, (
        f"{symbol} h{horizon}: {len(wrong_day)} target(s) carry an as_of that is not the "
        f"h-th bar after their base session; first (base, built, recounted): {wrong_day[0]}"
    )
    wrong_value = [b for b in got if got[b][1] != pytest.approx(expected[b][1], rel=REL_TOL)]
    assert not wrong_value, (
        f"{symbol} h{horizon}: {len(wrong_value)} target value(s) differ from the sum of the "
        f"squared returns of their h bars; first base {wrong_value[0]}"
    )


def test_the_live_sweep_reaches_a_target_that_spans_each_closure() -> None:
    """Anti-vacuity: the recount checks a target whose window straddles each one-off closure."""
    calendar = get_calendar(real_panel.settings())
    adhoc = {stamp.date() for stamp in calendar.adhoc_holidays}
    assert set(CLOSURES) <= adhoc, "the calendar no longer lists the closures this test names"
    for closure in CLOSURES:
        spanned = 0
        for horizon in HORIZONS:
            full = _full("SPY", horizon)
            spanned += sum(
                1
                for b, a in zip(_days(full, "ts"), _days(full, "as_of"), strict=True)
                if b < closure < a
            )
        assert spanned > 1, f"no SPY target straddles {closure}"


def _synthetic(days: list[dt.date], skip: frozenset[dt.date] = frozenset()) -> pd.DataFrame:
    kept = [d for d in days if d not in skip]
    return pd.DataFrame(
        {
            "symbol": ["SPY"] * len(kept),
            "ts": pd.to_datetime([dt.datetime(d.year, d.month, d.day) for d in kept]).tz_localize(
                "UTC"
            ),
            "as_of": kept,
            "ingested_at": pd.to_datetime([INGESTED] * len(kept)),
            RETURN_COLUMN: [0.001 * (k % 7 + 1) for k in range(len(kept))],
        }
    )


@pytest.mark.parametrize("closure", CLOSURES)
@pytest.mark.parametrize("horizon", (2, 5))
def test_a_target_spanning_a_one_off_closure_lands_on_the_bar_after_it(
    closure: dt.date, horizon: int
) -> None:
    """The trigger without the store: a synthetic panel on the real calendar around a closure.

    The closure is in the calendar's ``adhoc_holidays`` and has no row. A base session just before
    it with ``horizon`` >= 2 must get the ``as_of`` of the ``horizon``-th bar after it, which is a
    session later than counting the closure as a business day would give.
    """
    calendar = xcals.get_calendar("XNYS")
    days = sessions_between(calendar, closure - dt.timedelta(days=20), closure + dt.timedelta(30))
    assert closure not in days
    panel = _synthetic(days)
    out = build_targets(panel, horizon=horizon, calendar=calendar)
    before = [d for d in days if d < closure][-1]
    row = out[[d == before for d in _days(out, "ts")]]
    assert len(row) == 1
    position = days.index(before)
    assert _days(row, "as_of") == [days[position + horizon]]
    for base, as_of in zip(_days(out, "ts"), _days(out, "as_of"), strict=True):
        assert as_of == days[days.index(base) + horizon], f"{base}: as_of is not {horizon} bars on"


def test_a_missing_bar_next_to_a_closure_omits_the_windows_across_it() -> None:
    """A hole inside a window omits the target; the recount's rule and the build agree."""
    calendar = xcals.get_calendar("XNYS")
    closure = CLOSURES[1]
    days = sessions_between(calendar, closure - dt.timedelta(days=20), closure + dt.timedelta(30))
    hole = [d for d in days if d > closure][1]
    panel = _synthetic(days, frozenset({hole}))
    out = build_targets(panel, horizon=3, calendar=calendar)
    returns = panel.copy()
    # The bar after the hole has no predecessor session in the panel, so its return is NaN.
    after = [d for d in days if d > hole][0]
    returns.loc[[d == after for d in _days(returns, "as_of")], RETURN_COLUMN] = float("nan")
    expected = _recount(panel, returns, 3)
    assert set(_days(out, "ts")) == set(expected)
    assert (
        all(b < hole < a for b, a in zip(_days(out, "ts"), _days(out, "as_of"), strict=True))
        is False
    )
    bar_days = _days(panel, "as_of")
    for base, as_of in zip(_days(out, "ts"), _days(out, "as_of"), strict=True):
        assert as_of == bar_days[bar_days.index(base) + 3]
