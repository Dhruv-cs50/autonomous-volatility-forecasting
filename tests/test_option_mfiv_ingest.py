"""B1 task 3: derived MFIV series stay out of git and enter the store through ingest.

Synthetic data only: a two-date mirror in ``tmp_path`` and the synthetic store.
"""

from __future__ import annotations

import datetime as dt
import gzip
import importlib.util
import json
import math
import subprocess
from pathlib import Path
from types import ModuleType

import pandas as pd
import pytest

from volab.config import load_settings
from volab.features.build import B1_HORIZONS, MFIV_SERIES, RATE_SERIES
from volab.ingest import archive_payload, build_raw, fetch_source
from volab.ingest.curate import curate_fred
from volab.ingest.option_mfiv import mfiv, parse_mfiv, payload_body, to_vix_points
from volab.reveal import canary_keys, expected_looks, plan
from volab.sessions import get_calendar, nth_session_after

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools" / "option_mirror.py"
MONDAY, TUESDAY = dt.date(2024, 1, 8), dt.date(2024, 1, 9)


@pytest.fixture
def tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location("option_mirror", TOOL)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _ncdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _day(day: dt.date, sigma: float) -> pd.DataFrame:
    """Black-Scholes quotes at forward 100 for weekly and monthly expiries out past h=66."""
    rows = []
    expiries = [day + dt.timedelta(days=d) for d in (4, 11, 18, 25, 32, 46, 60, 95, 130)]
    for expiry in expiries:
        tau = (expiry - day).days / 365
        for k in range(60, 141):
            d1 = (math.log(100 / k) + 0.5 * sigma**2 * tau) / (sigma * math.sqrt(tau))
            d2 = d1 - sigma * math.sqrt(tau)
            call = 100 * _ncdf(d1) - k * _ncdf(d2)
            for kind, price in (("call", call), ("put", call - 100 + k)):
                rows.append(
                    {
                        "date": day.isoformat(),
                        "expiration": expiry.isoformat(),
                        "strike": float(k),
                        "type": kind,
                        "bid": round(price, 6),
                        "ask": round(price, 6),
                    }
                )
    return pd.DataFrame(rows)


def _mirror(root: Path, tuesday_sigma: float = 0.30) -> Path:
    frame = pd.concat([_day(MONDAY, 0.20), _day(TUESDAY, tuesday_sigma)])
    (root / "spy").mkdir(parents=True)
    frame.to_parquet(root / "spy" / "options_2024.parquet")
    return root


def _rates(*pairs: tuple[dt.date, float]) -> pd.Series:
    return pd.Series([value for _, value in pairs], index=[day for day, _ in pairs])


