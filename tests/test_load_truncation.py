"""Loading does not know the future is missing: ``load_*(end=t)`` equals the ``dev_end`` read.

``tests/test_truncation_equivalence.py`` loads the panel once, with whatever the loader did to it
already inside, and then truncates. A stage that reads or writes ``as_of`` while *loading* is out
of its reach. The December round's plant ``blind2`` sat there: ``load_exogenous`` filled a
one-session hole in a FRED series with the midpoint of the values either side, reading the
**next** value, and the whole suite passed it because both builds being compared held the same
filled panel.

**The property.** For every exogenous series the settings name, ``load_exogenous(end = t)`` equals
the ``end = dev_end`` result restricted to rows with ``as_of <= t``. For every symbol in the
universe, ``load_curated_panel(settings, symbol, end = t)`` equals the ``end = dev_end`` result
restricted the same way. Every column is compared, with dtypes and canonical bytes
(``first_difference``).

**How it is checked cheaply.** ``volab.panel.load_panel`` is replaced with a fake that answers
from memory. Each ``(dataset, symbol, columns)`` is read once, at ``dev_end``, through the real
policed, bounded ``load_panel``, and a call for cutoff ``t`` is served that frame cut to
``as_of <= t``. Nothing is written and ``allow_holdout`` is never set. The loader's own code,
including anything it does after the read, runs for real on every call.

**What stands behind the serving.**
``test_the_served_slice_is_what_the_store_would_have_handed_over`` compares the fake with the
real ``load_panel(end=t)`` at cutoffs before ``dev_end`` for every dataset served.
``test_the_curated_tier_carries_one_vintage_per_key`` guards the premise that a slice is the
store's own answer, with a rule that can fail
(``test_the_vintage_guard_fails_on_a_later_vintage_row`` plants a violation).

**Which cutoffs.** ``cutoff_rules`` chooses them from the curated data and the calendar: the
largest day-over-day changes, the sessions around a missing observation, half-days, the sessions
around a one-off closure, each series' first session, and a stride. Rules read the real store
directly, never the loader under test, so a loader that fills a hole cannot hide the hole from
the rule that looks for it. The FRED series are the ones with holes; the anti-vacuity assertions
require ``around_gaps`` cutoffs for each of them and that each was compared.

Measured on the real store: one real bounded curated read takes 0.19 to 0.58 s, so reading at
every cutoff would cost minutes per commit. This file's run time is 45 s (measured once, whole
file, on an 8 GB machine); it is not asserted here. The panel sweep takes every kind of cutoff
from the symbol's own bars and only the hole and closure cutoffs from the exogenous series, which
are swept in full by the per-series test.
"""

from __future__ import annotations

import datetime as dt
import functools
from collections.abc import Sequence

import pandas as pd
import pytest
import real_panel
from cutoff_rules import KINDS, choose
from vintage_rules import vintage_violations

import volab.panel as panel_module
from volab.config import Settings
from volab.errors import DatasetNotFound
from volab.identity import first_difference
from volab.ingest.curate import BARS_DATASET, FRED_DATASET
from volab.panel import (
    EXOGENOUS_READS,
    KEYS,
    as_of_dates,
    load_bars,
    load_curated_panel,
    load_exogenous,
)
from volab.paths import Tier
from volab.sessions import get_calendar
from volab.store import load_panel

LARGEST_MOVES = 10
STRIDE = 25

# Dataset name as the raw tier and the vintage rule know it.
_VINTAGE_NAME = {BARS_DATASET: "nasdaq_bars", FRED_DATASET: "fred"}

# ``(dataset, series, payload column)`` for every exogenous series the settings name.
EXOGENOUS: list[tuple[str, str, str]] = [
    (dataset, name, column) for dataset, names, column in EXOGENOUS_READS for name in names
]
EXOGENOUS_IDS = [item[1] for item in EXOGENOUS]
FRED_IDS = [name for dataset, name, _ in EXOGENOUS if dataset == FRED_DATASET]


