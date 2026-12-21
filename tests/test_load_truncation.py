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

Measured on the real store: 14 warm bounded curated reads took 0.09 to 0.31 s each, so reading
at every cutoff would cost minutes per commit. This file's run time is stated in the story's
hand-off from pytest's own clock and is not asserted here. The panel sweep takes every kind of
cutoff from every source: the symbol's bars and each exogenous series. A per-series sweep of
``load_exogenous`` cannot see what ``load_curated_panel`` or ``assemble`` do across series.
"""

from __future__ import annotations

import datetime as dt
import functools
import os
from collections.abc import Sequence

import pandas as pd
import pytest
import real_panel
from cutoff_rules import KINDS, TALLY, choose
from vintage_rules import vintage_violations

import volab.panel as panel_module
from volab.config import Settings
from volab.errors import DatasetNotFound
from volab.features.build import RATE_SERIES
from volab.identity import first_difference
from volab.ingest.curate import BARS_DATASET, FRED_DATASET
from volab.panel import (
    EXOGENOUS_READS,
    KEYS,
    MATCHED_IV_READS,
    MFIV_READS,
    as_of_dates,
    load_curated_panel,
    load_exogenous,
)
from volab.paths import Tier
from volab.sessions import get_calendar
from volab.store import load_panel

LARGEST_MOVES = 10
STRIDE = 25
# Opt-in sweep of every session in the dev window; ``tools/sweep_truncation.py --stage load``.
EXHAUSTIVE_ENV = "VOLAB_LOAD_EXHAUSTIVE"

# Dataset name as the raw tier and the vintage rule know it.
_VINTAGE_NAME = {BARS_DATASET: "nasdaq_bars", FRED_DATASET: "fred"}

# ``(dataset, series, payload column)`` for every exogenous series the settings name.
EXOGENOUS: list[tuple[str, str, str]] = [
    (dataset, name, column)
    for dataset, names, column in (*EXOGENOUS_READS, *MATCHED_IV_READS, *MFIV_READS)
    for name in names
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
    """Stands in for ``load_panel`` inside ``volab.panel``, answering from memory.

    ``calls`` records the ``(dataset, end)`` of every call, so a test can prove which cutoffs the
    loader actually asked for.
    """

    def __init__(self) -> None:
        self.calls: list[tuple[str, dt.date]] = []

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
        self.calls.append((dataset, end))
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
        real_panel.refuse_absent(symbol, f"curated {dataset}")
    values = pd.Series(frame[column].to_numpy(dtype=float), index=list(as_of_dates(frame)))
    values = values[~values.index.duplicated(keep="last")]
    return choose(
        values,
        calendar=get_calendar(settings),
        last=settings.splits.dev_end,
        moves=LARGEST_MOVES,
        stride=STRIDE,
        exhaustive=bool(os.environ.get(EXHAUSTIVE_ENV)),
    )


def _sweepable() -> list[tuple[str, str, str]]:
    """``EXOGENOUS`` less the derived series this store lacks; an absent committed one stays, so
    whatever sweeps it still fails."""
    return [
        (dataset, name, column)
        for dataset, name, column in EXOGENOUS
        if not (real_panel.is_derived(name) and _stored(dataset, name, (*KEYS, column)) is None)
    ]


def _restricted(frame: pd.DataFrame, day: dt.date) -> pd.DataFrame:
    return frame[(as_of_dates(frame) <= day).to_numpy()].reset_index(drop=True)


def _check_kinds(label: str, by_kind: dict[str, list[dt.date]], asked: set[dt.date]) -> None:
    """Anti-vacuity: the loader was really asked for every cutoff the rules supplied.

    ``asked`` is the set of ``end`` values the fake saw, so a sweep that skipped a day, or a loader
    that stopped reading, fails here. Only ``around_gaps`` may be empty for a series.
    """
    for kind in KINDS:
        if by_kind[kind]:
            missing = sorted(set(by_kind[kind]) - asked)
            assert not missing, f"{label}: {kind} cutoffs went unswept, first {missing[0]}"
        else:
            assert kind == "around_gaps", f"{label}: no {kind} cutoff exists, so it is vacuous"


def test_only_an_absent_derived_series_is_excused(monkeypatch: pytest.MonkeyPatch) -> None:
    """A fresh clone lacks the derived series and nothing else; a committed one still fails."""
    settings = real_panel.settings()
    monkeypatch.setitem(globals(), "_stored", lambda *_: None)
    left = [name for _, name, _ in _sweepable()]
    derived = [name for name in EXOGENOUS_IDS if name.startswith("MFIV_")]
    assert len(derived) == 9
    assert left == [name for name in EXOGENOUS_IDS if name not in derived]
    with pytest.raises(pytest.skip.Exception, match=r"tools/option_mirror\.py derive"):
        _cutoffs("vix_family", "MFIV_SPY_5", "close", settings)
    for name in left:
        with pytest.raises(pytest.fail.Exception, match=name):
            _cutoffs("any", name, "close", settings)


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

    served.calls.clear()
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

    TALLY.append((f"load {series}", len({d for ds in by_kind.values() for d in ds}), disagreements))
    assert not disagreements, (
        f"load_exogenous at t differs from the dev_end read up to t at {len(disagreements)} "
        f"cutoff(s), so a loaded row depends on data after its own cutoff; "
        f"first: {disagreements[0]}"
    )
    _check_kinds(series, by_kind, {end for _, end in served.calls})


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
    sources = [(BARS_DATASET, symbol, "close"), *_sweepable()]
    for dataset, name, column in sources:
        for kind, days in _cutoffs(dataset, name, column, settings).items():
            by_kind[kind] |= {d for d in days if first_bar <= d <= dev_end}
    fred_gaps = {
        d
        for name in FRED_IDS
        for d in _cutoffs(FRED_DATASET, name, "value", settings)["around_gaps"]
    }
    assert fred_gaps & by_kind["around_gaps"], "no FRED hole cutoff reached the panel sweep"

    full = load_curated_panel(settings, symbol, end=dev_end)
    served.calls.clear()
    disagreements: list[str] = []
    for kind, days in by_kind.items():
        for day in sorted(days):
            actual = load_curated_panel(settings, symbol, end=day).reset_index(drop=True)
            difference = first_difference(actual, _restricted(full, day))
            if difference is not None:
                disagreements.append(f"{symbol} {kind} {day}: {difference}")

    TALLY.append((f"load panel {symbol}", len(set().union(*by_kind.values())), disagreements))
    assert not disagreements, (
        f"load_curated_panel at t differs from the dev_end read up to t at {len(disagreements)} "
        f"cutoff(s), so a loaded row depends on data after its own cutoff; "
        f"first: {disagreements[0]}"
    )
    swept = {k: sorted(v) for k, v in by_kind.items()}
    _check_kinds(symbol, swept, {end for _, end in served.calls})


def test_the_served_slice_is_what_the_store_would_have_handed_over(served: _Served) -> None:
    """The in-memory slice stands in for a bounded store read, so it carries a witness.

    Compared with the real ``load_panel(end=t)`` at cutoffs before ``dev_end`` (never at it,
    where the filter removes nothing): each series' first session, its two largest moves by size,
    its two latest strided cutoffs short of ``dev_end``, and, for every FRED series, each missing
    session and the session after it, which is where ``blind2`` acts. Every dataset the loaders
    read is served here: ``vix_family``, ``fred_daily`` and the bars of each universe symbol, with
    the columns the loaders ask for. Every real read is at or before ``dev_end``.
    """
    settings = real_panel.settings()
    dev_end = settings.splits.dev_end
    reads = [(ds, name, (*KEYS, col)) for ds, name, col in _sweepable()]
    reads += [
        (BARS_DATASET, symbol, (*KEYS, "close", "has_distribution")) for symbol in settings.universe
    ]
    served_datasets: set[str] = set()
    gap_cutoffs = 0
    for dataset, symbol, columns in reads:
        column = "close" if dataset == BARS_DATASET else columns[-1]
        by_kind = _cutoffs(dataset, symbol, column, settings)
        frame = _stored(dataset, symbol, (*KEYS, column))
        assert frame is not None
        present = sorted(set(as_of_dates(frame)))
        biggest = frame.set_index(as_of_dates(frame))[column].diff().abs().nlargest(2).index
        picked = {
            by_kind["first_session"][0],
            *biggest,
            *[d for d in by_kind["strided"] if d < dev_end][-2:],
        }
        if dataset == FRED_DATASET:
            holes = [d for d in by_kind["around_gaps"] if d not in set(present)]
            assert holes, f"{symbol}: no missing session to compare at"
            picked |= {*holes, *[min(d for d in present if d > hole) for hole in holes]}
            gap_cutoffs += len(holes)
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
    assert gap_cutoffs, "no FRED missing session was compared"
    assert served_datasets == {BARS_DATASET, *(item[0] for item in EXOGENOUS)}


def test_the_curated_tier_carries_one_vintage_per_key() -> None:
    """A slice is the store's answer only while each row is its observation's first publication.

    ``load_panel`` de-duplicates, so a duplicate check on its output cannot fail. This checks the
    surviving rows' own ``as_of`` against the one their first publication would carry
    (``vintage_rules.vintage_violations``): a revision filed under a later ``as_of`` survives and
    disagrees with its observation.
    """
    settings = real_panel.settings()
    reads = [(ds, name, (*KEYS, col)) for ds, name, col in _sweepable()]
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


def test_a_panel_load_makes_one_read_per_series_plus_bars_all_at_the_cutoff(
    served: _Served,
) -> None:
    """Sanity that can fail: the sweep exercises the loader's reads, and each is bounded at ``t``.

    One ``load_curated_panel(end = t)`` reads the symbol's bars and each exogenous series once,
    and every one of those reads is bounded at ``t``. A loader that reads one series twice, skips
    one, or reads past the cutoff changes the count or an ``end``.
    """
    settings = real_panel.settings()
    day = _cutoffs(BARS_DATASET, "SPY", "close", settings)["strided"][-2]
    assert day < settings.splits.dev_end
    served.calls.clear()
    load_curated_panel(settings, "SPY", end=day)
    # DTB3 is configured for tools/option_mirror.py derive only; the panel never reads it (R271).
    panel_series = [name for name in settings.exogenous if name != RATE_SERIES]
    assert len(served.calls) == 1 + len(panel_series), served.calls
    assert {end for _, end in served.calls} == {day}
    assert {dataset for dataset, _ in served.calls} == {BARS_DATASET, *(i[0] for i in EXOGENOUS)}
