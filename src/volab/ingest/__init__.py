"""Ingestion: fetch vendor payloads, archive them, and replay them into immutable raw Parquet.

Three stages, deliberately separate:

1. **fetch** -- a ``Transport`` call plus parsing, in ``bars``, ``vix`` and ``fred``. No file is
   written and no Parquet is touched; these return DataFrames.
2. **archive** -- ``archive_payload`` stores the untouched response body under
   ``data/vendor_payloads/<source>/<symbol>/``, one immutable gzip file per payload, with a
   sidecar recording its provenance. This tree is committed, because Nasdaq's endpoint serves
   only a trailing ten-year window and a session that falls out of it cannot be refetched at
   any price. The archive is therefore the only thing that makes a rebuild possible.
   A source in ``ARCHIVE_MONTHLY`` keeps one committed payload a month. A later fetch in a taken
   month lands in ``data/live_payloads/<source>/<symbol>/`` instead: the same files, gitignored,
   so the daily job has fresh rows mid-month without a daily vintage in git. The cache is
   local-only, so a fresh clone forecasts mid-month only after its own fetch.
3. **build_raw** -- replays payloads from both trees into raw Parquet through ``store.write_raw``.

Nothing here imports pyarrow or duckdb. Writes go through the store, which is the only module
permitted to touch Parquet, and the import ratchet fails the build if that ever stops being true.

Two properties worth naming, because they are what make a half-finished backfill safe:

- ``build_raw`` **groups by** ``as_of`` **and writes one partition per session**, because
  ``write_raw`` validates that every row's ``as_of`` equals the single partition it is given.
- ``build_raw`` **skips** a partition that already exists rather than letting ``write_raw``
  refuse it. Raw is immutable, so without the skip a backfill of thousands of partitions
  interrupted halfway could never be resumed.
"""

from __future__ import annotations

import datetime as dt
import gzip
import json
import os
import tempfile
from collections.abc import Sequence
from pathlib import Path

import pandas as pd

from volab.config import Settings, load_settings
from volab.errors import ParseRefused, RawOverwrite
from volab.ingest import bars, fred, option_mfiv, vix
from volab.ingest._http import Transport, default_transport
from volab.ingest.curate import _to_float
from volab.paths import Tier, validate_segment
from volab.sessions import get_calendar
from volab.store import write_raw

__all__ = [
    "ARCHIVE_MONTHLY",
    "DERIVED_SOURCES",
    "INGEST_FLOOR",
    "LIVE_PAYLOAD_DIRECTORY",
    "PAYLOAD_DIRECTORY",
    "SOURCES",
    "Transport",
    "archive_payload",
    "build_raw",
    "default_transport",
    "fetch_source",
]

# The store's inception. Earlier rows are dropped. The bars window's floor is a trailing ten
# years -- 2016-10-20 as of 2026-10-21, and it moves forward a session a day -- and the longest
# trailing window any Phase 1 feature uses is 66 sessions. 2016-07-01 sits 77 sessions before
# that floor: more warmup than 66 needs, with room for the floor to drift.
INGEST_FLOOR: dt.date = dt.date(2016, 7, 1)

# Sources that serve their FULL history on every request. One payload subsumes every earlier
# one, so archiving each daily fetch would add ~194 MB a year of almost entirely redundant data.
# At most one committed payload per series per calendar month, which still leaves a monthly
# vintage trail. Later fetches that month go to the gitignored LIVE_PAYLOAD_DIRECTORY, local-only.
ARCHIVE_MONTHLY: frozenset[str] = frozenset({"cboe_vix", "fred"})

PAYLOAD_DIRECTORY = "vendor_payloads"
LIVE_PAYLOAD_DIRECTORY = "live_payloads"
_STAMP = "%Y%m%dT%H%M%SZ"

# ``option_mfiv`` is derived, not fetched: ``tools/option_mirror.py derive`` archives it, under a
# gitignored folder (R270), and ``fetch_source`` refuses it.
SOURCES: tuple[str, ...] = ("nasdaq_bars", "nasdaq_dividends", "cboe_vix", "fred", "option_mfiv")
DERIVED_SOURCES: frozenset[str] = frozenset({"option_mfiv"})