@functools.cache
def _stored(dataset: str, symbol: str, columns: tuple[str, ...]) -> pd.DataFrame | None:
    """One curated read to ``dev_end`` through the real, policed ``load_panel``; cached.

    ``None`` where the store holds nothing for the symbol. Called from test bodies only, so the
    first read happens while the holdout police are armed.
    """
    settings = real_panel.settings()
    try:
        return load_panel(
            dataset,
            end=settings.splits.dev_end,
            symbols=[symbol],
            columns=columns,
            settings=settings,
        )
    except DatasetNotFound:
        return None


class _Served:
    """Stands in for ``load_panel`` inside ``volab.panel``, answering from memory."""

    def __call__(
        self,
        dataset: str,
        *,
        end: dt.date,
        symbols: Sequence[str],
        columns: Sequence[str],
        allow_holdout: bool = False,
        settings: Settings,
        tier: Tier = Tier.CURATED,
    ) -> pd.DataFrame:
        assert tier is Tier.CURATED and not allow_holdout, "loading reads curated, bounded"
        assert end <= settings.splits.dev_end, f"the loader asked for {end}, past dev_end"
        (symbol,) = symbols
        whole = _stored(dataset, symbol, tuple(columns))
        if whole is None:
            raise DatasetNotFound(f"no files match curated/{dataset} for {symbol}")
        window = whole[whole["as_of"] <= pd.Timestamp(end)].reset_index(drop=True)
        if window.empty:
            raise DatasetNotFound(f"no rows in curated/{dataset} have an as_of up to {end}")
        return window


@pytest.fixture
def served(monkeypatch: pytest.MonkeyPatch) -> _Served:
    fake = _Served()
    monkeypatch.setattr(panel_module, "load_panel", fake)
    return fake


def _cutoffs(
    dataset: str, symbol: str, column: str, settings: Settings
) -> dict[str, list[dt.date]]:
    """Awkward and strided cutoffs for one series, from the curated data and the calendar."""
    frame = _stored(dataset, symbol, (*KEYS, column))
    if frame is None:
        pytest.skip(f"curated holds no {dataset}/{symbol} to sweep")
    values = pd.Series(frame[column].to_numpy(dtype=float), index=list(as_of_dates(frame)))
    values = values[~values.index.duplicated(keep="last")]
    return choose(
        values,
        calendar=get_calendar(settings),
        last=settings.splits.dev_end,
        moves=LARGEST_MOVES,
        stride=STRIDE,
    )


def _restricted(frame: pd.DataFrame, day: dt.date) -> pd.DataFrame:
    return frame[(as_of_dates(frame) <= day).to_numpy()].reset_index(drop=True)


def _check_kinds(label: str, by_kind: dict[str, list[dt.date]], compared: dict[str, int]) -> None:
    """Anti-vacuity: every kind the rules supplied was compared, and only holes may be absent."""
    for kind in KINDS:
        if by_kind[kind]:
            assert compared[kind] == len(by_kind[kind]), f"{label}: {kind} cutoffs went unswept"
        else:
            assert kind == "around_gaps", f"{label}: no {kind} cutoff exists, so it is vacuous"


@pytest.mark.parametrize(("dataset", "series", "column"), EXOGENOUS, ids=EXOGENOUS_IDS)
def test_load_exogenous_at_t_equals_the_dev_end_read_up_to_t(
    dataset: str, series: str, column: str, served: _Served
) -> None:
    settings = real_panel.settings()
    dev_end = settings.splits.dev_end
    by_kind = _cutoffs(dataset, series, column, settings)
    full = load_exogenous(settings, dataset, [series], column, end=dev_end)
    assert full is not None and len(full) > 0, f"{series} loads to nothing at dev_end"
    if dataset == FRED_DATASET:
        assert by_kind["around_gaps"], f"{series}: no missing observation was swept around"

    compared = {kind: 0 for kind in KINDS}
    disagreements: list[str] = []
    for kind, days in by_kind.items():
        for day in days:
            expected = _restricted(full, day)
            actual = load_exogenous(settings, dataset, [series], column, end=day)
            if actual is None:
                assert expected.empty, f"{series} at {day}: nothing loaded but rows exist"
                pytest.fail(f"{series} {kind} cutoff {day} loads nothing on both sides")
            difference = first_difference(actual.reset_index(drop=True), expected)
            if difference is not None:
                disagreements.append(f"{series} {kind} {day}: {difference}")
            compared[kind] += 1

    assert not disagreements, (
        f"load_exogenous at t differs from the dev_end read up to t at {len(disagreements)} "
        f"cutoff(s), so a loaded row depends on data after its own cutoff; "
        f"first: {disagreements[0]}"
    )
    _check_kinds(series, by_kind, compared)


