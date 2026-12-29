from __future__ import annotations

import datetime as dt
import gzip
import json
from pathlib import Path

import pytest
from fixture_transport import FIXTURES, fixture_transport

from volab.errors import ParseRefused, RawOverwrite
from volab.ingest import (
    ARCHIVE_MONTHLY,
    INGEST_FLOOR,
    archive_payload,
    build_raw,
    fetch_source,
)
from volab.paths import Tier
from volab.store import load_panel

JAN = dt.datetime(2026, 1, 5, 12, 0, tzinfo=dt.UTC)
JAN_LATER = dt.datetime(2026, 1, 27, 12, 0, tzinfo=dt.UTC)
FEB = dt.datetime(2026, 2, 3, 12, 0, tzinfo=dt.UTC)


def _archive(store, body: bytes, *, source: str, symbol: str, at: dt.datetime) -> Path | None:
    return archive_payload(
        body,
        source=source,
        symbol=symbol,
        fetched_at=at,
        extension="json",
        source_url=f"https://example.invalid/{source}/{symbol}",
        settings=store.settings,
    )


def test_constants_are_what_the_spec_pins() -> None:
    assert dt.date(2016, 7, 1) == INGEST_FLOOR
    assert frozenset({"cboe_vix", "fred"}) == ARCHIVE_MONTHLY


def test_archive_writes_the_body_untouched(synthetic_store) -> None:
    body = b'{"data": "exactly these bytes"}'

    path = _archive(synthetic_store, body, source="nasdaq_bars", symbol="SPY", at=JAN)

    assert path is not None
    assert gzip.decompress(path.read_bytes()) == body


def test_archive_records_provenance_in_a_sidecar(synthetic_store) -> None:
    path = _archive(synthetic_store, b"{}", source="nasdaq_bars", symbol="SPY", at=JAN)

    assert path is not None
    sidecar = path.with_suffix("").with_suffix(".meta.json")
    meta = json.loads(sidecar.read_text())
    assert meta["source"] == "nasdaq_bars"
    assert meta["symbol"] == "SPY"
    assert meta["fetched_at"] == JAN.isoformat()
    # Recorded from the caller, not rebuilt here: a bars URL carries the date range it asked
    # for, which cannot be recovered afterwards.
    assert meta["source_url"] == "https://example.invalid/nasdaq_bars/SPY"


def test_archive_is_not_month_limited_for_a_trailing_window_source(synthetic_store) -> None:
    """Twice in one month is fine for Nasdaq, as long as the window actually moved.

    Each payload of a trailing-window source holds sessions later ones will have lost, so the
    monthly rule must not apply here. Identical bytes are skipped separately -- see
    test_archive_skips_a_body_identical_to_the_newest_payload.
    """
    first = _archive(synthetic_store, b'{"window": 1}', source="nasdaq_bars", symbol="SPY", at=JAN)
    second = _archive(
        synthetic_store, b'{"window": 2}', source="nasdaq_bars", symbol="SPY", at=JAN_LATER
    )

    assert first is not None and second is not None
    assert first != second


def test_archive_skips_a_full_history_source_twice_in_one_month(synthetic_store) -> None:
    first = _archive(synthetic_store, b"a", source="cboe_vix", symbol="VIX", at=JAN)
    second = _archive(synthetic_store, b"b", source="cboe_vix", symbol="VIX", at=JAN_LATER)
    third = _archive(synthetic_store, b"c", source="cboe_vix", symbol="VIX", at=FEB)

    assert first is not None
    assert second is None, "a second payload in the same month subsumes nothing new"
    assert third is not None, "a new month gets its own vintage"


def test_archive_never_rewrites_an_existing_payload(synthetic_store) -> None:
    _archive(synthetic_store, b"first", source="nasdaq_bars", symbol="SPY", at=JAN)

    with pytest.raises(RawOverwrite, match="already exists"):
        _archive(synthetic_store, b"second", source="nasdaq_bars", symbol="SPY", at=JAN)


def _seed(store, fixture: str, *, source: str, symbol: str, at: dt.datetime = JAN) -> None:
    archive_payload(
        (FIXTURES / fixture).read_bytes(),
        source=source,
        symbol=symbol,
        fetched_at=at,
        extension="json" if fixture.endswith("json") else "csv",
        source_url=f"https://example.invalid/{source}/{symbol}",
        settings=store.settings,
    )


