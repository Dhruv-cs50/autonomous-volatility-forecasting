"""B1 task 1: ``tools/option_mirror.py`` on a synthetic two-file mirror. Synthetic data only."""

from __future__ import annotations

import datetime as dt
import hashlib
import importlib.util
import subprocess
from pathlib import Path
from types import ModuleType

import pandas as pd
import pytest

TOOL = Path(__file__).resolve().parents[1] / "tools" / "option_mirror.py"


@pytest.fixture
def tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location("option_mirror", TOOL)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _chain(day: dt.date, expiries: tuple[dt.date, ...]) -> pd.DataFrame:
    """Strikes 90..110 per expiry, parity-consistent around 100, every bid nonzero."""
    rows = []
    for expiry in expiries:
        for k in range(90, 111):
            for kind, intrinsic in (("call", max(100 - k, 0)), ("put", max(k - 100, 0))):
                mid = intrinsic + 1.0
                rows.append(
                    {
                        "date": day,
                        "expiration": expiry,
                        "strike": float(k),
                        "type": kind,
                        "bid": mid - 0.05,
                        "ask": mid + 0.05,
                        "volume": 1,
                    }
                )
    return pd.DataFrame(rows)


def _mirror(root: Path) -> Path:
    """A git repo with spy/options_2024.parquet and qqq/options_2024.parquet, plus prose files."""
    # Tuesday 2024-01-09: expiries 3 and 10 calendar days out.
    tuesday = dt.date(2024, 1, 9)
    chain = _chain(tuesday, (dt.date(2024, 1, 12), dt.date(2024, 1, 19)))
    for symbol in ("spy", "qqq"):
        (root / symbol).mkdir(parents=True)
        chain.assign(symbol=symbol.upper()).to_parquet(root / symbol / "options_2024.parquet")
    (root / "README.md").write_text("prose\n")
    (root / "notes.txt").write_text("not parquet\n")
    git = ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "add", "."], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "synthetic"], check=True)
    return root


def test_manifest_hashes_every_parquet_file_and_nothing_else(
    tool: ModuleType, tmp_path: Path
) -> None:
    mirror = _mirror(tmp_path / "mirror")
    head = subprocess.run(
        ["git", "-C", str(mirror), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()
    found = tool.manifest(mirror)
    assert found["url"] == tool.MIRROR_URL
    assert found["commit"] == head
    assert dt.datetime.fromisoformat(found["fetched_at"]).tzinfo is not None
    assert found["files"] == {
        rel: hashlib.sha256((mirror / rel).read_bytes()).hexdigest()
        for rel in ("qqq/options_2024.parquet", "spy/options_2024.parquet")
    }


def test_coverage_counts_a_bracketed_day(tool: ModuleType, tmp_path: Path) -> None:
    mirror = _mirror(tmp_path / "mirror")
    report = tool.coverage(mirror, "SPY", 2024, (1, 5))
    assert report["days"] == 1
    assert report["median_expiries"] == 2
    assert report["median_usable_strikes"] == 21
    # h=5 from Tuesday 9 Jan ends Wednesday 17 Jan (15 Jan is a holiday): 8 days, between 3 and 10.
    # h=1 ends Wednesday 10 Jan: 1 day, and no expiry lies at or under it.
    assert report["bracketed_share"] == {1: 0.0, 5: 1.0}


def test_look_prints_one_row_per_symbol_year(
    tool: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mirror = _mirror(tmp_path / "mirror")
    tool.main(["look", "--mirror", str(mirror), "--symbols", "SPY", "QQQ", "--years", "2024"])
    lines = capsys.readouterr().out.splitlines()
    assert sum(line.startswith(("SPY", "QQQ")) for line in lines) == 2