@pytest.mark.parametrize("symbol", list(real_panel.settings().universe))
def test_load_curated_panel_at_t_equals_the_dev_end_read_up_to_t(
    symbol: str, served: _Served
) -> None:
    settings = real_panel.settings()
    dev_end = settings.splits.dev_end
    bars = _stored(BARS_DATASET, symbol, (*KEYS, "close", "has_distribution"))
    assert bars is not None, f"curated holds no bars for {symbol}"
    first_bar = min(as_of_dates(bars))
    by_kind: dict[str, set[dt.date]] = {kind: set() for kind in KINDS}
    sources = [(BARS_DATASET, symbol, "close"), *EXOGENOUS]
    for dataset, name, column in sources:
        for kind, days in _cutoffs(dataset, name, column, settings).items():
            # The symbol's own bars supply every kind; the exogenous series add only the dates
            # their holes, half-days and closures name, since each series is swept in full above.
            if dataset == BARS_DATASET or kind in {"around_gaps", "around_closures"}:
                by_kind[kind] |= {d for d in days if first_bar <= d <= dev_end}
    fred_gaps = {
        d
        for name in FRED_IDS
        for d in _cutoffs(FRED_DATASET, name, "value", settings)["around_gaps"]
    }
    assert fred_gaps & by_kind["around_gaps"], "no FRED hole cutoff reached the panel sweep"

    full = load_curated_panel(settings, symbol, end=dev_end)
    compared = {kind: 0 for kind in KINDS}
    disagreements: list[str] = []
    for kind, days in by_kind.items():
        for day in sorted(days):
            actual = load_curated_panel(settings, symbol, end=day).reset_index(drop=True)
            difference = first_difference(actual, _restricted(full, day))
            if difference is not None:
                disagreements.append(f"{symbol} {kind} {day}: {difference}")
            compared[kind] += 1

    assert not disagreements, (
        f"load_curated_panel at t differs from the dev_end read up to t at {len(disagreements)} "
        f"cutoff(s), so a loaded row depends on data after its own cutoff; "
        f"first: {disagreements[0]}"
    )
    _check_kinds(symbol, {k: sorted(v) for k, v in by_kind.items()}, compared)