# The column curation reads strictly, per fetched source. A source listed here must also return
# rows: an empty body would otherwise take a monthly slot or be reported as a successful fetch.
# ``nasdaq_dividends`` is absent because SPY and IWM legitimately return no rows.
_VALUE_COLUMN: dict[str, str] = {"nasdaq_bars": "close", "cboe_vix": "close", "fred": "value"}


def _payload_root(
    settings: Settings, source: str, symbol: str, tree: str = PAYLOAD_DIRECTORY
) -> Path:
    return (
        settings.storage_root
        / tree
        / validate_segment("source", source)
        / validate_segment("symbol", symbol)
    )


def monthly_slot_taken(
    settings: Settings, source: str, symbol: str, fetched_at: dt.datetime
) -> bool:
    """Whether a full-history source already holds a payload for ``fetched_at``'s month.

    Checked before fetching as well as before archiving, so a skipped month does not download a
    vendor's entire history only to discard it.
    """
    if source not in ARCHIVE_MONTHLY:
        return False
    directory = _payload_root(settings, source, symbol)
    if not directory.is_dir():
        return False
    prefix = fetched_at.astimezone(dt.UTC).strftime("%Y%m")
    return any(entry.name.startswith(prefix) for entry in directory.glob("*.gz"))


def _payloads(settings: Settings, source: str, symbol: str, *trees: str) -> list[Path]:
    """Every payload held under ``trees`` for this source and symbol, oldest stamp first.

    Sorted by file name, which is the stamp; the sort is stable, so on a tie the tree listed
    first comes first.
    """
    found: list[Path] = []
    for tree in trees:
        directory = _payload_root(settings, source, symbol, tree)
        if directory.is_dir():
            found.extend(sorted(directory.glob("*.gz")))
    return sorted(found, key=lambda path: path.name)


def body_already_archived(
    settings: Settings,
    source: str,
    symbol: str,
    body: bytes,
    trees: tuple[str, ...] = (PAYLOAD_DIRECTORY,),
) -> bool:
    """Whether ``body`` is byte-identical to the newest payload already held.

    A trailing-window source is archived on every fetch, because each payload holds sessions
    later ones will have lost. But two fetches on the same day see the *same* window, and this
    archive is committed to git, so storing a second identical copy costs history forever and
    buys nothing. Compared by content rather than by date so the rule needs no per-source
    calendar: a genuinely new window has different bytes.
    """
    existing = _payloads(settings, source, symbol, *trees)
    return bool(existing) and gzip.decompress(existing[-1].read_bytes()) == body


def _atomic_write(path: Path, data: bytes) -> None:
    """Write ``data`` to ``path`` through a temp file in the same directory, then rename.

    The archive is append-only and committed, so a truncated file is permanent: it would make
    every later ``build_raw`` for that source and symbol fail on decompression, and for a
    monthly source it would occupy the month's slot. ``store._write`` guards its Parquet writes
    the same way, for the same reason.
    """
    # Suffix ".tmp", never the payload's own ".gz": build_raw and the dedupe check both glob
    # "*.gz", pathlib's glob matches dotfiles, and a temp named ".tmp-X.gz" left by a hard kill --
    # where the cleanup below never runs -- would be replayed as a payload, crash on its
    # unparseable timestamp, and be committable besides.
    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".tmp")
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def archive_payload(
    body: bytes,
    *,
    source: str,
    symbol: str,
    fetched_at: dt.datetime,
    extension: str,
    source_url: str,
    settings: Settings | None = None,
    live: bool = False,
) -> Path | None:
    """Store ``body`` untouched and return its path, or ``None`` if this month already has one.

    ``source_url`` is **recorded, not reconstructed**: the caller passes the URL it actually
    requested, which for a bars fetch carries the date range it asked for. Rebuilding it here
    would defeat the sidecar's purpose, because that range cannot be recovered afterwards.

    Returns ``None`` when there is nothing new to store: a source in ``ARCHIVE_MONTHLY`` whose
    month is already taken, or a body byte-identical to the newest payload already held. Refuses
    to rewrite an existing payload: the archive is append-only.

    ``live=True`` writes to the gitignored ``LIVE_PAYLOAD_DIRECTORY`` instead, with no monthly
    limit, and skips a body identical to the newest payload in either tree. ``fetch_source``
    uses it for a monthly source whose month is taken.
    """
    if fetched_at.tzinfo is None:
        raise ValueError(f"fetched_at must be timezone-aware, got {fetched_at!r}")
    resolved = load_settings() if settings is None else settings
    stamp = fetched_at.astimezone(dt.UTC)
    trees = (PAYLOAD_DIRECTORY, LIVE_PAYLOAD_DIRECTORY) if live else (PAYLOAD_DIRECTORY,)
    if not live and monthly_slot_taken(resolved, source, symbol, stamp):
        return None
    if body_already_archived(resolved, source, symbol, body, trees):
        return None

    directory = _payload_root(resolved, source, symbol, trees[-1])
    path = directory / f"{stamp.strftime(_STAMP)}.{extension}.gz"
    if path.exists():
        raise RawOverwrite(
            f"{path} already exists; the payload archive is append-only, and two fetches of one "
            "source and symbol inside a second collide on the filename stamp"
        )
    directory.mkdir(parents=True, exist_ok=True)
    # The sidecar lands first and the body second, so the only partial state a crash can leave is
    # a sidecar with no payload -- and ``build_raw`` globs ``*.gz``, so it ignores one.
    sidecar = path.with_suffix("").with_suffix(".meta.json")
    _atomic_write(
        sidecar,
        (
            json.dumps(
                {
                    "source": source,
                    "symbol": symbol,
                    "fetched_at": fetched_at.isoformat(),
                    "source_url": source_url,
                },
                indent=2,
            )
            + "\n"
        ).encode("utf-8"),
    )
    # mtime=0 so an identical body always produces identical bytes: a committed archive should
    # not show a diff just because it was re-gzipped.
    _atomic_write(path, gzip.compress(body, mtime=0))
    return path


