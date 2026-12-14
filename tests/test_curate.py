"""Curation: raw as the vendor served it becomes a typed panel.

This is where every string becomes a number, and the rule is that it fails loudly rather than
coercing. A silently NaN close would propagate into every realized measure built on it, and the
whole point of keeping raw faithful is that a parse bug here is a rebuild rather than lost data.
"""

from __future__ import annotations

import ast
import datetime as dt
from pathlib import Path

import pandas as pd
import pytest
from fixture_transport import FIXTURES

import volab
from volab.errors import DatasetNotFound, SchemaError
from volab.features import build as features_build
from volab.ingest import archive_payload, build_raw
from volab.ingest.curate import (
    BARS_DATASET,
    FRED_DATASET,
    UNREAD_COLUMNS,
    VIX_DATASET,
    curate_bars,
    curate_fred,
    curate_vix,
)
from volab.panel import EXOGENOUS_READS
from volab.paths import Tier
from volab.store import load_panel, write_raw

FETCHED = dt.datetime(2026, 1, 5, 12, 0, tzinfo=dt.UTC)
END = dt.date(2023, 6, 20)
SESSIONS = [dt.date(2023, 6, 15), dt.date(2023, 6, 16), dt.date(2023, 6, 20)]


def _seed(store, fixture: str, *, source: str, symbol: str) -> None:
    archive_payload(
        (FIXTURES / fixture).read_bytes(),
        source=source,
        symbol=symbol,
        fetched_at=FETCHED,
        extension="json" if fixture.endswith("json") else "csv",
        source_url=f"https://example.invalid/{source}/{symbol}",
        settings=store.settings,
    )
    build_raw(source, symbols=[symbol], settings=store.settings)


def _curated(store, dataset: str, symbol: str) -> pd.DataFrame:
    return load_panel(
        dataset, symbols=[symbol], end=END, tier=Tier.CURATED, settings=store.settings
    ).sort_values("as_of")


def test_curate_bars_types_prices_and_strips_volume_separators(synthetic_store) -> None:
    _seed(synthetic_store, "nasdaq_bars_spy.json", source="nasdaq_bars", symbol="SPY")

    written = curate_bars("SPY", end=END, settings=synthetic_store.settings)
    frame = _curated(synthetic_store, "bars_daily", "SPY")

    assert written == 3
    assert frame["close"].iloc[0] == pytest.approx(437.21)
    assert frame["close"].dtype.kind == "f"
    # "1,234,567" as served -> an integer-valued float, separators gone.
    assert frame["volume"].iloc[0] == pytest.approx(1_234_567)


@pytest.mark.parametrize("bad", ["N/A", "", "--", "1.2.3", "$4.00"])
def test_curate_bars_fails_loudly_on_an_unparseable_price(synthetic_store, bad: str) -> None:
    """Never coerce to NaN and continue: a silent NaN close poisons every measure built on it."""
    frame = pd.DataFrame(
        {
            "symbol": ["SPY"],
            "ts": [pd.Timestamp("2023-06-15 20:00", tz="UTC")],
            "as_of": [dt.date(2023, 6, 15)],
            "ingested_at": [pd.Timestamp(FETCHED)],
            "source_url": ["x"],
            "vendor_date_text": ["06/15/2023"],
            "open": ["1.0"],
            "high": ["1.0"],
            "low": ["1.0"],
            "close": [bad],
            "volume": ["1"],
        }
    )
    write_raw(
        frame,
        source="nasdaq_bars",
        symbol="SPY",
        as_of=dt.date(2023, 6, 15),
        ingested_at=FETCHED,
        settings=synthetic_store.settings,
    )

    with pytest.raises(SchemaError, match="could not parse"):
        curate_bars("SPY", end=END, settings=synthetic_store.settings)