def test_derived_payloads_are_ignored_and_untracked() -> None:
    probe = "data/vendor_payloads/option_mfiv/MFIV_SPY_5/x.csv.gz"
    assert subprocess.run(["git", "-C", str(REPO), "check-ignore", "-q", probe]).returncode == 0
    tracked = subprocess.run(
        ["git", "-C", str(REPO), "ls-files", "data/vendor_payloads/option_mfiv"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert tracked == ""
    # The other vendor payloads stay tracked: the rule is narrow.
    fred = "data/vendor_payloads/fred/DGS10/x.csv.gz"
    assert subprocess.run(["git", "-C", str(REPO), "check-ignore", "-q", fred]).returncode == 1


def test_date_d_is_unchanged_when_date_d_plus_1_changes(tool: ModuleType, tmp_path: Path) -> None:
    rates = _rates((MONDAY, 5.0))
    sessions = [MONDAY, TUESDAY]
    one = tool.derive(_mirror(tmp_path / "a"), "SPY", B1_HORIZONS, rates, sessions)
    two = tool.derive(_mirror(tmp_path / "b", 0.45), "SPY", B1_HORIZONS, rates, sessions)
    for h in B1_HORIZONS:
        assert one[h][MONDAY] == two[h][MONDAY]
        assert not math.isnan(one[h][MONDAY])
        assert one[h][TUESDAY] != two[h][TUESDAY]


def test_the_rate_for_d_has_as_of_at_or_before_d(tool: ModuleType, tmp_path: Path) -> None:
    mirror = _mirror(tmp_path / "m")
    # The rate knowable on Tuesday is the one with as_of Tuesday (6%), not Wednesday's (9%).
    known = tool.derive(mirror, "SPY", (22,), _rates((TUESDAY, 6.0)), [TUESDAY])
    future = tool.derive(
        mirror, "SPY", (22,), _rates((TUESDAY, 6.0), (TUESDAY + dt.timedelta(1), 9.0)), [TUESDAY]
    )
    assert known[22][TUESDAY] == future[22][TUESDAY]
    other = tool.derive(mirror, "SPY", (22,), _rates((TUESDAY, 9.0)), [TUESDAY])
    assert other[22][TUESDAY] != known[22][TUESDAY]


def test_no_rate_known_yet_is_null(tool: ModuleType, tmp_path: Path) -> None:
    later = _rates((TUESDAY + dt.timedelta(1), 5.0))
    out = tool.derive(_mirror(tmp_path / "m"), "SPY", (22,), later, [TUESDAY])
    assert math.isnan(out[22][TUESDAY])


@pytest.mark.parametrize("percent", ["5.24", "-0.05"])
def test_the_command_reads_the_store_and_a_blank_day_uses_the_rate_before_it(
    tool: ModuleType,
    synthetic_store,  # noqa: ANN001
    monkeypatch: pytest.MonkeyPatch,
    percent: str,
) -> None:
    """The whole path, because the store hands ``as_of`` back as ``datetime64`` and not a date.

    On Tuesday the rate is Friday's: Monday's field is blank, as FRED leaves a holiday, and
    Tuesday's own 9% is not knowable until Wednesday. It is a percentage, and may be negative.
    """
    settings = synthetic_store.settings
    tuesday, after_dev_end = dt.date(2023, 12, 12), dt.date(2024, 1, 9)
    body = f"observation_date,DTB3\n2023-12-08,{percent}\n2023-12-11,\n2023-12-12,9.00\n"
    archive_payload(
        body.encode(),
        source="fred",
        symbol=RATE_SERIES,
        fetched_at=dt.datetime(2024, 2, 1, tzinfo=dt.UTC),
        extension="csv",
        source_url="https://example.test/DTB3",
        settings=settings,
    )
    build_raw("fred", symbols=[RATE_SERIES], settings=settings)
    curate_fred(RATE_SERIES, end=settings.splits.dev_end, settings=settings)
    mirror = settings.storage_root / "mirror"
    (mirror / "spy").mkdir(parents=True)
    for day in (tuesday, after_dev_end):
        _day(day, 0.2).to_parquet(mirror / "spy" / f"options_{day.year}.parquet")
    monkeypatch.setattr(tool, "load_settings", lambda: settings)
    monkeypatch.setattr(tool, "manifest", lambda _: {"commit": "abc", "files": {}})
    committed = settings.storage_root / "manifest.json"
    committed.write_text(json.dumps({"commit": "abc", "files": {}}))
    monkeypatch.setattr(tool, "MANIFEST", committed)

    tool._derive(mirror, ["SPY"])

    (chain,) = tool._months(mirror / "spy" / "options_2023.parquet", 2023)
    target = tool._close(nth_session_after(get_calendar(settings), tuesday, 22))
    sigma2 = mfiv(chain, tool._close(tuesday), target, float(percent) / 100)
    assert sigma2 is not None
    root = settings.storage_root / "vendor_payloads" / "option_mfiv" / "MFIV_SPY_22"
    (payload,) = root.glob("*.csv.gz")
    lines = gzip.decompress(payload.read_bytes()).decode().split()
    assert lines == ["DATE,MFIV_SPY_22", f"12/12/2023,{to_vix_points(sigma2)!r}"]


@pytest.mark.parametrize(
    ("commit", "files", "named"),
    [
        ("other", {"spy/a.parquet": "1", "spy/b.parquet": "2"}, "commit"),
        ("abc", {"spy/a.parquet": "1", "spy/b.parquet": "9"}, "spy/b.parquet"),
        ("abc", {"spy/a.parquet": "1"}, "spy/b.parquet"),
        (
            "abc",
            {"spy/a.parquet": "1", "spy/b.parquet": "2", "spy/c.parquet": "3"},
            "spy/c.parquet",
        ),
    ],
    ids=["commit", "changed", "missing", "extra"],
)
def test_derive_refuses_a_mirror_that_is_not_the_committed_one(
    tool: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    commit: str,
    files: dict[str, str],
    named: str,
) -> None:
    committed = tmp_path / "manifest.json"
    committed.write_text(
        json.dumps({"commit": "abc", "files": {"spy/a.parquet": "1", "spy/b.parquet": "2"}})
    )
    monkeypatch.setattr(tool, "MANIFEST", committed)
    monkeypatch.setattr(tool, "manifest", lambda _: {"commit": commit, "files": files})
    monkeypatch.setattr(tool, "archive_payload", lambda *a, **k: pytest.fail("archived"))
    with pytest.raises(SystemExit, match=named):
        tool._derive(tmp_path, ["SPY"])


def test_a_missing_or_unbracketed_day_is_null_not_filled(tool: ModuleType, tmp_path: Path) -> None:
    wednesday = TUESDAY + dt.timedelta(1)  # no chain rows on this session
    out = tool.derive(
        _mirror(tmp_path / "m"), "SPY", (5, 66), _rates((MONDAY, 5.0)), [TUESDAY, wednesday]
    )
    assert not math.isnan(out[5][TUESDAY])
    assert math.isnan(out[5][wednesday])
    # Expiries run to 130 days, so h=66 (about 95 calendar days) is bracketed; drop the far ones.
    mirror = tmp_path / "near"
    near = _day(TUESDAY, 0.2)
    near = near[pd.to_datetime(near["expiration"]).dt.date <= TUESDAY + dt.timedelta(60)]
    (mirror / "spy").mkdir(parents=True)
    near.to_parquet(mirror / "spy" / "options_2024.parquet")
    assert math.isnan(
        tool.derive(mirror, "SPY", (66,), _rates((MONDAY, 5.0)), [TUESDAY])[66][TUESDAY]
    )


def test_parse_mfiv_round_trips_the_archived_csv() -> None:
    values = pd.Series(
        [19.25, float("nan"), 21.123456789012345],
        index=[MONDAY, TUESDAY, TUESDAY + dt.timedelta(1)],
    )
    body = payload_body("MFIV_SPY_5", values)
    frame = parse_mfiv(
        body,
        symbol="MFIV_SPY_5",
        fetched_at=dt.datetime(2026, 12, 19, tzinfo=dt.UTC),
        source_url="derived://test",
    )
    assert list(frame["as_of"]) == [MONDAY, TUESDAY + dt.timedelta(1)]  # the null day is absent
    assert [float(x) for x in frame["close"]] == [19.25, 21.123456789012345]
    assert set(frame["symbol"]) == {"MFIV_SPY_5"}


def test_the_registered_reads_are_unchanged() -> None:
    settings = load_settings()
    named = {*MFIV_SERIES.values(), RATE_SERIES}
    assert named <= set(settings.exogenous)
    assert not named & {symbol for read in plan(settings) for symbol in read.symbols}
    assert not named & {symbol for _, symbol in canary_keys(settings)}
    assert expected_looks(settings) == 38


def test_the_series_cover_the_kept_horizons_only() -> None:
    assert B1_HORIZONS == (5, 22, 66)
    assert set(MFIV_SERIES) == {(s, h) for s in ("SPY", "QQQ", "IWM") for h in B1_HORIZONS}


def test_fetch_refuses_the_derived_source(synthetic_store) -> None:  # noqa: ANN001
    def transport(url: str) -> bytes:
        raise AssertionError(f"no request may be made, got {url}")

    with pytest.raises(ValueError, match="derived"):
        fetch_source(
            "option_mfiv", "MFIV_SPY_5", transport=transport, settings=synthetic_store.settings
        )