def _url_for(source: str, symbol: str, *, end: dt.date) -> str:
    """The URL to request for a source and symbol.

    ``end`` is passed in rather than read from the clock, so the URL a fetch records is the URL
    that fetch actually requested.
    """
    if source == "nasdaq_bars":
        return bars.bars_url(symbol, start=INGEST_FLOOR, end=end)
    if source == "nasdaq_dividends":
        return bars.dividends_url(symbol)
    if source == "cboe_vix":
        return vix.vix_url(symbol)
    if source == "fred":
        return fred.fred_url(symbol)
    if source in DERIVED_SOURCES:
        raise ValueError(
            f"{source} is derived by tools/option_mirror.py derive and has no URL to fetch"
        )
    raise ValueError(f"unknown source {source!r}; known sources are {list(SOURCES)}")


def _parse(
    source: str,
    body: bytes,
    *,
    symbol: str,
    fetched_at: dt.datetime,
    source_url: str,
    settings: Settings,
) -> pd.DataFrame:
    if source == "nasdaq_bars":
        return bars.parse_bars(body, symbol=symbol, fetched_at=fetched_at, source_url=source_url)
    if source == "nasdaq_dividends":
        return bars.parse_dividends(
            body, symbol=symbol, fetched_at=fetched_at, source_url=source_url
        )
    if source == "cboe_vix":
        return vix.parse_vix(body, symbol=symbol, fetched_at=fetched_at, source_url=source_url)
    if source == "fred":
        return fred.parse_fred(
            body,
            symbol=symbol,
            fetched_at=fetched_at,
            source_url=source_url,
            calendar=get_calendar(settings),
        )
    if source == "option_mfiv":
        return option_mfiv.parse_mfiv(
            body, symbol=symbol, fetched_at=fetched_at, source_url=source_url
        )
    raise ValueError(f"unknown source {source!r}; known sources are {list(SOURCES)}")