def test_curate_bars_rejects_a_non_session_date(synthetic_store) -> None:
    """A row the calendar does not recognise would misalign every window built on sessions."""
    saturday = dt.date(2023, 6, 17)
    frame = pd.DataFrame(
        {
            "symbol": ["SPY"],
            "ts": [pd.Timestamp("2023-06-17 20:00", tz="UTC")],
            "as_of": [saturday],
            "ingested_at": [pd.Timestamp(FETCHED)],
            "source_url": ["x"],
            "vendor_date_text": ["06/17/2023"],
            "open": ["1.0"],
            "high": ["1.0"],
            "low": ["1.0"],
            "close": ["1.0"],
            "volume": ["1"],
        }
    )
    write_raw(
        frame,
        source="nasdaq_bars",
        symbol="SPY",
        as_of=saturday,
        ingested_at=FETCHED,
        settings=synthetic_store.settings,
    )

    with pytest.raises(SchemaError, match="not an XNYS session"):
        curate_bars("SPY", end=END, settings=synthetic_store.settings)


def test_curate_bars_flags_a_distribution_for_qqq(synthetic_store) -> None:
    _seed(synthetic_store, "nasdaq_bars_spy.json", source="nasdaq_bars", symbol="QQQ")
    _seed(synthetic_store, "nasdaq_dividends_qqq.json", source="nasdaq_dividends", symbol="QQQ")

    curate_bars("QQQ", end=END, settings=synthetic_store.settings)
    frame = _curated(synthetic_store, "bars_daily", "QQQ")

    assert frame["has_distribution"].dtype == bool
    # The fixture's ex-date is 2023-06-16, the middle session.
    assert list(frame["has_distribution"]) == [False, True, False]


def test_curate_bars_has_distribution_is_false_without_a_dividend_source(
    synthetic_store,
) -> None:
    """SPY and IWM return no dividend rows from the vendor at all, so the column is uniformly
    False and the bias it would have flagged is documented rather than detected."""
    _seed(synthetic_store, "nasdaq_bars_spy.json", source="nasdaq_bars", symbol="SPY")

    curate_bars("SPY", end=END, settings=synthetic_store.settings)
    frame = _curated(synthetic_store, "bars_daily", "SPY")

    assert frame["has_distribution"].dtype == bool
    assert not frame["has_distribution"].any()