def test_the_served_slice_is_what_the_store_would_have_handed_over(served: _Served) -> None:
    """The in-memory slice stands in for a bounded store read, so it carries a witness.

    Compared with the real ``load_panel(end=t)`` at cutoffs before ``dev_end`` (never at it,
    where the filter removes nothing): each series' first session, its largest move, and its
    latest strided cutoff short of ``dev_end``. Every dataset the loaders read is served here:
    ``vix_family``, ``fred_daily`` and the bars of each universe symbol, with the columns the
    loaders ask for. Every real read is at or before ``dev_end``.
    """
    settings = real_panel.settings()
    dev_end = settings.splits.dev_end
    reads = [(ds, name, (*KEYS, col)) for ds, name, col in EXOGENOUS]
    reads += [
        (BARS_DATASET, symbol, (*KEYS, "close", "has_distribution")) for symbol in settings.universe
    ]
    served_datasets: set[str] = set()
    for dataset, symbol, columns in reads:
        column = "close" if dataset == BARS_DATASET else columns[-1]
        by_kind = _cutoffs(dataset, symbol, column, settings)
        frame = _stored(dataset, symbol, (*KEYS, column))
        assert frame is not None
        biggest = frame.set_index(as_of_dates(frame))[column].diff().abs().nlargest(1).index[0]
        picked = {
            by_kind["first_session"][0],
            biggest,
            *[d for d in by_kind["strided"] if d < dev_end][-1:],
        }
        picked = {d for d in picked if d < dev_end}
        assert picked, f"{symbol}: no cutoff before dev_end to compare at"
        for day in sorted(picked):
            direct = load_panel(
                dataset,
                end=day,
                symbols=[symbol],
                columns=columns,
                settings=settings,
            )
            sliced = served(dataset, end=day, symbols=[symbol], columns=columns, settings=settings)
            assert first_difference(sliced, direct) is None, (
                f"{dataset}/{symbol} at {day}: the served slice is not the store's own answer"
            )
        served_datasets.add(dataset)
    assert served_datasets == {BARS_DATASET, *(item[0] for item in EXOGENOUS)}


def test_the_curated_tier_carries_one_vintage_per_key() -> None:
    """A slice is the store's answer only while each row is its observation's first publication.

    ``load_panel`` de-duplicates, so a duplicate check on its output cannot fail. This checks the
    surviving rows' own ``as_of`` against the one their first publication would carry
    (``vintage_rules.vintage_violations``): a revision filed under a later ``as_of`` survives and
    disagrees with its observation.
    """
    settings = real_panel.settings()
    reads = [(ds, name, (*KEYS, col)) for ds, name, col in EXOGENOUS]
    reads += [(BARS_DATASET, s, (*KEYS, "close")) for s in settings.universe]
    checked = 0
    for dataset, symbol, columns in reads:
        frame = _stored(dataset, symbol, columns)
        assert frame is not None, f"curated holds no {dataset}/{symbol}"
        name = _VINTAGE_NAME.get(dataset, "cboe_vix")
        violations = vintage_violations(frame, dataset=name, symbol=symbol, settings=settings)
        assert not violations, (
            f"curated {dataset}/{symbol} carries a later-vintage row, so a slice is no longer the "
            f"store's own answer; first of {len(violations)}: {violations[0]}"
        )
        checked += 1
    assert checked == len(reads)


def test_the_vintage_guard_fails_on_a_later_vintage_row() -> None:
    """The guard must be able to fail: a revision under a later ``as_of`` is reported."""
    settings = real_panel.settings()
    for dataset, symbol, as_of, clean in [
        (BARS_DATASET, "SPY", ["2024-03-05", "2024-03-07"], ["2024-03-04", "2024-03-05"]),
        (FRED_DATASET, "DGS10", ["2024-03-05", "2024-03-08"], ["2024-03-05", "2024-03-06"]),
    ]:
        stamps = ["2024-03-04", "2024-03-05"]
        if dataset == FRED_DATASET:
            ts = pd.to_datetime(stamps).tz_localize("UTC")
        else:
            ts = pd.to_datetime([s + " 21:00" for s in stamps]).tz_localize("UTC")
        planted = pd.DataFrame({"ts": ts, "as_of": pd.to_datetime(as_of)})
        good = pd.DataFrame({"ts": ts, "as_of": pd.to_datetime(clean)})
        name = _VINTAGE_NAME[dataset]
        assert not vintage_violations(good, dataset=name, symbol=symbol, settings=settings)
        assert vintage_violations(planted, dataset=name, symbol=symbol, settings=settings)


def test_the_loader_reads_bars_through_the_served_path(served: _Served) -> None:
    """Sanity: the fake is what ``load_bars`` really calls, so the sweep cannot read the store."""
    settings = real_panel.settings()
    day = settings.splits.dev_end
    assert load_bars(settings, "SPY", end=day).shape[0] > 0
    assert panel_module.load_panel is served
