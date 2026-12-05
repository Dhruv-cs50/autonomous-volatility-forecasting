"""Curation does not know the future is missing: ``curate_*(end=t)`` equals the ``dev_end`` run.

``tests/test_truncation_equivalence.py`` starts its truncation at the *loaded panel*, so a stage
that reads or writes ``as_of`` earlier than that is out of its reach. The December round's plant
``blind1`` sat in curation: it replaced an isolated spike in a VIX-family close with the midpoint
of its neighbours, reading the **next** close, and the whole suite passed it because every
existing check truncates data that curation had already finished with.

**The property.** For every curate function and every series the settings name, the frame a call
with ``end = t`` would write equals, row for row and byte for byte on every column, the frame the
``end = dev_end`` call would write, restricted to rows with ``as_of <= t``.

**How it is checked without writing anything.** ``_write_partitions`` is replaced with a fake that
captures the frame it is handed, so no scratch store is needed and nothing reaches disk. Raw is
read **once per series, at ``dev_end``**, through the policed, bounded ``load_panel`` with the
repository's real settings; the curators are then served from that frame filtered to
``as_of <= t``. That serving is itself checked against the real ``load_panel(end=t)`` in
``test_the_served_raw_is_what_the_store_would_have_handed_over``. Raw on disk holds rows past
``dev_end``; no read here goes there, and ``allow_holdout`` is never set.

**Which cutoffs.** ``cutoff_rules`` chooses them from the data and the calendar: the largest
day-over-day changes, the sessions around a missing observation, half-days, the sessions around a
one-off closure, each series' first session, and a stride. Every sweep asserts that each kind that
applies contributed a cutoff it actually compared. Sweeping *every* session is the opt-in
``EXHAUSTIVE_ENV`` mode. Measured per series with pytest durations (VOLAB_CURATE_EXHAUSTIVE=1):
VIX1D 6.5 s, DGS10 29.5 s, VIX 36.8 s, SPY 50.0 s; the total over all ten series is an
**estimate** of about 6 minutes, not a measurement. That is far over any per-commit budget, so the
per-commit tier is the awkward cutoffs plus a stride.
"""

from __future__ import annotations

import datetime as dt
import functools
import os
from collections.abc import Callable

import pandas as pd
import pytest
import real_panel
from cutoff_rules import KINDS, choose

import volab.ingest.curate as curate_module
from volab.config import Settings
from volab.errors import DatasetNotFound
from volab.identity import first_difference
from volab.ingest.curate import curate_bars, curate_fred, curate_vix
from volab.ingest.fred import DEFAULT_LAG_SESSIONS, FRED_LAG_SESSIONS
from volab.panel import FRED_SERIES_NAMES, VIX_SERIES
from volab.paths import Tier
from volab.sessions import get_calendar, nth_session_after, sessions_between
from volab.store import load_panel

# Opt-in sweep of every session in the dev window, in the manner of ``VOLAB_PIT_EXHAUSTIVE``.
EXHAUSTIVE_ENV = "VOLAB_CURATE_EXHAUSTIVE"

# Per-commit tier: how many of each series' largest moves, and how many strided cutoffs.
LARGEST_MOVES = 10
STRIDE = 25

Curator = Callable[..., int]


def _plan(settings: Settings) -> list[tuple[str, Curator, str, str]]:
    """``(series, curate function, raw dataset, value column)`` for each configured series."""
    plan: list[tuple[str, Curator, str, str]] = [
        (name, curate_bars, "nasdaq_bars", "close") for name in settings.universe
    ]
    for name in settings.exogenous:
        if name in VIX_SERIES:
            plan.append((name, curate_vix, "cboe_vix", "close"))
        elif name in FRED_SERIES_NAMES:
            plan.append((name, curate_fred, "fred", "value"))
        else:
            raise AssertionError(f"exogenous series {name} has no curate function in this test")
    return plan


_SETTINGS = real_panel.settings()
SERIES = [item[0] for item in _plan(_SETTINGS)]


@functools.cache
def _raw(dataset: str, symbol: str) -> pd.DataFrame | None:
    """Raw for one series to ``dev_end``, read once; ``None`` where the vendor serves none.

    Called from test bodies only, so the first read happens while the holdout police are armed.
    """
    settings = real_panel.settings()
    try:
        return load_panel(
            dataset,
            symbols=[symbol],
            end=settings.splits.dev_end,
            tier=Tier.RAW,
            settings=settings,
        )
    except DatasetNotFound:
        return None


