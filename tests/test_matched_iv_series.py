"""VXN, RVX and VIX3M through ingest, curate and load, with the registered reads unchanged.

Plan task 1 of ``docs/superpowers/plans/2026-12-05-matched-implied-vol-indices.md``. The three
series reuse the Cboe path under a new tuple, ``MATCHED_IV_SERIES``, so the holdout reveal's
``VIX_SERIES`` and ``EXOGENOUS_READS`` -- and with them its 38 sealed looks -- stay as registered.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from pathlib import Path

import carved
import pandas as pd
import pytest

import volab.panel as panel_module
import volab.reveal as reveal
from volab.config import Settings, load_settings
from volab.features.build import MATCHED_IV_SERIES
from volab.ingest.__main__ import EXOGENOUS_SOURCE
from volab.ingest.curate import VIX_DATASET
from volab.ingest.vix import parse_vix
from volab.panel import MATCHED_IV_READS, VIX_SERIES, load_curated_panel, load_exogenous

FETCHED = dt.datetime(2026, 12, 17, 22, 30, tzinfo=dt.UTC)


def test_parse_vix_reads_a_five_column_vxn_body() -> None:
    body = (
        b"DATE,OPEN,HIGH,LOW,CLOSE\r\n"
        b"09/14/2009,26.140000,26.390000,25.390000,25.620000\r\n"
        b"09/15/2009,25.720000,25.900000,24.900000,24.960000\r\n"
    )
    frame = parse_vix(body, symbol="VXN", fetched_at=FETCHED, source_url="test://VXN").sort_values(
        "as_of"
    )
    assert len(frame) == 2
    assert {"open", "high", "low", "close"} <= set(frame.columns)
    assert list(frame["as_of"]) == [dt.date(2009, 9, 14), dt.date(2009, 9, 15)]
    assert list(frame["close"]) == ["25.620000", "24.960000"]
    assert set(frame["symbol"]) == {"VXN"}


def test_every_matched_series_is_configured_and_has_a_cboe_source() -> None:
    settings = load_settings()
    assert MATCHED_IV_SERIES == ("VXN", "RVX", "VIX3M")
    for name in MATCHED_IV_SERIES:
        assert name in settings.exogenous
        assert EXOGENOUS_SOURCE[name] == "cboe_vix"


def test_the_registered_reads_are_unchanged() -> None:
    """An explicit pin: the reveal reads none of the new series, and its look count stays 38."""
    settings = load_settings()
    assert VIX_SERIES == ("VIX1D", "VIX9D", "VIX", "VVIX")
    planned = {symbol for read in reveal.plan(settings) for symbol in read.symbols}
    assert planned.isdisjoint(MATCHED_IV_SERIES)
    assert {name for _, name in reveal.canary_keys(settings)}.isdisjoint(MATCHED_IV_SERIES)
    assert reveal.expected_looks(settings) == 38


def test_a_store_without_the_matched_series_loads_with_them_null(tmp_path: Path) -> None:
    """The real store's state until the series are ingested: absent, so null, not an error."""
    settings = carved.carved_store(tmp_path)
    ((dataset, series, column),) = MATCHED_IV_READS
    assert dataset == VIX_DATASET
    assert load_exogenous(settings, dataset, series, column, end=settings.splits.dev_end) is None


class _Recorder:
    """Stands in for ``load_panel`` inside ``volab.panel`` and records each read's arguments."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[str, ...], dt.date]] = []

    def __call__(
        self,
        dataset: str,
        *,
        end: dt.date,
        symbols: Sequence[str],
        columns: Sequence[str],
        allow_holdout: bool = False,
        settings: Settings,
    ) -> pd.DataFrame:
        assert not allow_holdout
        self.calls.append((dataset, tuple(symbols), end))
        day = pd.Timestamp(end)
        return pd.DataFrame(
            {
                "ts": [day],
                "as_of": [day],
                "symbol": [symbols[0]],
                **{name: [1.0] for name in columns if name not in {"ts", "as_of", "symbol"}},
            }
        )


def test_load_curated_panel_reads_the_matched_series(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = load_settings()
    recorder = _Recorder()
    monkeypatch.setattr(panel_module, "load_panel", recorder)
    end = settings.splits.dev_end
    load_curated_panel(settings, "QQQ", end=end)
    matched = [call for call in recorder.calls if call[1][0] in MATCHED_IV_SERIES]
    assert {symbols for _, symbols, _ in matched} == {(name,) for name in MATCHED_IV_SERIES}
    assert {dataset for dataset, _, _ in matched} == {VIX_DATASET}
    assert {when for _, _, when in matched} == {end}