def test_curate_bars_never_reads_past_the_end_it_was_given(synthetic_store, monkeypatch) -> None:
    _seed(synthetic_store, "nasdaq_bars_spy.json", source="nasdaq_bars", symbol="SPY")
    seen: list[dt.date] = []
    import volab.ingest.curate as curate_module

    original = curate_module.load_panel

    def spy(*args: object, **kwargs: object) -> pd.DataFrame:
        end = kwargs.get("end")
        if isinstance(end, dt.date):
            seen.append(end)
        return original(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(curate_module, "load_panel", spy)
    curate_bars("SPY", end=END, settings=synthetic_store.settings)

    assert seen, "curate must read through load_panel"
    assert max(seen) <= END


def test_curate_bars_is_idempotent(synthetic_store) -> None:
    _seed(synthetic_store, "nasdaq_bars_spy.json", source="nasdaq_bars", symbol="SPY")

    first = curate_bars("SPY", end=END, settings=synthetic_store.settings)
    second = curate_bars("SPY", end=END, settings=synthetic_store.settings)

    assert first == second == 3
    frame = _curated(synthetic_store, "bars_daily", "SPY")
    assert len(frame) == 3


def test_curate_vix_types_the_closes(synthetic_store) -> None:
    _seed(synthetic_store, "cboe_vix.csv", source="cboe_vix", symbol="VIX")

    written = curate_vix("VIX", end=END, settings=synthetic_store.settings)
    frame = _curated(synthetic_store, "vix_family", "VIX")

    assert written == 3
    assert frame["close"].iloc[0] == pytest.approx(14.8)
    assert frame["open"].iloc[0] == pytest.approx(14.5)


def test_curate_vix_pads_a_close_only_series_with_null_ohlc(synthetic_store) -> None:
    """VVIX is close-only at the vendor; curated gives it the family's four columns, as nulls.

    Raw stays faithful to Cboe and curated is normalised, so the padding is a curation fact. The
    nulls are genuine and float-typed -- not zeros, which would read as "the open was 0" -- so a
    reader can tell "Cboe publishes no open for VVIX" from a real value.
    """
    _seed(synthetic_store, "cboe_vvix.csv", source="cboe_vix", symbol="VVIX")

    curate_vix("VVIX", end=END, settings=synthetic_store.settings)
    frame = _curated(synthetic_store, "vix_family", "VVIX")

    assert frame["close"].iloc[0] == pytest.approx(78.12)
    assert frame["close"].dtype.kind == "f"
    for name in ("open", "high", "low"):
        assert name in frame.columns
        assert frame[name].dtype.kind == "f", f"{name} must be float, not object"
        assert frame[name].isna().all(), f"{name} must be null, never zero or filled"
        assert not (frame[name] == 0).any()


def test_one_load_panel_spans_series_of_different_vendor_shapes(synthetic_store) -> None:
    """The acceptance criterion: VIX (OHLC) and VVIX (close-only) read back in a single call.

    Before curation normalised the schema this raised a DuckDB schema mismatch across the
    dataset's files, because the curated schema depended on which symbol a file belonged to.
    """
    _seed(synthetic_store, "cboe_vix.csv", source="cboe_vix", symbol="VIX")
    _seed(synthetic_store, "cboe_vvix.csv", source="cboe_vix", symbol="VVIX")
    curate_vix("VIX", end=END, settings=synthetic_store.settings)
    curate_vix("VVIX", end=END, settings=synthetic_store.settings)

    panel = load_panel(
        "vix_family",
        symbols=["VIX", "VVIX"],
        end=END,
        tier=Tier.CURATED,
        settings=synthetic_store.settings,
    )

    assert sorted(panel["symbol"].unique()) == ["VIX", "VVIX"]
    assert len(panel) == 6
    vix = panel[panel["symbol"] == "VIX"]
    vvix = panel[panel["symbol"] == "VVIX"]
    assert vix["open"].notna().all()
    assert vvix["open"].isna().all()
    assert vvix["close"].notna().all()


def test_the_raw_tier_keeps_a_close_only_series_close_only(synthetic_store) -> None:
    """Padding is a curated-tier concern: raw must stay exactly what Cboe served."""
    _seed(synthetic_store, "cboe_vvix.csv", source="cboe_vix", symbol="VVIX")

    curate_vix("VVIX", end=END, settings=synthetic_store.settings)
    raw = load_panel(
        "cboe_vix",
        symbols=["VVIX"],
        end=END,
        tier=Tier.RAW,
        settings=synthetic_store.settings,
    )

    assert {"open", "high", "low", "close"} & set(raw.columns) == {"close"}


def _write_raw_vix(store, columns: dict[str, list[str]]) -> None:
    day = dt.date(2023, 6, 15)
    frame = pd.DataFrame(
        {
            "symbol": ["VIX"],
            "ts": [pd.Timestamp(f"{day} 20:00", tz="UTC")],
            "as_of": [day],
            "ingested_at": [pd.Timestamp(FETCHED)],
            "source_url": ["x"],
            "vendor_date_text": ["06/15/2023"],
            **columns,
        }
    )
    write_raw(
        frame,
        source="cboe_vix",
        symbol="VIX",
        as_of=day,
        ingested_at=FETCHED,
        settings=store.settings,
    )


def test_curate_vix_refuses_to_pad_a_series_that_lost_a_column(synthetic_store) -> None:
    """Only the genuinely close-only shape is padded.

    A VIX file that lost ``high`` to a parse bug must raise, not be unified with the rest: padding
    it would be the silent repair the store's strict schema check exists to refuse.
    """
    _write_raw_vix(synthetic_store, {"open": ["1.0"], "low": ["1.0"], "close": ["14.0"]})

    with pytest.raises(SchemaError, match="high"):
        curate_vix("VIX", end=END, settings=synthetic_store.settings)


def test_curate_vix_refuses_a_series_with_no_close(synthetic_store) -> None:
    _write_raw_vix(synthetic_store, {"open": ["1.0"], "high": ["1.0"], "low": ["1.0"]})

    with pytest.raises(SchemaError, match="close"):
        curate_vix("VIX", end=END, settings=synthetic_store.settings)


def test_curate_fred_types_the_value(synthetic_store) -> None:
    _seed(synthetic_store, "fred_baa10y.csv", source="fred", symbol="BAA10Y")

    written = curate_fred("BAA10Y", end=END, settings=synthetic_store.settings)
    frame = _curated(synthetic_store, "fred_daily", "BAA10Y")

    assert written >= 2
    assert frame["value"].iloc[0] == pytest.approx(1.78)
    assert frame["value"].dtype.kind == "f"


def test_curate_raises_when_the_raw_dataset_is_missing(synthetic_store) -> None:
    with pytest.raises(DatasetNotFound):
        curate_bars("SPY", end=END, settings=synthetic_store.settings)


def test_curate_vix_drops_a_row_dated_outside_a_session(synthetic_store, capsys) -> None:
    """Cboe publishes VIX on NYSE holidays -- 33 such rows since 2016-07-01, with real values.

    They have no equity session to attach to, so they can never enter a session-indexed window.
    Dropping them is reported, not silent, so a jump in the count surfaces a vendor change.
    """
    memorial_day = dt.date(2023, 5, 29)
    for day in (dt.date(2023, 5, 26), memorial_day):
        write_raw(
            pd.DataFrame(
                {
                    "symbol": ["VIX"],
                    "ts": [pd.Timestamp(f"{day} 20:00", tz="UTC")],
                    "as_of": [day],
                    "ingested_at": [pd.Timestamp(FETCHED)],
                    "source_url": ["x"],
                    "vendor_date_text": [day.strftime("%m/%d/%Y")],
                    "open": ["1.0"],
                    "high": ["1.0"],
                    "low": ["1.0"],
                    "close": ["14.0"],
                }
            ),
            source="cboe_vix",
            symbol="VIX",
            as_of=day,
            ingested_at=FETCHED,
            settings=synthetic_store.settings,
        )

    written = curate_vix("VIX", end=dt.date(2023, 5, 30), settings=synthetic_store.settings)

    assert written == 1, "the holiday row is dropped, the session row kept"
    assert "dropped 1 row" in capsys.readouterr().out


def test_curate_bars_rejects_rather_than_drops_a_non_session_row(synthetic_store) -> None:
    """Bars get the stricter rule: a bar on a non-session means the source is wrong about the
    calendar, which would corrupt the return series rather than merely add an unusable row."""
    saturday = dt.date(2023, 6, 17)
    write_raw(
        pd.DataFrame(
            {
                "symbol": ["SPY"],
                "ts": [pd.Timestamp("2023-06-17 20:00", tz="UTC")],
                "as_of": [saturday],
                "ingested_at": [pd.Timestamp(FETCHED)],
                "source_url": ["x"],
                "vendor_date_text": ["06/17/2023"],
                "open": ["1.0"],
                "high": ["1.0"],
                "low": ["1.0"],
                "close": ["1.0"],
                "volume": ["1"],
            }
        ),
        source="nasdaq_bars",
        symbol="SPY",
        as_of=saturday,
        ingested_at=FETCHED,
        settings=synthetic_store.settings,
    )

    with pytest.raises(SchemaError, match="corrupt the return series"):
        curate_bars("SPY", end=END, settings=synthetic_store.settings)


# --- R236: a column nothing reads cannot stop curation --------------------------------------------
#
# The first reveal attempt died in stage A on a SPY volume of 'N/A' (R236): bars ``volume`` feeds
# no feature, target or model, yet strict parsing of it stopped the sealed run after the look was
# counted. A column nothing reads now curates an unparseable value to NaN; a read column is as
# strict as ever. The guard below is what keeps "unread" true.


def _write_raw_row(store, source: str, symbol: str, day: dt.date, **payload: str) -> None:
    write_raw(
        pd.DataFrame(
            {
                "symbol": [symbol],
                "ts": [pd.Timestamp(f"{day} 20:00", tz="UTC")],
                "as_of": [day],
                "ingested_at": [pd.Timestamp(FETCHED)],
                "source_url": ["x"],
                "vendor_date_text": [day.strftime("%m/%d/%Y")],
                **{name: [value] for name, value in payload.items()},
            }
        ),
        source=source,
        symbol=symbol,
        as_of=day,
        ingested_at=FETCHED,
        settings=store.settings,
    )


_GOOD_BAR = {"open": "1.5", "high": "2.5", "low": "0.5", "close": "2.0", "volume": "1,234"}
_GOOD_VIX = {"open": "14.5", "high": "15.5", "low": "13.5", "close": "14.8"}


@pytest.mark.parametrize("column", ["open", "high", "low", "volume"])
@pytest.mark.parametrize("bad", ["N/A", "", "--", "1.2.3", "$4.00"])
def test_an_unparseable_value_in_an_unread_bars_column_curates_to_nan(
    synthetic_store, column: str, bad: str
) -> None:
    first, second = SESSIONS[0], SESSIONS[1]
    _write_raw_row(synthetic_store, "nasdaq_bars", "SPY", first, **{**_GOOD_BAR, column: bad})
    _write_raw_row(synthetic_store, "nasdaq_bars", "SPY", second, **_GOOD_BAR)

    assert curate_bars("SPY", end=END, settings=synthetic_store.settings) == 2
    frame = _curated(synthetic_store, "bars_daily", "SPY").reset_index(drop=True)

    expected = {"open": 1.5, "high": 2.5, "low": 0.5, "close": 2.0, "volume": 1234.0}
    for name, value in expected.items():
        assert frame[name].dtype.kind == "f", f"{name} must stay float64 across every partition"
        assert frame[name].iloc[1] == value
        if name == column:
            assert pd.isna(frame[name].iloc[0])
        else:
            assert frame[name].iloc[0] == value


# "nan" and "inf" parse as floats, so they are refused by a finiteness check, not by float() (R236).
@pytest.mark.parametrize("bad", ["N/A", "", "--", "nan", "NaN", "inf", "-inf"])
def test_an_unparseable_bars_close_still_raises(synthetic_store, bad: str) -> None:
    _write_raw_row(
        synthetic_store, "nasdaq_bars", "SPY", SESSIONS[0], **{**_GOOD_BAR, "close": bad}
    )

    with pytest.raises(SchemaError, match="could not parse SPY close"):
        curate_bars("SPY", end=END, settings=synthetic_store.settings)


@pytest.mark.parametrize("column", ["open", "high", "low"])
def test_an_unparseable_value_in_an_unread_vix_column_curates_to_nan(
    synthetic_store, column: str
) -> None:
    first, second = SESSIONS[0], SESSIONS[1]
    _write_raw_row(synthetic_store, "cboe_vix", "VIX", first, **{**_GOOD_VIX, column: "N/A"})
    _write_raw_row(synthetic_store, "cboe_vix", "VIX", second, **_GOOD_VIX)

    assert curate_vix("VIX", end=END, settings=synthetic_store.settings) == 2
    frame = _curated(synthetic_store, "vix_family", "VIX").reset_index(drop=True)

    expected = {"open": 14.5, "high": 15.5, "low": 13.5, "close": 14.8}
    for name, value in expected.items():
        assert frame[name].dtype.kind == "f"
        assert frame[name].iloc[1] == value
        if name == column:
            assert pd.isna(frame[name].iloc[0])
        else:
            assert frame[name].iloc[0] == value


def test_an_unparseable_vix_close_still_raises(synthetic_store) -> None:
    _write_raw_row(synthetic_store, "cboe_vix", "VIX", SESSIONS[0], **{**_GOOD_VIX, "close": "N/A"})

    with pytest.raises(SchemaError, match="could not parse VIX close"):
        curate_vix("VIX", end=END, settings=synthetic_store.settings)


def test_an_unparseable_fred_value_still_raises(synthetic_store) -> None:
    _write_raw_row(synthetic_store, "fred", "BAA10Y", SESSIONS[0], value="N/A")

    with pytest.raises(SchemaError, match="could not parse BAA10Y value"):
        curate_fred("BAA10Y", end=END, settings=synthetic_store.settings)


def _read_columns() -> dict[str, set[str]]:
    """What the feature, target and model layer reads of each curated dataset."""
    read = {
        BARS_DATASET: set(features_build._BARS_COLUMNS),
        VIX_DATASET: set(),
        FRED_DATASET: set(),
    }
    for dataset, _, column in EXOGENOUS_READS:
        read[dataset].add(column)
    return read


def _lenient_but_read() -> dict[str, set[str]]:
    read = _read_columns()
    return {
        dataset: overlap
        for dataset, lenient in UNREAD_COLUMNS.items()
        if (overlap := set(lenient) & read[dataset])
    }


def test_no_lenient_column_is_read() -> None:
    """The guard: a column curation lets go to NaN must be one nothing reads.

    If a feature starts reading ``volume`` (or a VIX ``high``), this fails, and the column must
    leave ``UNREAD_COLUMNS`` -- becoming strict again -- before the feature can land.
    """
    assert set(UNREAD_COLUMNS) == {BARS_DATASET, VIX_DATASET, FRED_DATASET}
    assert _lenient_but_read() == {}


def test_the_guard_fails_when_a_lenient_column_joins_the_read_set(monkeypatch) -> None:
    monkeypatch.setattr(features_build, "_BARS_COLUMNS", (*features_build._BARS_COLUMNS, "volume"))

    assert _lenient_but_read() == {BARS_DATASET: {"volume"}}


def _literal_reads(paths: list[Path]) -> list[str]:
    """Every string constant naming a lenient column, outside docstrings.

    ``load_bars`` and the evaluators project their columns inline rather than through a constant,
    so the set-based guard above cannot see a reader added that way. A literal ``"volume"``
    anywhere past ingestion is how such a reader would have to spell it.
    """
    names = set().union(*UNREAD_COLUMNS.values())
    found: list[str] = []
    for path in paths:
        tree = ast.parse(path.read_text())
        docstrings = {
            id(node.body[0].value)
            for node in ast.walk(tree)
            if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
            and node.body
            and isinstance(node.body[0], ast.Expr)
            and isinstance(node.body[0].value, ast.Constant)
        }
        found += [
            f"{path.name}:{node.lineno} {node.value!r}"
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and node.value in names and id(node) not in docstrings
        ]
    return found


def _past_ingestion() -> list[Path]:
    src = Path(volab.__file__).parent
    return sorted(path for path in src.rglob("*.py") if "ingest" not in path.relative_to(src).parts)


def test_nothing_past_ingestion_names_a_lenient_column() -> None:
    assert len(_past_ingestion()) > 20, "the scan must actually cover the package"
    assert _literal_reads(_past_ingestion()) == [], (
        "a lenient column name appears past ingestion: if it is a curated read, the column is not "
        "unread and must leave UNREAD_COLUMNS; if it is an ordinary word, allowlist it in this scan"
    )


def test_the_literal_scan_catches_an_inline_read(tmp_path: Path) -> None:
    module = tmp_path / "reader.py"
    module.write_text('"""Reads volume."""\n\ncolumns = ("close", "volume")\n')

    assert _literal_reads([module]) == ["reader.py:3 'volume'"]
