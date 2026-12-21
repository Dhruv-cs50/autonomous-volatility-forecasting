"""B1 -- the option-chain mirror: its manifest, its coverage, and the MFIV series derived from it.

Plan ``docs/superpowers/plans/2026-12-15-option-implied-variance-b1.md`` tasks 1 and 3. Three
subcommands:

    python tools/option_mirror.py manifest --mirror PATH   # writes docs/option-mirror-manifest.json
    python tools/option_mirror.py look --mirror PATH       # prints the coverage table
    python tools/option_mirror.py derive --mirror PATH     # archives the MFIV payloads

``derive`` archives one CSV payload per ``(symbol, horizon)`` under the **gitignored**
``data/vendor_payloads/option_mfiv/`` (R270). From there ``python -m volab.ingest build-raw`` and
``curate`` take them like any Cboe series. Its only read of the volab store is ``DTB3`` through
``load_exogenous``, ended at ``dev_end``.

**The mirror is untrusted downloaded data.** It lives in its own directory outside the repository.
Only its ``*.parquet`` files are read, only through DuckDB, one symbol-year at a time and one month
of that year in memory at once; nothing in it is executed. ``git rev-parse`` reads the clone's own
metadata, which git wrote locally. Nothing derived from the mirror is written anywhere but
stdout, the manifest of hashes and ``derive``'s gitignored payloads. This is the one probe
``tests/test_import_discipline.py`` lets import ``duckdb`` (R270); ``src/volab`` never does.

The coverage figures are what Dhruv decides h=1 and ``MIN_STRIKES`` from. "Usable strikes" is
``volab.ingest.option_mfiv.usable_strikes``, the very count ``MIN_STRIKES`` gates, at rate 0 (the
rate moves the forward by e^{rτ} times a near-zero |C - P| and nothing else here).
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import statistics
import subprocess
import sys
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from zoneinfo import ZoneInfo

import duckdb
import pandas as pd

from volab.config import load_settings
from volab.features.build import B1_HORIZONS, MFIV_SERIES, RATE_SERIES, VALUE_COLUMN
from volab.ingest import INGEST_FLOOR, archive_payload
from volab.ingest.curate import FRED_DATASET
from volab.ingest.option_mfiv import (
    bracketing_expiries,
    mfiv,
    payload_body,
    to_vix_points,
    usable_strikes,
)
from volab.panel import as_of_dates, load_exogenous
from volab.sessions import get_calendar, nth_session_after, sessions_between

MIRROR_URL = "https://github.com/anahatsingh-ui/options-dataset-hist"
REPO = Path(__file__).resolve().parents[1]
MANIFEST = REPO / "docs" / "option-mirror-manifest.json"
# B1 dropped h=1 (R270); the report still measures it, as the table the decision cites did.
HORIZONS = (1, 5, 22, 66)
SYMBOLS = ("SPY", "QQQ", "IWM")
YEARS = tuple(range(2016, 2026))
# Candidate MIN_STRIKES values the report shows a usable share for.
THRESHOLDS = (5, 10, 15, 20, 30)
_NEW_YORK = ZoneInfo("America/New_York")
_COLUMNS = (
    "CAST(date AS DATE) AS date, CAST(expiration AS DATE) AS expiration, "
    "CAST(strike AS DOUBLE) AS strike, lower(CAST(type AS VARCHAR)) AS type, "
    "CAST(bid AS DOUBLE) AS bid, CAST(ask AS DOUBLE) AS ask"
)


def manifest(mirror: Path) -> dict:
    """URL, cloned commit, time written, and the SHA-256 of every ``*.parquet`` file."""
    commit = subprocess.run(
        ["git", "-C", str(mirror), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()
    files = {}
    for path in sorted(mirror.rglob("*.parquet")):
        rel = path.relative_to(mirror)
        if ".git" in rel.parts:
            continue
        with path.open("rb") as handle:
            files[rel.as_posix()] = hashlib.file_digest(handle, "sha256").hexdigest()
    return {
        "url": MIRROR_URL,
        "commit": commit,
        "fetched_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "files": files,
    }


def _verified_commit(mirror: Path) -> str:
    """The mirror's commit, once it and every file hash equal the committed manifest's."""
    found, committed = manifest(mirror), json.loads(MANIFEST.read_text())
    differs = [] if found["commit"] == committed["commit"] else ["commit"]
    names = found["files"].keys() | committed["files"].keys()
    differs += sorted(n for n in names if found["files"].get(n) != committed["files"].get(n))
    if differs:
        raise SystemExit(f"{mirror} is not the mirror {MANIFEST} records; differs in {differs}")
    return str(found["commit"])


def _close(day: dt.date) -> dt.datetime:
    return dt.datetime.combine(day, dt.time(16), tzinfo=_NEW_YORK)


def _months(path: Path, year: int) -> Iterator[pd.DataFrame]:
    """The symbol-year's chain rows, one month at a time, only the columns MFIV reads."""
    con = duckdb.connect()
    con.execute("SET memory_limit = '1GB'")
    con.execute("SET threads = 2")
    for month in range(1, 13):
        start = dt.date(year, month, 1)
        end = dt.date(year + month // 12, month % 12 + 1, 1)
        frame = con.execute(
            f"SELECT {_COLUMNS} FROM read_parquet(?) "
            "WHERE CAST(date AS DATE) >= ? AND CAST(date AS DATE) < ?",
            [str(path), start, end],
        ).df()
        if not frame.empty:
            frame["date"] = pd.to_datetime(frame["date"]).dt.date
            frame["expiration"] = pd.to_datetime(frame["expiration"]).dt.date
            yield frame
    con.close()


def _strike_counter(chain: pd.DataFrame, asof: dt.datetime) -> Callable[[dt.date], int]:
    """``usable_strikes`` per expiry of one day's chain, each computed once."""
    counts: dict[dt.date, int] = {}

    def count(expiry: dt.date) -> int:
        if expiry not in counts:
            tau = (_close(expiry) - asof).total_seconds() / 60 / 525_600
            counts[expiry] = usable_strikes(chain[chain["expiration"] == expiry], tau, 0.0)
        return counts[expiry]

    return count


def coverage(mirror: Path, symbol: str, year: int, horizons: tuple[int, ...]) -> dict:
    """Per symbol-year: days, median expiries and usable near-expiry strikes, and per horizon the
    share of days bracketed and the share bracketed with both legs at or above each threshold."""
    calendar = get_calendar(load_settings())
    path = mirror / symbol.lower() / f"options_{year}.parquet"
    expiries: list[int] = []
    near_strikes: list[int] = []
    bracketed = {h: 0 for h in horizons}
    usable = {h: {m: 0 for m in THRESHOLDS} for h in horizons}
    for month in _months(path, year):
        for day, chain in month.groupby("date"):
            asof = _close(day)
            count = _strike_counter(chain, asof)
            live = sorted(e for e in chain["expiration"].unique() if e > day)
            expiries.append(len(live))
            near_strikes.append(count(live[0]) if live else 0)
            for h in horizons:
                pair = bracketing_expiries(live, asof, _close(nth_session_after(calendar, day, h)))
                if pair is None:
                    continue
                bracketed[h] += 1
                legs = min(count(pair[0][0]), count(pair[1][0]))
                for m in THRESHOLDS:
                    usable[h][m] += legs >= m
    days = len(expiries)
    share = (lambda n: n / days) if days else (lambda n: 0.0)
    return {
        "days": days,
        "median_expiries": statistics.median(expiries) if days else 0,
        "median_usable_strikes": statistics.median(near_strikes) if days else 0,
        "bracketed_share": {h: share(bracketed[h]) for h in horizons},
        "usable_share": {h: {m: share(usable[h][m]) for m in THRESHOLDS} for h in horizons},
    }


def derive(
    mirror: Path,
    symbol: str,
    horizons: tuple[int, ...],
    rates: pd.Series,
    sessions: Sequence[dt.date],
) -> dict[int, pd.Series]:
    """MFIV in VIX points per horizon, indexed by ``sessions``; null where it cannot be computed.

    The value for session ``d`` reads only ``d``'s chain, and the latest rate (percent, indexed by
    ``as_of``) with ``as_of <= d``. Null when ``d`` has no chain rows, no rate is known yet, no
    pair of expiries brackets ``h`` sessions ahead, or a leg has too few strikes. Nothing is filled.
    Chain years outside ``sessions`` are never read.
    """
    calendar = get_calendar(load_settings())
    known = rates.dropna().sort_index()
    out = {h: pd.Series(float("nan"), index=list(sessions), dtype="float64") for h in horizons}
    wanted = set(sessions)
    for year in sorted({day.year for day in sessions}):
        path = mirror / symbol.lower() / f"options_{year}.parquet"
        if not path.is_file():
            continue
        for month in _months(path, year):
            for day, chain in month.groupby("date"):
                prior = known[known.index <= day]
                if day not in wanted or prior.empty:
                    continue
                rate = float(prior.iloc[-1]) / 100
                asof = _close(day)
                for h in horizons:
                    target = _close(nth_session_after(calendar, day, h))
                    sigma2 = mfiv(chain, asof, target, rate)
                    if sigma2 is not None:
                        out[h][day] = to_vix_points(sigma2)
    return out


def _derive(mirror: Path, symbols: Sequence[str]) -> None:
    settings = load_settings()
    end = settings.splits.dev_end
    frame = load_exogenous(settings, FRED_DATASET, (RATE_SERIES,), VALUE_COLUMN, end=end)
    if frame is None:
        raise SystemExit(f"{RATE_SERIES} is not in the store; fetch, build-raw and curate it first")
    # The store hands ``as_of`` back as datetime64; ``derive`` compares it with dates.
    rates = frame.set_index(as_of_dates(frame))[VALUE_COLUMN]
    sessions = sessions_between(get_calendar(settings), INGEST_FLOOR, end)
    commit = _verified_commit(mirror)
    stamp = dt.datetime.now(dt.UTC)
    for symbol in symbols:
        for h, values in derive(mirror, symbol, B1_HORIZONS, rates, sessions).items():
            name = MFIV_SERIES[(symbol, h)]
            path = archive_payload(
                payload_body(name, values),
                source="option_mfiv",
                symbol=name,
                fetched_at=stamp,
                extension="csv",
                source_url=f"derived://{MIRROR_URL}@{commit}",
                settings=settings,
            )
            kept = int(values.notna().sum())
            print(f"{name}\t{kept}/{len(values)} sessions\t{path or 'nothing new'}", flush=True)


def _look(mirror: Path, symbols: Sequence[str], years: Sequence[int]) -> None:
    header = ["sym", "year", "days", "exp", "strk"]
    header += [f"br_h{h}" for h in HORIZONS]
    header += [f"h{h}>={m}" for h in HORIZONS for m in THRESHOLDS]
    print("\t".join(header))
    for symbol in symbols:
        for year in years:
            r = coverage(mirror, symbol, year, HORIZONS)
            row = [symbol, str(year), str(r["days"])]
            row += [f"{r['median_expiries']:g}", f"{r['median_usable_strikes']:g}"]
            row += [f"{r['bracketed_share'][h]:.2f}" for h in HORIZONS]
            row += [f"{r['usable_share'][h][m]:.2f}" for h in HORIZONS for m in THRESHOLDS]
            print("\t".join(row), flush=True)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    made = sub.add_parser("manifest", help="write docs/option-mirror-manifest.json")
    made.add_argument("--mirror", type=Path, required=True)
    look = sub.add_parser("look", help="print the coverage table")
    look.add_argument("--mirror", type=Path, required=True)
    look.add_argument("--symbols", nargs="+", default=list(SYMBOLS))
    look.add_argument("--years", nargs="+", type=int, default=list(YEARS))
    made = sub.add_parser("derive", help="archive the MFIV payloads (gitignored)")
    made.add_argument("--mirror", type=Path, required=True)
    made.add_argument("--symbols", nargs="+", default=list(SYMBOLS))
    args = parser.parse_args(argv)
    if args.command == "derive":
        _derive(args.mirror, args.symbols)
    elif args.command == "manifest":
        MANIFEST.write_text(json.dumps(manifest(args.mirror), indent=2, sort_keys=True) + "\n")
        print(f"wrote {MANIFEST.relative_to(REPO)}", file=sys.stderr)
    else:
        _look(args.mirror, args.symbols, args.years)


if __name__ == "__main__":
    main()