def vintage_violations(
    frame: pd.DataFrame, *, dataset: str, symbol: str, settings: Settings
) -> list[str]:
    """Rows whose ``as_of`` is not the one their first publication would have carried.

    ``load_panel`` keeps the latest vintage per ``(symbol, ts)``, so a duplicate check on its
    output cannot fail. What can fail is the row itself: a revision filed under a later ``as_of``
    survives ``keep="last"`` and carries an ``as_of`` that disagrees with the observation. Bars,
    VIX and dividends are stamped with the session of their own ``ts`` (New York date); FRED is
    stamped the fetcher's lag in sessions after the observation date. A frame with none of these
    violations has one vintage per key, so slicing it by ``as_of`` is the store's own answer.
    """
    if dataset == "fred":
        lag = FRED_LAG_SESSIONS.get(symbol, DEFAULT_LAG_SESSIONS)
        calendar = get_calendar(settings)
        expected = [nth_session_after(calendar, stamp.date(), lag) for stamp in frame["ts"]]
    else:
        expected = list(frame["ts"].dt.tz_convert("America/New_York").dt.date)
    actual = list(frame["as_of"].dt.date)
    return [
        f"{dataset}/{symbol} ts {ts}: as_of {got} but its first publication is {want}"
        for ts, got, want in zip(frame["ts"], actual, expected, strict=True)
        if got != want
    ]


class _Served:
    """Stands in for ``load_panel`` inside ``volab.ingest.curate``, answering from memory."""

    def __call__(
        self,
        dataset: str,
        *,
        end: dt.date,
        symbols: list[str],
        tier: Tier,
        allow_holdout: bool = False,
        settings: Settings,
    ) -> pd.DataFrame:
        assert tier is Tier.RAW and not allow_holdout, "curation reads raw, bounded"
        assert end <= settings.splits.dev_end, f"curation asked for {end}, past dev_end"
        (symbol,) = symbols
        whole = _raw(dataset, symbol)
        if whole is None:
            raise DatasetNotFound(f"no files match raw/{dataset} for {symbol}")
        window = whole[whole["as_of"] <= pd.Timestamp(end)].reset_index(drop=True)
        if window.empty:
            raise DatasetNotFound(f"no rows in raw/{dataset} have an as_of up to {end}")
        return window


@pytest.fixture
def served(monkeypatch: pytest.MonkeyPatch) -> list[pd.DataFrame]:
    """Serve raw from memory and capture what each curate call would have written."""
    captured: list[pd.DataFrame] = []

    def capture(frame: pd.DataFrame, *, dataset: str, symbol: str, settings: Settings) -> int:
        captured.append(frame.copy())
        return frame["as_of"].nunique()

    monkeypatch.setattr(curate_module, "load_panel", _Served())
    monkeypatch.setattr(curate_module, "_write_partitions", capture)
    return captured


def _written(
    curate: Curator, series: str, end: dt.date, captured: list[pd.DataFrame]
) -> pd.DataFrame | None:
    """What ``curate(series, end=end)`` would write, or ``None`` if it finds nothing to curate."""
    captured.clear()
    try:
        curate(series, end=end, settings=real_panel.settings())
    except DatasetNotFound:
        return None
    assert len(captured) == 1, "a curate call writes exactly once"
    return captured[0].reset_index(drop=True)


def _raw_values(frame: pd.DataFrame, column: str) -> pd.Series:
    """The series' raw numbers by date, parsed here and not by the code under test."""
    parsed = pd.to_numeric(
        frame[column].astype(str).str.replace(",", "", regex=False), errors="coerce"
    )
    return pd.Series(parsed.to_numpy(), index=list(frame["as_of"].dt.date)).dropna()


def _cutoffs(
    series: str, dataset: str, column: str, settings: Settings
) -> dict[str, list[dt.date]]:
    frame = _raw(dataset, series)
    if frame is None:
        pytest.skip(f"raw holds no {dataset}/{series} to sweep")
    values = _raw_values(frame, column)
    chosen = choose(
        values,
        calendar=get_calendar(settings),
        last=settings.splits.dev_end,
        moves=LARGEST_MOVES,
        stride=STRIDE,
    )
    if os.environ.get(EXHAUSTIVE_ENV):
        every = sessions_between(get_calendar(settings), min(values.index), settings.splits.dev_end)
        chosen["strided"] = every
    return chosen


@pytest.mark.parametrize("series", SERIES)
def test_curation_at_t_equals_curation_at_dev_end_up_to_t(
    series: str, served: list[pd.DataFrame]
) -> None:
    settings = real_panel.settings()
    _, curate, dataset, column = next(item for item in _plan(settings) if item[0] == series)
    by_kind = _cutoffs(series, dataset, column, settings)
    full = _written(curate, series, settings.splits.dev_end, served)
    assert full is not None and len(full) > 0, f"{series} curates to nothing at dev_end"
    raw = _raw(dataset, series)
    assert raw is not None
    violations = vintage_violations(raw, dataset=dataset, symbol=series, settings=settings)
    assert not violations, (
        f"raw carries a later-vintage row, so a slice is no longer the store's own answer; "
        f"first of {len(violations)}: {violations[0]}"
    )
    full_days = pd.Series(full["as_of"])

    compared: dict[str, int] = {kind: 0 for kind in KINDS}
    disagreements: list[str] = []
    for kind, days in by_kind.items():
        for day in days:
            expected = full[(full_days <= day).to_numpy()].reset_index(drop=True)
            actual = _written(curate, series, day, served)
            if actual is None:
                assert expected.empty, f"{series} at {day}: curation found nothing but rows exist"
                pytest.fail(f"{series} {kind} cutoff {day} curates to nothing on both sides")
            difference = first_difference(actual, expected)
            if difference is not None:
                disagreements.append(f"{series} {kind} {day}: {difference}")
            compared[kind] += 1

    assert not disagreements, (
        f"curation at t differs from curation at dev_end up to t in {len(disagreements)} "
        f"cutoff(s), which means a curated row depends on data after its own cutoff; first: "
        f"{disagreements[0]}"
    )
    # Anti-vacuity: a kind the rules supplied must have been compared, not merely listed. Only
    # ``around_gaps`` may be empty for a series (its data may have no hole); the other kinds exist
    # for every series, so an empty one means the rule stopped finding anything.
    for kind in KINDS:
        if by_kind[kind]:
            assert compared[kind] == len(by_kind[kind]), f"{series}: {kind} cutoffs went unswept"
        else:
            assert kind == "around_gaps", (
                f"{series}: no {kind} cutoff exists, so the sweep is vacuous"
            )