def test_build_raw_replays_an_archived_payload_with_no_network(synthetic_store) -> None:
    _seed(synthetic_store, "nasdaq_bars_spy.json", source="nasdaq_bars", symbol="SPY")

    written = build_raw(
        "nasdaq_bars",
        symbols=["SPY"],
        settings=synthetic_store.settings,
    )

    assert written == 3, "one partition per session, per the write path's contract"
    frame = load_panel(
        "nasdaq_bars",
        symbols=["SPY"],
        end=dt.date(2023, 6, 20),
        tier=Tier.RAW,
        settings=synthetic_store.settings,
    )
    assert len(frame) == 3


def test_build_raw_writes_one_partition_per_as_of(synthetic_store) -> None:
    _seed(synthetic_store, "nasdaq_bars_spy.json", source="nasdaq_bars", symbol="SPY")

    build_raw(
        "nasdaq_bars",
        symbols=["SPY"],
        settings=synthetic_store.settings,
    )

    root = synthetic_store.settings.storage_root / "raw" / "nasdaq_bars" / "SPY"
    assert sorted(p.name for p in root.iterdir()) == [
        "date=2023-06-15",
        "date=2023-06-16",
        "date=2023-06-20",
    ]


def test_build_raw_drops_rows_before_the_ingest_floor(synthetic_store) -> None:
    _seed(synthetic_store, "nasdaq_bars_before_floor.json", source="nasdaq_bars", symbol="SPY")

    written = build_raw(
        "nasdaq_bars",
        symbols=["SPY"],
        settings=synthetic_store.settings,
    )

    assert written == 1, "2016-06-30 is before the floor; 2016-07-01 is not"
    root = synthetic_store.settings.storage_root / "raw" / "nasdaq_bars" / "SPY"
    assert [p.name for p in root.iterdir()] == ["date=2016-07-01"]


def test_build_raw_skips_partitions_it_already_wrote(synthetic_store) -> None:
    """Resumability. write_raw refuses to overwrite, so a second pass must skip, not raise."""
    _seed(synthetic_store, "nasdaq_bars_spy.json", source="nasdaq_bars", symbol="SPY")
    first = build_raw(
        "nasdaq_bars",
        symbols=["SPY"],
        settings=synthetic_store.settings,
    )

    second = build_raw(
        "nasdaq_bars",
        symbols=["SPY"],
        settings=synthetic_store.settings,
    )

    assert first == 3
    assert second == 0, "every partition already existed"


def test_build_raw_without_an_archive_writes_nothing(synthetic_store) -> None:
    assert (
        build_raw(
            "nasdaq_bars",
            symbols=["SPY"],
            settings=synthetic_store.settings,
        )
        == 0
    )


def test_archive_rejects_a_naive_fetched_at(synthetic_store) -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        archive_payload(
            b"{}",
            source="nasdaq_bars",
            symbol="SPY",
            fetched_at=dt.datetime(2026, 1, 5, 12, 0),
            extension="json",
            source_url="https://example.invalid/x",
            settings=synthetic_store.settings,
        )


def test_fetch_source_archives_exactly_the_transport_bytes(synthetic_store) -> None:
    body = (FIXTURES / "nasdaq_bars_spy.json").read_bytes()

    path = fetch_source(
        "nasdaq_bars",
        "SPY",
        transport=fixture_transport("nasdaq_bars_spy.json"),
        fetched_at=JAN,
        settings=synthetic_store.settings,
    )

    assert path is not None
    assert gzip.decompress(path.read_bytes()) == body


def test_fetch_source_refuses_to_archive_an_unparseable_body(synthetic_store) -> None:
    """A bad response must never reach the append-only archive.

    build_raw replays every payload for a symbol, so one unparseable body archived here would
    abort that replay permanently, taking every later valid payload down with it.
    """

    def error_page(url: str) -> bytes:
        return b"<html><body>403 Forbidden</body></html>"

    with pytest.raises(ParseRefused):
        fetch_source(
            "nasdaq_bars",
            "SPY",
            transport=error_page,
            fetched_at=JAN,
            settings=synthetic_store.settings,
        )

    root = synthetic_store.settings.storage_root / "vendor_payloads"
    assert list(root.rglob("*.gz")) == [], "nothing may be archived when parsing failed"


