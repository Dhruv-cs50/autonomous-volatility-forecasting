"""``_scan`` reads Parquet with DuckDB's external file cache switched off.

The cache keeps every distinct Parquet file a connection has read, at roughly ten times its size on
disk, and nothing but ``memory_limit`` bounds it. A suite that carves many stores grew it by
gigabytes and CI was OOM-killed (exit 137) mid-``pytest``. These tests pin the setting, prove a
real read leaves the cache empty, and pin that the frame ``load_panel`` returns is unchanged.
"""

from __future__ import annotations

import datetime as dt

import duckdb
import pandas as pd

from volab import store
from volab.store import load_panel

DEV_DAY = dt.date(2023, 6, 15)
DAY = dt.timedelta(days=1)


def test_the_scan_connection_has_the_external_file_cache_off() -> None:
    (setting,) = store._scan_connection().sql(
        "SELECT current_setting('enable_external_file_cache')"
    ).fetchone() or (None,)

    assert setting is False


def test_a_read_leaves_nothing_in_the_external_file_cache(synthetic_store) -> None:
    """Neither the scan connection nor DuckDB's default one holds a cache entry after a read.

    The second assertion is what catches ``_scan`` reverting to ``duckdb.sql``: that read would
    leave the private connection untouched and fill the default one's cache instead.
    """
    synthetic_store.write("bars_daily", "SPY", [DEV_DAY - DAY, DEV_DAY])
    synthetic_store.write("bars_daily", "QQQ", [DEV_DAY])

    frame = load_panel("bars_daily", end=DEV_DAY, settings=synthetic_store.settings)

    assert len(frame) == 3
    query = "SELECT path FROM duckdb_external_file_cache()"
    assert store._scan_connection().sql(query).fetchall() == []
    assert duckdb.default_connection().sql(query).fetchall() == []


def test_load_panel_returns_the_same_frame(synthetic_store) -> None:
    """Pinned to the frame ``load_panel`` returned on ``main`` before the change, dtypes and order
    included: the connection ``_scan`` reads through alters no read result."""
    synthetic_store.write("bars_daily", "SPY", [DEV_DAY - DAY, DEV_DAY])
    synthetic_store.write("bars_daily", "QQQ", [DEV_DAY])

    frame = load_panel("bars_daily", end=DEV_DAY, settings=synthetic_store.settings)

    days = [DEV_DAY, DEV_DAY - DAY, DEV_DAY]
    expected = pd.DataFrame(
        {
            "symbol": pd.Series(["QQQ", "SPY", "SPY"], dtype="str"),
            "ts": pd.Series(pd.to_datetime(days), dtype="datetime64[us]").dt.tz_localize("UTC"),
            "as_of": pd.Series(pd.to_datetime(days), dtype="datetime64[us]"),
            "ingested_at": pd.Series(
                [pd.Timestamp("2025-01-01", tz="UTC")] * 3, dtype="datetime64[us, UTC]"
            ),
        }
    )
    pd.testing.assert_frame_equal(frame, expected)