def test_some_series_has_a_missing_observation_to_sweep_around(served: list[pd.DataFrame]) -> None:
    """The gap rule is allowed to find nothing for one series, but not for all of them."""
    settings = real_panel.settings()
    found = {
        series: len(_cutoffs(series, dataset, column, settings)["around_gaps"])
        for series, _, dataset, column in _plan(settings)
    }
    assert any(found.values()), f"no series carries a missing observation: {found}"


def test_the_served_raw_is_what_the_store_would_have_handed_over(
    served: list[pd.DataFrame],
) -> None:
    """The in-memory slice stands in for a bounded store read, so it carries a witness.

    Mirrors ``test_the_truncated_panel_is_what_the_store_would_have_handed_over``: a slice of a
    ``dev_end`` read equals ``load_panel(end=t)`` only while no key carries several vintages.
    ``vintage_violations`` is what notices revisions; this compares the two reads directly at
    cutoffs before ``dev_end`` (never at it, where the filter removes nothing): each series' first
    session, its two largest moves by size, and its two latest strided cutoffs short of
    ``dev_end``. Dividends are swept at the union of those cutoffs. Every read is at or before
    ``dev_end``.
    """
    settings = real_panel.settings()
    dev_end = settings.splits.dev_end
    fake = _Served()
    all_picked: set[dt.date] = set()
    for series, _, dataset, column in _plan(settings):
        cutoffs = _cutoffs(series, dataset, column, settings)
        raw = _raw(dataset, series)
        assert raw is not None
        biggest = _raw_values(raw, column).sort_index().diff().abs().nlargest(2).index
        picked = {
            cutoffs["first_session"][0],
            *biggest,
            *[d for d in cutoffs["strided"] if d < dev_end][-2:],
        }
        picked = {d for d in picked if d < dev_end}
        assert picked, f"{series}: no cutoff before dev_end to compare at"
        all_picked |= picked
        for day in sorted(picked):
            direct = load_panel(
                dataset, symbols=[series], end=day, tier=Tier.RAW, settings=settings
            )
            slice_ = fake(dataset, symbols=[series], end=day, tier=Tier.RAW, settings=settings)
            assert first_difference(slice_, direct) is None, (
                f"{dataset}/{series} at {day}: the served slice is not the store's own answer"
            )
    compared = 0
    for symbol in settings.universe:
        for day in sorted(all_picked):
            keys = {"symbols": [symbol], "end": day, "tier": Tier.RAW, "settings": settings}
            try:
                direct = load_panel("nasdaq_dividends", **keys)
            except DatasetNotFound:
                with pytest.raises(DatasetNotFound):
                    fake("nasdaq_dividends", **keys)
                continue
            assert first_difference(fake("nasdaq_dividends", **keys), direct) is None, (
                f"nasdaq_dividends/{symbol} at {day}: the served slice is not the store's answer"
            )
            compared += 1
    assert compared, "no dividend cutoff was compared, so the dividends serving is unchecked"


def test_the_vintage_guard_fails_on_a_later_vintage_row() -> None:
    """The guard must be able to fail: a revision under a later ``as_of`` is reported."""
    settings = real_panel.settings()
    for dataset, symbol, as_of in [
        ("nasdaq_bars", "SPY", ["2024-03-05", "2024-03-06"]),
        ("fred", "DGS10", ["2024-03-05", "2024-03-07"]),
    ]:
        stamps = ["2024-03-04", "2024-03-05"]
        if dataset == "fred":
            ts = pd.to_datetime(stamps).tz_localize("UTC")
            clean = ["2024-03-05", "2024-03-06"]
        else:
            ts = pd.to_datetime([s + " 21:00" for s in stamps]).tz_localize("UTC")
            clean = stamps
        frame = pd.DataFrame({"ts": ts, "as_of": pd.to_datetime(as_of)})
        good = pd.DataFrame({"ts": ts, "as_of": pd.to_datetime(clean)})
        assert not vintage_violations(good, dataset=dataset, symbol=symbol, settings=settings)
        assert vintage_violations(frame, dataset=dataset, symbol=symbol, settings=settings)