_BAR = '{"date":"06/16/2023","close":"%s","volume":"1","open":"1","high":"1","low":"1"}'
_EMPTY_OR_UNREADABLE = [
    pytest.param("fred", "BAA10Y", b"observation_date,BAA10Y\n", id="fred-header-only"),
    pytest.param(
        "fred", "BAA10Y", b"observation_date,BAA10Y\n2023-06-15,nan\n", id="fred-nan-value"
    ),
    pytest.param("cboe_vix", "VIX", b"DATE,OPEN,HIGH,LOW,CLOSE\r\n", id="cboe-header-only"),
    pytest.param("nasdaq_bars", "SPY", b"{}", id="nasdaq-empty-object"),
    pytest.param(
        "nasdaq_bars",
        "SPY",
        b'{"data":null,"message":null,"status":{"rCode":200}}',
        id="nasdaq-null-data",
    ),
    pytest.param(
        "nasdaq_bars",
        "SPY",
        ('{"data":{"tradesTable":{"rows":[%s]}},"status":{"rCode":200}}' % (_BAR % "N/A")).encode(),
        id="nasdaq-close-not-a-number",
    ),
]


@pytest.mark.parametrize(("source", "symbol", "body"), _EMPTY_OR_UNREADABLE)
def test_fetch_source_refuses_an_empty_or_non_numeric_response(
    synthetic_store, source: str, symbol: str, body: bytes
) -> None:
    """A body that parses but carries no rows, or a close/value that is not a finite number.

    Archived, it would be permanent: an empty one takes a monthly source's slot so the real data
    is never fetched that month, and a non-numeric close makes curation raise on every rebuild.
    """
    with pytest.raises(ParseRefused):
        fetch_source(
            source,
            symbol,
            transport=lambda url: body,
            fetched_at=JAN,
            settings=synthetic_store.settings,
        )

    root = synthetic_store.settings.storage_root / "vendor_payloads"
    assert list(root.rglob("*.gz")) == [], "nothing may be archived when the body was refused"


def test_a_refused_fetch_leaves_the_month_slot_free(synthetic_store) -> None:
    with pytest.raises(ParseRefused):
        fetch_source(
            "fred",
            "BAA10Y",
            transport=lambda url: b"observation_date,BAA10Y\n",
            fetched_at=JAN,
            settings=synthetic_store.settings,
        )

    path = fetch_source(
        "fred",
        "BAA10Y",
        transport=fixture_transport("fred_baa10y.csv"),
        fetched_at=JAN_LATER,
        settings=synthetic_store.settings,
    )
    assert path is not None


def test_fetch_source_still_archives_an_empty_dividends_body(synthetic_store) -> None:
    """Nasdaq's dividends endpoint returns no rows for SPY and IWM: normal, not an error."""
    path = fetch_source(
        "nasdaq_dividends",
        "SPY",
        transport=fixture_transport("nasdaq_dividends_empty.json"),
        fetched_at=JAN,
        settings=synthetic_store.settings,
    )

    assert path is not None


_VIX = (FIXTURES / "cboe_vix.csv").read_bytes()
# A later same-month VIX body: 2023-06-20 revised, and 2023-06-21 added.
_VIX_LATER = _VIX.replace(b"14.350000", b"99.000000") + b"06/21/2023,15,15,15,15.5\r\n"


def _gz(store, tree: str) -> list[Path]:
    return sorted((store.settings.storage_root / tree).rglob("*.gz"))


def test_fetch_source_caches_a_taken_month_outside_the_archive(synthetic_store) -> None:
    """A taken month still fetches, so the daily job has fresh rows; git keeps one a month."""
    _seed(synthetic_store, "cboe_vix.csv", source="cboe_vix", symbol="VIX", at=JAN)
    committed = _gz(synthetic_store, "vendor_payloads")

    path = fetch_source(
        "cboe_vix",
        "VIX",
        transport=lambda url: _VIX_LATER,
        fetched_at=JAN_LATER,
        settings=synthetic_store.settings,
    )

    assert path is not None
    live = synthetic_store.settings.storage_root / "live_payloads" / "cboe_vix" / "VIX"
    assert path.parent == live
    assert gzip.decompress(path.read_bytes()) == _VIX_LATER
    assert path.with_suffix("").with_suffix(".meta.json").is_file()
    assert _gz(synthetic_store, "vendor_payloads") == committed, "the committed month is untouched"