def fetch_source(
    source: str,
    symbol: str,
    *,
    transport: Transport = default_transport,
    fetched_at: dt.datetime | None = None,
    settings: Settings | None = None,
) -> Path | None:
    """Fetch one source and symbol and archive the response. Returns the payload path.

    A monthly source whose month is taken still fetches, and the body goes to the gitignored
    live cache rather than the committed archive, so the daily job has fresh rows mid-month.

    Deliberately does not write Parquet: ``build_raw`` does that, from the archive, so a parse
    change never requires refetching data the vendor may no longer serve.
    """
    resolved = load_settings() if settings is None else settings
    stamp = dt.datetime.now(dt.UTC) if fetched_at is None else fetched_at
    live = monthly_slot_taken(resolved, source, symbol, stamp)
    url = _url_for(source, symbol, end=stamp.date())
    body = transport(url)
    # Parsed before it is archived, and the result discarded. The archive is append-only and
    # committed, so an error page or a truncated response would be permanent -- and because
    # build_raw replays every payload for a symbol, one unparseable body would abort that replay
    # for good, taking every later valid payload with it. For a monthly source it would occupy
    # the month's slot as well, and a cached one would break the live replay the same way. This
    # check is what stops a bad response poisoning the archive.
    #
    # Whatever the parser raises becomes ParseRefused, chained to the original: a body can break a
    # parser as a KeyError or an AttributeError as readily as a ValueError, and all of them mean
    # the response arrived and was rejected. Only this call is wrapped -- not the transport above,
    # whose faults mean the fetch did not complete, and not the archive write below.
    #
    # Parsing is not enough on its own: a body with no rows, or a close curation cannot read,
    # parses fine and would be just as permanent. So the column curation reads strictly is checked
    # here with curation's own conversion, and an empty frame is refused where empty is abnormal.
    try:
        frame = _parse(
            source, body, symbol=symbol, fetched_at=stamp, source_url=url, settings=resolved
        )
        column = _VALUE_COLUMN.get(source)
        if column is not None:
            if frame.empty:
                raise ValueError("the response parsed to no rows")
            for value, as_of in zip(frame[column], frame["as_of"], strict=True):
                _to_float(value, column=column, symbol=symbol, as_of=as_of)
    except Exception as exc:
        raise ParseRefused(f"unreadable response from {url}: {type(exc).__name__}: {exc}") from exc
    extension = "json" if source.startswith("nasdaq") else "csv"
    return archive_payload(
        body,
        source=source,
        symbol=symbol,
        fetched_at=stamp,
        extension=extension,
        source_url=url,
        settings=resolved,
        live=live,
    )


def build_raw(
    source: str,
    *,
    symbols: Sequence[str],
    since: dt.date = INGEST_FLOOR,
    settings: Settings | None = None,
) -> int:
    """Replay archived and cached payloads into raw Parquet. Returns the partitions written.

    Reads the archive and writes through the store. It takes no transport and has no path to
    one: replay never touches the network, which is what lets a parse change be re-applied to
    data a vendor may no longer serve.
    """
    resolved = load_settings() if settings is None else settings
    written = 0
    for symbol in symbols:
        # Oldest payload first across both trees, so the earliest vintage to carry a session owns
        # its partition and later payloads -- cached ones included -- only contribute sessions the
        # earlier ones did not have.
        trees = (PAYLOAD_DIRECTORY, LIVE_PAYLOAD_DIRECTORY)
        for payload in _payloads(resolved, source, symbol, *trees):
            fetched_at = dt.datetime.strptime(payload.name.split(".")[0], _STAMP).replace(
                tzinfo=dt.UTC
            )
            sidecar = payload.with_suffix("").with_suffix(".meta.json")
            # A missing sidecar means provenance was never recorded. Say so, rather than
            # fabricating a URL from today's clock that this payload was never fetched from.
            source_url = (
                json.loads(sidecar.read_text())["source_url"]
                if sidecar.is_file()
                else f"archive://{source}/{symbol}/{payload.name}"
            )
            frame = _parse(
                source,
                gzip.decompress(payload.read_bytes()),
                symbol=symbol,
                fetched_at=fetched_at,
                source_url=source_url,
                settings=resolved,
            )
            if frame.empty:
                continue
            frame = frame[frame["as_of"] >= since]
            for as_of, partition in frame.groupby("as_of", sort=True):
                day: dt.date = as_of  # type: ignore[assignment]
                if _raw_exists(resolved, source, symbol, day):
                    continue
                write_raw(
                    partition.reset_index(drop=True),
                    source=source,
                    symbol=symbol,
                    as_of=day,
                    ingested_at=fetched_at,
                    settings=resolved,
                )
                written += 1
    return written


def _raw_exists(settings: Settings, source: str, symbol: str, as_of: dt.date) -> bool:
    """Whether any raw file already occupies this partition.

    Checked rather than catching ``RawOverwrite``, so a resumed backfill is ordinary control
    flow instead of an exception per already-written partition.
    """
    partition = (
        settings.storage_root / Tier.RAW.value / source / symbol / f"date={as_of.isoformat()}"
    )
    return partition.is_dir() and any(partition.glob("*.parquet"))