def test_fetch_source_caches_nothing_for_a_body_already_held(synthetic_store) -> None:
    _seed(synthetic_store, "cboe_vix.csv", source="cboe_vix", symbol="VIX", at=JAN)

    def fetch(body: bytes, at: dt.datetime) -> Path | None:
        return fetch_source(
            "cboe_vix",
            "VIX",
            transport=lambda url: body,
            fetched_at=at,
            settings=synthetic_store.settings,
        )

    assert fetch(_VIX, JAN + dt.timedelta(days=1)) is None, "identical to the committed payload"
    assert fetch(_VIX_LATER, JAN_LATER) is not None
    assert fetch(_VIX_LATER, JAN_LATER + dt.timedelta(days=1)) is None, "identical to the cache"
    assert len(_gz(synthetic_store, "live_payloads")) == 1
    assert len(_gz(synthetic_store, "vendor_payloads")) == 1


def test_fetch_source_refuses_a_bad_body_for_a_taken_month(synthetic_store) -> None:
    _seed(synthetic_store, "cboe_vix.csv", source="cboe_vix", symbol="VIX", at=JAN)

    with pytest.raises(ParseRefused):
        fetch_source(
            "cboe_vix",
            "VIX",
            transport=lambda url: b"DATE,OPEN,HIGH,LOW,CLOSE\r\n",
            fetched_at=JAN_LATER,
            settings=synthetic_store.settings,
        )

    assert _gz(synthetic_store, "live_payloads") == []
    assert len(_gz(synthetic_store, "vendor_payloads")) == 1


def test_build_raw_lets_the_cache_add_only_sessions_the_archive_lacks(synthetic_store) -> None:
    """The committed vintage is older, so it owns every session it carries, revised or not."""
    _seed(synthetic_store, "cboe_vix.csv", source="cboe_vix", symbol="VIX", at=JAN)
    fetch_source(
        "cboe_vix",
        "VIX",
        transport=lambda url: _VIX_LATER,
        fetched_at=JAN_LATER,
        settings=synthetic_store.settings,
    )

    written = build_raw("cboe_vix", symbols=["VIX"], settings=synthetic_store.settings)

    assert written == 4
    frame = load_panel(
        "cboe_vix",
        symbols=["VIX"],
        end=dt.date(2023, 6, 21),
        tier=Tier.RAW,
        settings=synthetic_store.settings,
    )
    close = {row.as_of.date(): float(row.close) for row in frame.itertuples()}
    assert close[dt.date(2023, 6, 20)] == 14.35, "the committed payload's value, not the cache's"
    assert close[dt.date(2023, 6, 21)] == 15.5, "a session only the cache carries"


def test_build_raw_later_vintage_adds_only_sessions_the_earlier_one_lacked(
    synthetic_store,
) -> None:
    """Oldest payload wins each partition; a later one contributes only what is new."""
    _seed(
        synthetic_store, "nasdaq_bars_before_floor.json", source="nasdaq_bars", symbol="SPY", at=JAN
    )
    first = build_raw("nasdaq_bars", symbols=["SPY"], settings=synthetic_store.settings)

    _seed(synthetic_store, "nasdaq_bars_spy.json", source="nasdaq_bars", symbol="SPY", at=FEB)
    second = build_raw("nasdaq_bars", symbols=["SPY"], settings=synthetic_store.settings)

    assert first == 1, "only 2016-07-01 survives the floor"
    assert second == 3, "the 2023 sessions are new; nothing is rewritten"
    root = synthetic_store.settings.storage_root / "raw" / "nasdaq_bars" / "SPY"
    assert sorted(p.name for p in root.iterdir()) == [
        "date=2016-07-01",
        "date=2023-06-15",
        "date=2023-06-16",
        "date=2023-06-20",
    ]


def test_archive_skips_a_body_identical_to_the_newest_payload(synthetic_store) -> None:
    """Two fetches of a trailing window on one day see the same bytes; store one.

    The archive is committed, so a redundant copy costs git history forever and buys nothing.
    """
    first = _archive(synthetic_store, b"same bytes", source="nasdaq_bars", symbol="SPY", at=JAN)
    second = _archive(
        synthetic_store, b"same bytes", source="nasdaq_bars", symbol="SPY", at=JAN_LATER
    )
    third = _archive(
        synthetic_store, b"different bytes", source="nasdaq_bars", symbol="SPY", at=FEB
    )

    assert first is not None
    assert second is None, "identical content adds nothing"
    assert third is not None, "a genuinely new window has different bytes"
