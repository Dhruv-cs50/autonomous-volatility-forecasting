"""The forecast log: one line per day per configuration, append-only, each carrying a fingerprint.

Every test that writes writes under ``tmp_path``. The repository's own ``data/forecasts.jsonl``
is left byte for byte as each test found it -- not created, not changed, not removed -- and the
autouse ``_forbid_changing_the_repositorys_forecast_log`` holds every test here to that, whether
or not a real run has already written it.
"""

from __future__ import annotations

import ast
import contextlib
import dataclasses
import datetime as dt
import functools
import hashlib
import json
import math
import os
import pickle
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from unittest import mock

import pandas as pd
import pytest

import volab.daily as daily_package
import volab.daily.__main__ as daily_cli
import volab.daily.forecast as forecast
import volab.jsonl as jsonl
import volab.walkforward as walkforward
from volab.config import Settings, load_settings
from volab.daily import LIVE_STAGES, Stage, plan_for, with_instant
from volab.daily.champion import (
    PSEUDO_KIND,
    NoChampionError,
    PseudoChampion,
    champion_model,
    definition_sources,
    pseudo_champion,
)
from volab.daily.forecast import (
    FORECAST_LOG,
    Fingerprint,
    ForecastLine,
    ForecastLogError,
    append_forecasts,
    definition_hash,
    forecast_log_path,
    pseudo_fingerprint,
    take_fingerprint,
)
from volab.daily.runlog import completed_dates, run_log_path
from volab.errors import DatasetNotFound, ModelSkip
from volab.features.targets import HORIZONS, build_targets
from volab.models.base import Domain, Forecast
from volab.panel import truncate
from volab.sessions import get_calendar

_REPO_ROOT = Path(__file__).resolve().parents[1]
_AT = dt.datetime(2026, 11, 4, 21, 0, tzinfo=dt.UTC)
_DAY = dt.date(2026, 11, 4)

_FINGERPRINT = Fingerprint(
    model="har_semilog",
    git_sha="a" * 40,
    git_dirty=False,
    definition_hash="b" * 64,
)


def _line(
    *, symbol: str = "SPY", horizon: int = 5, day: dt.date = _DAY, value: float = 1.5e-4
) -> ForecastLine:
    return ForecastLine(
        as_of=day,
        symbol=symbol,
        horizon=horizon,
        value=value,
        observations=900,
        champion=_FINGERPRINT,
    )


def _read(root: Path) -> list[dict[str, object]]:
    text = forecast_log_path(root).read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


# --- where it lives ---------------------------------------------------------------------------


def test_the_log_lives_under_whatever_root_it_is_handed(tmp_path: Path) -> None:
    assert forecast_log_path(tmp_path) == tmp_path / "data" / "forecasts.jsonl"
    assert Path("data") / "forecasts.jsonl" == FORECAST_LOG


def test_the_log_is_gitignored_and_no_exception_was_added_for_it() -> None:
    ignore = (_REPO_ROOT / ".gitignore").read_text(encoding="utf-8")

    assert "data/**" in ignore.splitlines()
    assert "forecasts" not in ignore


# --- one line per day per configuration -------------------------------------------------------


def test_n_configurations_write_exactly_n_lines_and_the_writer_says_so(tmp_path: Path) -> None:
    lines = [_line(horizon=1), _line(horizon=5), _line(symbol="QQQ", horizon=5)]

    written = append_forecasts(lines, root=tmp_path, at=_AT)

    assert written == 3
    assert len(_read(tmp_path)) == 3


def test_a_line_carries_exactly_these_fields(tmp_path: Path) -> None:
    append_forecasts([_line()], root=tmp_path, at=_AT)

    assert _read(tmp_path) == [
        {
            "at": "2026-11-04T21:00:00+00:00",
            "as_of": "2026-11-04",
            "symbol": "SPY",
            "horizon": 5,
            "value": 1.5e-4,
            "observations": 900,
            "champion": {
                "model": "har_semilog",
                "kind": "pseudo",
                "git_sha": "a" * 40,
                "git_dirty": False,
                "definition_hash": "b" * 64,
            },
        }
    ]


def test_a_second_batch_appends_and_leaves_the_first_byte_identical(tmp_path: Path) -> None:
    append_forecasts([_line()], root=tmp_path, at=_AT)
    before = forecast_log_path(tmp_path).read_bytes()

    append_forecasts([_line(day=dt.date(2026, 11, 5))], root=tmp_path, at=_AT)

    after = forecast_log_path(tmp_path).read_bytes()
    assert after.startswith(before)
    assert len(after.splitlines()) == 2


def test_the_same_configuration_twice_in_one_batch_is_refused_and_writes_nothing(
    tmp_path: Path,
) -> None:
    with pytest.raises(ForecastLogError, match="twice in this batch"):
        append_forecasts([_line(), _line(value=2e-4)], root=tmp_path, at=_AT)

    assert not forecast_log_path(tmp_path).exists()


def test_a_day_and_configuration_already_in_the_log_is_refused_and_the_file_is_untouched(
    tmp_path: Path,
) -> None:
    append_forecasts([_line()], root=tmp_path, at=_AT)
    before = forecast_log_path(tmp_path).read_bytes()

    with pytest.raises(ForecastLogError, match="already in the log"):
        append_forecasts([_line(horizon=22), _line(value=9e-4)], root=tmp_path, at=_AT)

    assert forecast_log_path(tmp_path).read_bytes() == before


def test_the_same_configuration_on_another_day_is_not_a_duplicate(tmp_path: Path) -> None:
    append_forecasts([_line()], root=tmp_path, at=_AT)

    assert append_forecasts([_line(day=dt.date(2026, 11, 5))], root=tmp_path, at=_AT) == 1


_OTHER_KEY = ("2026-11-03", "SPY", 1)

# (what the file holds before the append, the keys it contributes by itself). The last case is the
# ordinary one, which must not gain a blank line from the fix for the others.
_ENDINGS = [
    pytest.param(b'{"as_of": "2026-11-0', set(), id="fragment-no-newline"),
    pytest.param(
        b'{"as_of": "2026-11-03", "symbol": "SPY", "horizon": 1}',
        {_OTHER_KEY},
        id="valid-json-no-newline",
    ),
    pytest.param(b"", set(), id="empty-file"),
    pytest.param(
        b'{"as_of": "2026-11-03", "symbol": "SPY", "horizon": 1}\n',
        {_OTHER_KEY},
        id="complete-line",
    ),
]


@pytest.mark.parametrize(("prefix", "earlier"), _ENDINGS)
def test_an_append_after_a_torn_final_line_in_the_forecast_log_is_well_formed_and_loses_nothing(
    tmp_path: Path, prefix: bytes, earlier: set[tuple[str, str, int]]
) -> None:
    """The return count is not the claim; the bytes are.

    The earlier version of this test asserted only ``== 1``. It passed while the writer glued the
    new line onto the fragment, producing one unparseable line that swallowed the record.
    """
    path = forecast_log_path(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_bytes(prefix)

    assert append_forecasts([_line(), _line(horizon=20)], root=tmp_path, at=_AT) == 2

    raw = path.read_bytes()
    assert raw.startswith(prefix)  # nothing truncated or rewritten
    assert raw.endswith(b"\n")
    assert b"\n\n" not in raw  # no blank line, in the ordinary case or any other
    lines = raw.splitlines()
    if prefix:
        assert lines[0] == prefix.rstrip(b"\n")  # the fragment is intact and on its own line
        lines = lines[1:]
    parsed = [json.loads(line) for line in lines]  # every appended line parses
    assert [(record["symbol"], record["horizon"]) for record in parsed] == [("SPY", 5), ("SPY", 20)]
    assert forecast._existing_keys(path) == earlier | {
        ("2026-11-04", "SPY", 5),
        ("2026-11-04", "SPY", 20),
    }


def test_a_key_written_after_a_torn_line_is_still_refused_the_second_time(
    tmp_path: Path,
) -> None:
    """The consequence of the glue: the written key was invisible, so a retry could duplicate it."""
    path = forecast_log_path(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_bytes(b'{"as_of": "2026-11-0')

    append_forecasts([_line()], root=tmp_path, at=_AT)

    assert ("2026-11-04", "SPY", 5) in forecast._existing_keys(path)
    with pytest.raises(ForecastLogError, match="already in the log"):
        append_forecasts([_line()], root=tmp_path, at=_AT)


def test_a_non_finite_forecast_is_refused_rather_than_written_as_one() -> None:
    with pytest.raises(ValueError, match="finite"):
        _line(value=float("nan"))
    with pytest.raises(ValueError, match="finite"):
        _line(value=float("inf"))


def test_a_champion_kind_cannot_be_chosen_at_all() -> None:
    with pytest.raises(ValueError, match="kind"):
        dataclasses.replace(_FINGERPRINT, kind="winner")


def test_a_fingerprint_without_a_hash_is_refused() -> None:
    with pytest.raises(ValueError, match="definition_hash"):
        dataclasses.replace(_FINGERPRINT, definition_hash="")


# --- it writes nothing else -------------------------------------------------------------------


def test_the_writer_creates_no_file_but_its_own(tmp_path: Path) -> None:
    append_forecasts([_line()], root=tmp_path, at=_AT)

    assert sorted(
        p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file()
    ) == ["data/forecasts.jsonl"]


def test_the_module_names_none_of_the_three_ledgers_in_code() -> None:
    """Docstrings may discuss them (the guard in ``test_daily`` tolerates that); code may not."""
    tree = ast.parse(Path(forecast.__file__).read_text(encoding="utf-8"))
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Module | ast.FunctionDef | ast.ClassDef)
        and node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
    }
    strings = [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in docstrings
    ]

    for ledger in ("trials", "comparisons", "decisions"):
        assert not [s for s in strings if ledger in s]


def test_the_module_docstring_says_no_count_from_the_file_is_a_reported_number() -> None:
    assert forecast.__doc__ is not None
    assert "No count from this file is a reported number" in forecast.__doc__


# --- the clock --------------------------------------------------------------------------------


def test_the_timestamp_is_the_one_injected(tmp_path: Path) -> None:
    other = dt.datetime(2020, 1, 2, 3, 4, 5, tzinfo=dt.UTC)

    append_forecasts([_line()], root=tmp_path, at=other)

    assert _read(tmp_path)[0]["at"] == other.isoformat()


# --- the fingerprint --------------------------------------------------------------------------


def _source(root: Path, name: str, text: str) -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_the_hash_is_stable_and_is_a_sha256_hex_digest(tmp_path: Path) -> None:
    source = _source(tmp_path, "m.py", "x = 1\n")

    first = definition_hash({"model": "m"}, [source], root=tmp_path)

    assert first == definition_hash({"model": "m"}, [source], root=tmp_path)
    assert len(first) == 64
    int(first, 16)


def test_editing_a_source_file_changes_the_hash_which_is_what_a_dirty_tree_needs(
    tmp_path: Path,
) -> None:
    source = _source(tmp_path, "m.py", "x = 1\n")
    before = definition_hash({"model": "m"}, [source], root=tmp_path)

    source.write_text("x = 2\n", encoding="utf-8")

    assert definition_hash({"model": "m"}, [source], root=tmp_path) != before


def test_changing_the_configuration_changes_the_hash(tmp_path: Path) -> None:
    source = _source(tmp_path, "m.py", "x = 1\n")

    assert definition_hash({"lags": 5}, [source], root=tmp_path) != definition_hash(
        {"lags": 6}, [source], root=tmp_path
    )


def test_the_hash_does_not_depend_on_key_order_or_source_order(tmp_path: Path) -> None:
    a = _source(tmp_path, "a.py", "a\n")
    b = _source(tmp_path, "b.py", "b\n")

    assert definition_hash({"x": 1, "y": 2}, [a, b], root=tmp_path) == definition_hash(
        {"y": 2, "x": 1}, [b, a], root=tmp_path
    )


def test_the_hash_cannot_confuse_a_moved_byte_between_two_files(tmp_path: Path) -> None:
    """Concatenating contents would give ``ab`` + ``c`` the same digest as ``a`` + ``bc``."""
    one = tmp_path / "one"
    two = tmp_path / "two"
    first = definition_hash({}, [_source(one, "a.py", "ab"), _source(one, "b.py", "c")], root=one)
    second = definition_hash({}, [_source(two, "a.py", "a"), _source(two, "b.py", "bc")], root=two)

    assert first != second


def test_a_missing_source_file_raises_rather_than_hashing_its_absence(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        definition_hash({}, [tmp_path / "gone.py"], root=tmp_path)


def test_a_source_outside_the_root_is_refused(tmp_path: Path) -> None:
    outside = _source(tmp_path / "elsewhere", "m.py", "x\n")

    with pytest.raises(ValueError, match="outside the root"):
        definition_hash({}, [outside], root=tmp_path / "repo")


def test_a_configuration_that_is_not_json_is_refused(tmp_path: Path) -> None:
    with pytest.raises(TypeError):
        definition_hash({"when": dt.date(2026, 1, 1)}, [], root=tmp_path)


def test_the_fingerprint_asks_git_about_the_repository_root_and_records_the_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[Path | None] = []

    def fake(scope: Path | None = None) -> tuple[str, bool | None]:
        asked.append(scope)
        return "c" * 40, True

    monkeypatch.setattr(forecast, "git_state", fake)
    source = _source(tmp_path, "m.py", "x\n")

    taken = take_fingerprint(model="m", configuration={}, sources=[source], repo_root=tmp_path)

    assert asked == [tmp_path]
    assert (taken.git_sha, taken.git_dirty) == ("c" * 40, True)
    assert taken.definition_hash == definition_hash({}, [source], root=tmp_path)
    assert (taken.model, taken.kind) == ("m", "pseudo")


def test_unknown_git_state_is_recorded_as_unknown_and_not_hidden(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(forecast, "git_state", lambda scope=None: ("unknown", None))

    taken = take_fingerprint(model="m", configuration={}, sources=[], repo_root=tmp_path)
    append_forecasts([dataclasses.replace(_line(), champion=taken)], root=tmp_path, at=_AT)

    champion = _read(tmp_path)[0]["champion"]
    assert isinstance(champion, dict)
    assert (champion["git_sha"], champion["git_dirty"]) == ("unknown", None)


# --- the stage, and the refusal until there is a champion -------------------------------------


def test_the_forecast_stage_is_planned_last_and_runs_this_module() -> None:
    assert LIVE_STAGES[-1].name == "forecast"
    assert LIVE_STAGES[-1].module == "volab.daily.forecast"
    assert [stage.name for stage in LIVE_STAGES].count("forecast") == 1


# --- the pseudo-champion: derived from the leaderboard's own reading of the ledger ------------


def _trial(
    model: str,
    value: float | None,
    *,
    symbol: str = "SPY",
    horizon: int = 1,
    loss: str = "qlike",
    at: str = "2026-10-28T08:00:00+00:00",
    sha: str = "f" * 40,
    cohort: str = "phase2-shootout",
    last_origin: str = "2025-11-25",
) -> dict[str, object]:
    return {
        "at": at,
        "git_sha": sha,
        "git_dirty": False,
        "cohort": cohort,
        "model": model,
        "symbol": symbol,
        "horizon": horizon,
        "loss": loss,
        "origins": 245,
        "value": value,
        "last_origin": last_origin,
    }


def _ledger(root: Path, rows: list[dict[str, object]]) -> None:
    path = root / "data" / "trials.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def _covering_ledger(root: Path) -> None:
    """Every configured symbol at every horizon, so ``main`` has nothing uncovered to refuse."""
    rows = [
        _trial(model, value, symbol=symbol, horizon=horizon)
        for symbol in load_settings().universe
        for horizon in HORIZONS
        for model, value in (("har_levels", -8.0), ("random_walk", -7.0))
    ]
    _ledger(root, rows)


def test_the_champion_is_the_lowest_qlike_of_the_run(tmp_path: Path) -> None:
    _ledger(tmp_path, [_trial("a", -7.0), _trial("b", -8.5), _trial("c", -8.0)])

    champion = pseudo_champion(tmp_path, "SPY", 1)

    assert (champion.model, champion.value, champion.loss) == ("b", -8.5, "qlike")
    assert (champion.symbol, champion.horizon) == ("SPY", 1)


def test_the_champion_is_ranked_on_qlike_and_not_on_a_lower_looking_mse(tmp_path: Path) -> None:
    rows = [_trial("a", -7.0), _trial("b", -8.5), _trial("a", 0.001, loss="mse")]
    rows.append(_trial("b", 0.009, loss="mse"))
    _ledger(tmp_path, rows)

    assert pseudo_champion(tmp_path, "SPY", 1).model == "b"


def test_only_the_latest_run_is_ranked_and_never_against_an_older_one(tmp_path: Path) -> None:
    old = "2026-10-23T04:00:00+00:00"
    _ledger(
        tmp_path,
        [
            _trial("old_best", -9.9, at=old, sha="1" * 40, cohort="phase2-baseline"),
            _trial("old_other", -7.0, at=old, sha="1" * 40, cohort="phase2-baseline"),
            _trial("new_best", -8.0),
            _trial("new_other", -7.0),
        ],
    )

    champion = pseudo_champion(tmp_path, "SPY", 1)

    assert champion.model == "new_best"
    assert (champion.run_at, champion.cohort) == ("2026-10-28T08:00:00+00:00", "phase2-shootout")


def test_two_runs_at_the_same_instant_are_refused_rather_than_one_picked(tmp_path: Path) -> None:
    _ledger(tmp_path, [_trial("a", -8.0), _trial("b", -7.0, cohort="phase2-shootout-multistep")])

    with pytest.raises(NoChampionError, match="two runs share the latest instant"):
        pseudo_champion(tmp_path, "SPY", 1)


def test_a_tie_for_first_is_refused_with_a_reason_and_names_the_tied_models(
    tmp_path: Path,
) -> None:
    _ledger(tmp_path, [_trial("a", -8.0), _trial("b", -8.0), _trial("c", -7.0)])

    with pytest.raises(NoChampionError, match=r"tie for first.*\['a', 'b'\]"):
        pseudo_champion(tmp_path, "SPY", 1)


def test_a_missing_ledger_is_refused_as_empty_and_creates_nothing(tmp_path: Path) -> None:
    with pytest.raises(NoChampionError, match="the trial ledger is empty"):
        pseudo_champion(tmp_path, "SPY", 1)

    assert list(tmp_path.rglob("*")) == []


def test_a_ledger_with_no_lines_is_refused_as_empty(tmp_path: Path) -> None:
    _ledger(tmp_path, [])

    with pytest.raises(NoChampionError, match="the trial ledger is empty"):
        pseudo_champion(tmp_path, "SPY", 1)


@pytest.mark.parametrize(
    ("symbol", "horizon"),
    [("QQQ", 1), ("SPY", 5)],
    ids=["a symbol the ledger does not hold", "a horizon the ledger does not hold"],
)
def test_a_configuration_the_ledger_does_not_cover_is_refused(
    tmp_path: Path, symbol: str, horizon: int
) -> None:
    _ledger(tmp_path, [_trial("a", -8.0), _trial("b", -7.0)])

    with pytest.raises(NoChampionError, match="the ledger does not cover"):
        pseudo_champion(tmp_path, symbol, horizon)


def test_a_ledger_covering_the_pair_only_under_mse_does_not_cover_it(tmp_path: Path) -> None:
    _ledger(tmp_path, [_trial("a", 0.1, loss="mse")])

    with pytest.raises(NoChampionError, match="no qlike trial"):
        pseudo_champion(tmp_path, "SPY", 1)


def test_a_run_with_no_defined_loss_has_no_champion(tmp_path: Path) -> None:
    _ledger(tmp_path, [_trial("a", None), _trial("b", None)])

    with pytest.raises(NoChampionError, match="no model has a defined qlike"):
        pseudo_champion(tmp_path, "SPY", 1)


def _dev_end() -> dt.date:
    return load_settings().splits.dev_end


def test_a_run_past_dev_end_is_ignored_and_the_newest_dev_window_run_elects(
    tmp_path: Path,
) -> None:
    past = (_dev_end() + dt.timedelta(days=1)).isoformat()
    on = _dev_end().isoformat()
    newest = "2026-12-14T22:31:36+00:00"
    _ledger(
        tmp_path,
        [
            _trial("holdout_best", -9.9, at=newest, sha="2" * 40, last_origin=past),
            _trial("holdout_other", -7.0, at=newest, sha="2" * 40, last_origin=past),
            _trial("dev_best", -8.0, last_origin=on),
            _trial("dev_other", -7.0, last_origin=on),
        ],
    )

    champion = pseudo_champion(tmp_path, "SPY", 1)

    assert (champion.model, champion.run_at) == ("dev_best", "2026-10-28T08:00:00+00:00")


def test_a_ledger_with_only_runs_past_dev_end_has_no_champion(tmp_path: Path) -> None:
    past = (_dev_end() + dt.timedelta(days=1)).isoformat()
    _ledger(tmp_path, [_trial("a", -8.0, last_origin=past), _trial("b", -7.0, last_origin=past)])

    with pytest.raises(NoChampionError, match=f"dev window.*{_dev_end()}"):
        pseudo_champion(tmp_path, "SPY", 1)


def test_a_line_with_no_last_origin_is_not_counted_as_dev_window(tmp_path: Path) -> None:
    row = _trial("a", -8.0)
    del row["last_origin"]
    _ledger(tmp_path, [row])

    with pytest.raises(NoChampionError, match="dev window"):
        pseudo_champion(tmp_path, "SPY", 1)


def test_a_contestant_with_no_live_input_is_passed_over_for_the_next_in_its_run(
    tmp_path: Path,
) -> None:
    _ledger(
        tmp_path,
        [_trial("har_rv_mfiv", -9.0), _trial("second", -8.0), _trial("third", -7.0)],
    )

    champion = pseudo_champion(tmp_path, "SPY", 1)

    assert (champion.model, champion.value) == ("second", -8.0)


def test_dropping_a_no_live_input_contestant_does_not_change_the_run(tmp_path: Path) -> None:
    old = "2026-10-23T04:00:00+00:00"
    _ledger(
        tmp_path,
        [_trial("old_best", -9.9, at=old, sha="1" * 40), _trial("har_rv_mfiv", -8.0)],
    )

    with pytest.raises(NoChampionError, match="no model has a defined qlike"):
        pseudo_champion(tmp_path, "SPY", 1)


def test_a_tie_for_first_after_the_no_live_input_drop_is_refused(tmp_path: Path) -> None:
    _ledger(
        tmp_path,
        [_trial("har_rv_mfiv", -9.0), _trial("a", -8.0), _trial("b", -8.0), _trial("c", -7.0)],
    )

    with pytest.raises(NoChampionError, match=r"tie for first.*\['a', 'b'\]"):
        pseudo_champion(tmp_path, "SPY", 1)


def test_the_champion_does_not_come_from_a_literal() -> None:
    tree = ast.parse(Path(forecast.__file__).with_name("champion.py").read_text(encoding="utf-8"))
    models = {"har_levels", "har_semilog", "random_walk", "garch11_skewt", "gjr11_skewt"}
    literals = {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant)}

    assert not literals & models


def test_the_committed_ledger_yields_the_model_with_the_lowest_stored_qlike() -> None:
    """Read-only: the repository's own trial ledger, ranked independently of the code under test."""
    rows = [
        json.loads(line)
        for line in (_REPO_ROOT / "data" / "trials.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    dev_end = load_settings().splits.dev_end.isoformat()
    rows = [r for r in rows if r["last_origin"] <= dev_end]
    latest = max(r["at"] for r in rows if r["symbol"] == "SPY" and r["horizon"] == 1)
    run = [
        r
        for r in rows
        if (r["symbol"], r["horizon"], r["loss"], r["at"]) == ("SPY", 1, "qlike", latest)
    ]
    best = min(r["value"] for r in run)
    expected = [r["model"] for r in run if r["value"] == best]
    assert len(expected) == 1

    assert pseudo_champion(_REPO_ROOT, "SPY", 1).model == expected[0]


# --- the label ------------------------------------------------------------------------------


def test_every_champion_the_derivation_yields_is_labelled_pseudo(tmp_path: Path) -> None:
    _covering_ledger(tmp_path)

    for symbol in load_settings().universe:
        for horizon in HORIZONS:
            champion = pseudo_champion(tmp_path, symbol, horizon)
            taken = pseudo_fingerprint(champion, repo_root=_REPO_ROOT)

            assert taken.kind == PSEUDO_KIND == "pseudo"
            assert taken.record()["kind"] == "pseudo"


def _docstring_ids(tree: ast.AST) -> set[int]:
    return {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Module | ast.FunctionDef | ast.ClassDef)
        and node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
    }


def _writes_registered(source: str, *, module: str) -> list[str]:
    """How ``source`` could produce the kind ``registered``: a code literal, or indexing ``_KINDS``.

    A docstring may say the word. The one code literal allowed is the tuple that *defines* the
    vocabulary, ``_KINDS`` in ``forecast``; indexing that tuple would reach the same string
    without spelling it, so any subscript of ``_KINDS`` is a hit wherever it appears.
    """
    tree = ast.parse(source)
    skipped = _docstring_ids(tree)
    if module == "forecast":
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "_KINDS" for t in node.targets
            ):
                skipped |= {id(inner) for inner in ast.walk(node.value)}
    found = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Constant)
            and node.value == "registered"
            and id(node) not in skipped
        ):
            found.append("a literal")
        if isinstance(node, ast.Subscript) and "_KINDS" in ast.dump(node.value):
            found.append("a subscript of _KINDS")
    return found


def _daily_sources() -> dict[str, str]:
    """Every module directly under ``volab/daily``, by stem, as source text.

    ``glob("*.py")`` is non-recursive, which is a bound on all three scans this feeds: the
    registered-writer scan, the private-import scan, and the floor that at least four of these
    modules reach another package. A subpackage added under ``daily/`` is read by none of them,
    and the floor names a fixed set of stems rather than counting, so it would not notice the
    omission either -- such a module would clear all three by never being looked at.
    """
    root = Path(forecast.__file__).parent
    return {p.stem: p.read_text(encoding="utf-8") for p in sorted(root.glob("*.py"))}


def test_no_code_under_daily_can_write_the_registered_kind() -> None:
    sources = _daily_sources()

    assert {"forecast", "champion", "runner", "runlog"} <= sources.keys()
    for name, source in sources.items():
        assert _writes_registered(source, module=name) == [], name


@pytest.mark.parametrize(
    "planted",
    [
        'kind = "registered"\n',
        'def f():\n    return Fingerprint(kind="registered")\n',
        "k = _KINDS[1]\n",
    ],
    ids=["a literal", "a keyword argument", "indexing the vocabulary"],
)
def test_the_registered_scan_bites_on_a_planted_writer(planted: str) -> None:
    assert _writes_registered(planted, module="champion") != []


def test_the_registered_scan_lets_the_vocabulary_definition_and_prose_through() -> None:
    clean = '"""the registered champion"""\n_KINDS = ("pseudo", "registered")\n'

    assert _writes_registered(clean, module="forecast") == []
    assert _writes_registered(clean, module="champion") != []


# --- what the definition hash covers --------------------------------------------------------


def test_the_definition_sources_are_derived_from_the_tree_and_all_exist() -> None:
    sources = definition_sources(_REPO_ROOT)
    relative = {p.relative_to(_REPO_ROOT).as_posix() for p in sources}

    assert "config/base.yaml" in relative
    assert "src/volab/models/garch.py" in relative
    assert "src/volab/walkforward/__init__.py" in relative
    assert all(p.is_file() for p in sources)
    assert not [p for p in relative if "__pycache__" in p]


# Written out here, not read from ``volab.daily.champion``: a pin that is derived from the thing it
# pins passes when a path drops out. Each is a file whose edit changes a forecast.
_PINNED_FILES = (
    "config/base.yaml",
    "uv.lock",
    "src/volab/config.py",
    "src/volab/paths.py",
    "src/volab/store.py",
    "src/volab/panel.py",
    "src/volab/sessions.py",
    "src/volab/compare/cohorts.py",
    "src/volab/daily/champion.py",
    "src/volab/daily/forecast.py",
)
# Directories walked at call time, so a file added to one is covered without an edit anywhere.
_PINNED_DIRECTORIES = ("src/volab/models", "src/volab/walkforward", "src/volab/features")


def _lay_out_definition(root: Path) -> Path:
    """A minimal tree holding every pinned file and one file in each pinned directory."""
    for relative in _PINNED_FILES:
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"# {relative}\n", encoding="utf-8")
    for directory in _PINNED_DIRECTORIES:
        (root / directory).mkdir(parents=True, exist_ok=True)
        (root / directory / "m.py").write_text("x = 1\n", encoding="utf-8")
    (root / "src" / "volab" / "models" / "notes.txt").write_text("not source\n", encoding="utf-8")
    return root / "src" / "volab" / "models" / "m.py"


def test_the_definition_sources_follow_the_root_it_is_handed(tmp_path: Path) -> None:
    _lay_out_definition(tmp_path)

    found = {p.relative_to(tmp_path).as_posix() for p in definition_sources(tmp_path)}

    assert found == {
        *_PINNED_FILES,
        *(f"{directory}/m.py" for directory in _PINNED_DIRECTORIES),
    }


@pytest.mark.parametrize("relative", _PINNED_FILES)
def test_every_pinned_file_is_a_real_file_in_the_repository_and_is_covered(relative: str) -> None:
    """Fails if a path drops out of the coverage, or the file it names stops existing."""
    covered = {p.relative_to(_REPO_ROOT).as_posix() for p in definition_sources(_REPO_ROOT)}

    assert (_REPO_ROOT / relative).is_file(), relative
    assert relative in covered


@pytest.mark.parametrize("relative", _PINNED_FILES)
def test_editing_any_pinned_file_changes_the_hash(
    relative: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The consequence the coverage exists for: an edit anywhere in it moves ``definition_hash``."""
    monkeypatch.setattr(forecast, "git_state", lambda scope=None: ("c" * 40, False))
    _lay_out_definition(tmp_path)
    _ledger(tmp_path, [_trial("a", -8.0), _trial("b", -7.0)])
    champion = pseudo_champion(tmp_path, "SPY", 1)
    before = pseudo_fingerprint(champion, repo_root=tmp_path).definition_hash

    with (tmp_path / relative).open("a", encoding="utf-8") as handle:
        handle.write("# edited\n")

    assert pseudo_fingerprint(champion, repo_root=tmp_path).definition_hash != before


def test_a_file_added_to_a_walked_directory_is_covered_without_an_edit_to_the_list(
    tmp_path: Path,
) -> None:
    _lay_out_definition(tmp_path)
    added = tmp_path / "src" / "volab" / "models" / "brand_new_model.py"
    added.write_text("y = 2\n", encoding="utf-8")

    assert added in definition_sources(tmp_path)


def test_editing_a_model_file_changes_the_champions_hash_and_so_does_its_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(forecast, "git_state", lambda scope=None: ("c" * 40, False))
    model_file = _lay_out_definition(tmp_path)
    models = model_file.parent
    _ledger(tmp_path, [_trial("a", -8.0), _trial("b", -7.0)])
    champion = pseudo_champion(tmp_path, "SPY", 1)

    first = pseudo_fingerprint(champion, repo_root=tmp_path).definition_hash
    (models / "m.py").write_text("x = 2\n", encoding="utf-8")
    edited = pseudo_fingerprint(champion, repo_root=tmp_path).definition_hash
    other_run = dataclasses.replace(champion, run_at="2026-11-01T00:00:00+00:00")
    rerun = pseudo_fingerprint(other_run, repo_root=tmp_path).definition_hash

    assert len({first, edited, rerun}) == 3


def test_the_fingerprint_names_the_model_and_the_repositorys_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(forecast, "git_state", lambda scope=None: ("d" * 40, True))
    _ledger(tmp_path, [_trial("a", -8.0), _trial("b", -7.0)])

    taken = pseudo_fingerprint(pseudo_champion(tmp_path, "SPY", 1), repo_root=_REPO_ROOT)

    assert (taken.model, taken.git_sha, taken.git_dirty) == ("a", "d" * 40, True)


# --- the date reaches the stage through the plan --------------------------------------------

_SESSION = dt.date(2025, 12, 15)


def _forecast_stage(plan: daily_package.Plan) -> Stage:
    (stage,) = [s for s in plan.stages if s.name == "forecast"]
    return stage


def test_the_planned_forecast_stage_carries_the_plans_own_date() -> None:
    plan = plan_for(load_settings(), _SESSION)

    assert plan.outcome == "work"
    assert _forecast_stage(plan).argv == ("--as-of", "2025-12-15")
    other = plan_for(load_settings(), dt.date(2025, 12, 16))
    assert _forecast_stage(other).argv == ("--as-of", "2025-12-16")


def test_a_stage_that_does_not_need_the_date_is_not_handed_one() -> None:
    plan = plan_for(load_settings(), _SESSION)
    template = {stage.name: stage for stage in LIVE_STAGES}

    for stage in plan.stages:
        if not template[stage.name].needs_as_of:
            assert stage.argv == template[stage.name].argv


def test_ingest_and_features_are_dated_so_their_reads_can_reach_the_day() -> None:
    """R242: both bound their reads to ``min(--as-of, read_limit)``, so both need the date."""
    stages = {stage.name: stage for stage in plan_for(load_settings(), _SESSION).stages}

    assert stages["ingest"].argv == ("backfill", "--as-of", "2025-12-15")
    assert stages["features"].argv == ("build", "--as-of", "2025-12-15")
    assert stages["leaderboard"].argv == ()


def test_live_stages_stays_the_undated_template_and_names_match_the_plan() -> None:
    assert _forecast_stage(plan_for(load_settings(), _SESSION)).argv != ()
    assert next(s for s in LIVE_STAGES if s.name == "forecast").argv == ()
    assert [s.name for s in plan_for(load_settings(), _SESSION).stages] == [
        s.name for s in LIVE_STAGES
    ]


def test_a_planned_stage_has_its_date_exactly_once_so_it_is_not_dated_again() -> None:
    plan = plan_for(load_settings(), _SESSION)

    assert all(not stage.needs_as_of for stage in plan.stages)
    assert sum(stage.argv.count("--as-of") for stage in plan.stages) == 3


def test_the_plan_dates_whatever_live_stages_is_at_the_time_of_the_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    probe = Stage(name="probe", module="probe_argv", argv=("x",), needs_as_of=True)
    monkeypatch.setattr(daily_package, "LIVE_STAGES", (probe,))

    (stage,) = plan_for(load_settings(), _SESSION).stages

    assert stage.argv == ("x", "--as-of", "2025-12-15")


# --- the stage: --as-of is required, and the refusal is the narrowed one ---------------------


# --- the instant reaches the stage the way the date does: in argv, from the one seam -----------


def test_the_forecast_stage_declares_it_needs_the_instant_and_the_template_carries_none() -> None:
    template = {stage.name: stage for stage in LIVE_STAGES}

    assert template["forecast"].needs_at
    assert "--at" not in template["forecast"].argv
    assert [name for name, stage in template.items() if stage.needs_at] == ["forecast"]


def test_a_plan_holds_no_instant_so_it_leaves_the_stage_waiting_for_one() -> None:
    stage = _forecast_stage(plan_for(load_settings(), _SESSION))

    assert stage.needs_at
    assert "--at" not in stage.argv
    assert not stage.needs_as_of


def test_with_instant_appends_it_once_and_clears_the_flag() -> None:
    wanting = Stage(name="f", module="m", argv=("--as-of", "2023-06-30"), needs_at=True)

    stamped = with_instant(wanting, _AT)

    assert stamped.argv == ("--as-of", "2023-06-30", "--at", _AT.isoformat())
    assert not stamped.needs_at
    assert with_instant(stamped, _AT) == stamped, "a stamped stage is not stamped a second time"


def test_with_instant_leaves_a_stage_that_does_not_need_it_alone() -> None:
    plain = Stage(name="p", module="m", argv=("x",))

    assert with_instant(plain, _AT) is plain


def test_with_instant_refuses_an_instant_with_no_offset() -> None:
    wanting = Stage(name="f", module="m", argv=(), needs_at=True)

    with pytest.raises(ValueError, match="must carry a UTC offset"):
        with_instant(wanting, dt.datetime(2026, 11, 4, 21, 0))


# --- fitting the champion: the store seams are replaced and every read is recorded -------------


@dataclasses.dataclass(frozen=True)
class _Read:
    kind: str
    symbol: str
    end: dt.date


@functools.cache
def _synthetic_store() -> tuple[pd.DataFrame, dict[int, pd.DataFrame], tuple[dt.date, ...]]:
    """SPY's bars and every exogenous series from 2021 to mid-2023, and the targets built from it.

    The shared synthetic panel, lengthened: its own seven months leave h=66 short of the 250
    training rows the walk-forward asks for. Built once; nothing here mutates it, and
    ``truncate`` hands back copies. It is in memory, so no test below reads a store.
    """
    import test_truncation_equivalence as equivalence

    calendar = get_calendar(load_settings())
    with (
        mock.patch.object(equivalence, "SYNTHETIC_FIRST", dt.date(2021, 1, 4)),
        mock.patch.object(equivalence, "SYNTHETIC_LAST", dt.date(2023, 6, 30)),
    ):
        synthetic = equivalence._synthetic(calendar)
    bars = synthetic.panel[synthetic.panel["symbol"] == "SPY"].reset_index(drop=True)
    frame = walkforward.target_panel_for(bars, calendar)
    targets = {
        horizon: build_targets(frame, horizon=horizon, calendar=calendar) for horizon in HORIZONS
    }
    return synthetic.panel, targets, synthetic.sessions


_FITTED = "2023-06-30"  # a session every configuration can be fitted at
_THIN = "2022-05-31"  # a session where h=1, 5 and 22 fit and h=66 has 247 training rows of 250


def _fake_store(
    monkeypatch: pytest.MonkeyPatch,
    *,
    universe: tuple[str, ...] = ("SPY",),
    missing: frozenset[str] = frozenset(),
    dev_end: dt.date | None = None,
) -> list[_Read]:
    """Replace the three seams ``forecast`` reaches the world through; return the reads made."""
    panel, targets, _ = _synthetic_store()
    reads: list[_Read] = []
    settings = load_settings()
    if dev_end is not None:
        settings = dataclasses.replace(
            settings, splits=dataclasses.replace(settings.splits, dev_end=dev_end)
        )
    settings = dataclasses.replace(settings, universe=universe)

    def fake_panel(_settings: Settings, symbol: str, *, end: dt.date, report: object = None):  # type: ignore[no-untyped-def]
        reads.append(_Read("panel", symbol, end))
        if symbol in missing:
            raise DatasetNotFound(f"no bars for {symbol}")
        return truncate(panel, end)

    def fake_targets(_settings: Settings, symbol: str, horizon: int, *, end: dt.date):  # type: ignore[no-untyped-def]
        reads.append(_Read("targets", symbol, end))
        return truncate(targets[horizon], end)

    monkeypatch.setattr(forecast, "load_settings", lambda: settings)
    monkeypatch.setattr(forecast, "load_curated_panel", fake_panel)
    monkeypatch.setattr(forecast, "load_targets", fake_targets)
    monkeypatch.setattr(forecast, "git_state", lambda scope=None: ("e" * 40, False))
    return reads


def _argv(root: Path, as_of: str) -> list[str]:
    return ["--as-of", as_of, "--at", _AT.isoformat(), "--root", str(root)]


def _fit_ledger(
    root: Path, symbols: tuple[str, ...] = ("SPY",), cohort: str = "phase2-baseline"
) -> None:
    """A ledger naming ``har_levels`` the winner of every configuration of ``symbols``."""
    _ledger(
        root,
        [
            _trial(model, value, symbol=symbol, horizon=horizon, cohort=cohort)
            for symbol in symbols
            for horizon in HORIZONS
            for model, value in (("har_levels", -8.0), ("random_walk", -7.0))
        ],
    )


def _digest(path: Path) -> str | None:
    return hashlib.md5(path.read_bytes()).hexdigest() if path.exists() else None


def test_main_fits_the_champion_and_writes_one_line_per_configuration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _fit_ledger(tmp_path)
    _fake_store(monkeypatch)

    code = forecast.main(_argv(tmp_path, _FITTED))

    out = capsys.readouterr().out
    lines = _read(tmp_path)
    assert code == 0
    assert [(line["symbol"], line["horizon"]) for line in lines] == [("SPY", h) for h in HORIZONS]
    for line in lines:
        assert line["at"] == _AT.isoformat()
        assert line["as_of"] == _FITTED
        value = line["value"]
        assert isinstance(value, float) and math.isfinite(value) and value > 0
        observations = line["observations"]
        assert isinstance(observations, int) and observations >= 250
        champion = line["champion"]
        assert isinstance(champion, dict)
        assert champion["model"] == "har_levels"
        assert champion["kind"] == PSEUDO_KIND
        assert champion["git_sha"] == "e" * 40
        assert len(str(champion["definition_hash"])) == 64
    assert "wrote 4 forecast line(s)" in out
    assert "PSEUDO-CHAMPION" in out and "winner of the latest dev-window ledger run" in out
    assert "NOT the registered champion" in out
    assert out.count("kind=pseudo") == 4, "each configuration's champion is printed as a pseudo one"
    assert "as_of 2023-06-30" in out


def test_main_refuses_a_missing_as_of_rather_than_defaulting(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        forecast.main(["--at", _AT.isoformat(), "--root", str(tmp_path)])

    assert exit_info.value.code == 2
    assert "the following arguments are required: --as-of" in capsys.readouterr().err


def test_main_refuses_a_missing_instant_rather_than_reading_a_clock(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        forecast.main(["--as-of", _FITTED, "--root", str(tmp_path)])

    assert exit_info.value.code == 2
    assert "the following arguments are required: --at" in capsys.readouterr().err


def test_main_refuses_an_instant_with_no_offset(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        forecast.main(["--as-of", _FITTED, "--at", "2026-11-04T21:00:00", "--root", str(tmp_path)])

    assert exit_info.value.code == 2
    assert "must carry a UTC offset" in capsys.readouterr().err


def test_main_refuses_an_unparseable_as_of(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        forecast.main(["--as-of", "yesterday", "--at", _AT.isoformat(), "--root", str(tmp_path)])

    assert exit_info.value.code == 2
    assert "invalid" in capsys.readouterr().err


def test_main_names_every_refused_configuration_and_the_reason(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _ledger(tmp_path, [_trial("a", -8.0), _trial("b", -7.0)])
    reads = _fake_store(monkeypatch, universe=("SPY", "QQQ"))

    code = forecast.main(_argv(tmp_path, _FITTED))

    out = capsys.readouterr().out
    assert code == 1
    assert "refused QQQ h1: the ledger does not cover" in out
    assert "refused SPY h5: the ledger does not cover" in out
    # SPY h1 is covered but its champion "a" is in no cohort the ledger could rebuild a model from.
    assert "refused SPY h1: cohort 'phase2-shootout' holds no model 'a'" in out
    assert not forecast_log_path(tmp_path).exists()
    # A refusal at the champion never touched the store: the champion is derived first.
    assert reads == []


def test_the_value_is_what_the_walk_forward_gives_that_model_at_that_origin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Not a second fit: the same model at the same origin through ``evaluate`` with the whole
    baseline cohort must give the number on the line, and the observations the fit consumed."""
    _fit_ledger(tmp_path)
    _fake_store(monkeypatch)
    panel, targets, _ = _synthetic_store()
    origin = dt.date.fromisoformat(_FITTED)
    calendar = get_calendar(load_settings())

    forecast.main(_argv(tmp_path, _FITTED))

    for line in _read(tmp_path):
        horizon = line["horizon"]
        assert isinstance(horizon, int)
        evaluation = walkforward.evaluate(
            panel,
            truncate(targets[horizon], origin),
            [origin],
            symbol="SPY",
            horizon=horizon,
            calendar=calendar,
        )
        (result,) = evaluation.results
        assert line["value"] == result.forecasts["har_levels"]
        assert line["observations"] == result.training_rows


@pytest.mark.parametrize(
    ("as_of", "expected_end"),
    [
        (_FITTED, dt.date(2023, 6, 30)),
        ("2025-12-31", dt.date(2025, 12, 31)),
        ("2026-01-02", dt.date(2025, 12, 31)),
        ("2026-11-04", dt.date(2025, 12, 31)),
    ],
)
def test_the_store_is_read_to_the_earlier_of_the_date_and_dev_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, as_of: str, expected_end: dt.date
) -> None:
    _fit_ledger(tmp_path)
    reads = _fake_store(monkeypatch)

    forecast.main(_argv(tmp_path, as_of))

    dev_end = load_settings().splits.dev_end
    assert reads, "the stage read nothing, so this pins nothing"
    assert {read.end for read in reads} == {expected_end}
    assert all(read.end <= dev_end for read in reads)


def test_after_a_committed_reveal_the_store_is_read_to_the_date_and_the_day_is_forecast(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """R242: past ``dev_end``, once revealed, the read reaches ``--as-of`` and each line is written.

    The fake store's ``dev_end`` is moved before the fitted date, so the date is past it; the
    sealed twin below is the same run without the reveal.
    """
    import volab.store as store

    _fit_ledger(tmp_path)
    reads = _fake_store(monkeypatch, dev_end=dt.date(2023, 3, 31))
    monkeypatch.setattr(store, "_reveal_committed", lambda splits: True)

    code = forecast.main(_argv(tmp_path, _FITTED))

    out = capsys.readouterr().out
    assert code == 0
    assert {read.end for read in reads} == {dt.date(2023, 6, 30)}
    assert [line["as_of"] for line in _read(tmp_path)] == [_FITTED] * len(HORIZONS)
    assert "the reveal has not happened" not in out
    assert "NOT the registered champion" in out


def test_without_a_committed_reveal_the_same_date_is_read_to_dev_end_and_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fit_ledger(tmp_path)
    reads = _fake_store(monkeypatch, dev_end=dt.date(2023, 3, 31))

    assert forecast.main(_argv(tmp_path, _FITTED)) == 1

    assert {read.end for read in reads} == {dt.date(2023, 3, 31)}
    assert not forecast_log_path(tmp_path).exists()


def test_the_bound_is_the_configured_dev_end_and_not_a_constant(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fit_ledger(tmp_path)
    reads = _fake_store(monkeypatch, dev_end=dt.date(2023, 3, 31))

    forecast.main(_argv(tmp_path, _FITTED))

    assert {read.end for read in reads} == {dt.date(2023, 3, 31)}


def test_a_date_past_dev_end_is_refused_at_every_configuration_and_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Direct invocation past ``dev_end`` is not a way round the seal: the read stops at
    ``dev_end``, the panel therefore ends before the date, and a forecast for a day the data does
    not reach is refused rather than made from an earlier one."""
    _fit_ledger(tmp_path)
    _fake_store(monkeypatch)

    code = forecast.main(_argv(tmp_path, "2026-11-04"))

    out = capsys.readouterr().out
    assert code == 1
    assert out.count("refused SPY h") == 4
    assert "ends at 2023-06-30, before the as-of 2026-11-04" in out
    assert not forecast_log_path(tmp_path).exists()


def test_a_configuration_that_cannot_be_fitted_is_refused_and_the_others_still_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _fit_ledger(tmp_path)
    _fake_store(monkeypatch)

    code = forecast.main(_argv(tmp_path, _THIN))

    out = capsys.readouterr().out
    assert code == 1, "a day with a refusal in it must not exit as a success"
    assert [line["horizon"] for line in _read(tmp_path)] == [1, 5, 22]
    assert "refused SPY h66: only 247 knowable training row(s)" in out
    assert "wrote 3 forecast line(s)" in out
    assert "refusing: 1 configuration(s)" in out


def test_a_symbol_whose_panel_cannot_be_read_is_refused_at_each_of_its_horizons(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _fit_ledger(tmp_path, symbols=("SPY", "QQQ"))
    _fake_store(monkeypatch, universe=("SPY", "QQQ"), missing=frozenset({"QQQ"}))

    code = forecast.main(_argv(tmp_path, _FITTED))

    out = capsys.readouterr().out
    assert code == 1
    assert {(line["symbol"], line["horizon"]) for line in _read(tmp_path)} == {
        ("SPY", h) for h in HORIZONS
    }
    assert out.count("refused QQQ h") == 4
    assert "no bars for QQQ" in out


class _Skipper:
    """A champion whose own fit declines, as a GARCH that did not converge does (R87)."""

    name = "har_levels"
    fit_depends_on_horizon = True
    domain = Domain()

    def fit(self, view: object) -> object:
        raise ModelSkip("the optimiser did not converge")


class _ShortBreathed:
    """A champion that answers h=1 only, as EGARCH does, and returns a constant when asked."""

    name = "har_levels"
    fit_depends_on_horizon = False
    domain = Domain(max_horizon=1)

    def fit(self, view: object) -> object:
        class Fitted:
            observations = 7

            def forecast(self, horizon: int) -> Forecast:
                return Forecast(2.5e-5, 7)

        return Fitted()


def test_a_champion_that_skips_its_own_fit_is_refused_with_its_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _fit_ledger(tmp_path)
    _fake_store(monkeypatch)
    monkeypatch.setattr(forecast, "champion_model", lambda champion: _Skipper())

    code = forecast.main(_argv(tmp_path, _FITTED))

    out = capsys.readouterr().out
    assert code == 1
    assert out.count("refused SPY h") == 4
    assert "the optimiser did not converge" in out
    assert not forecast_log_path(tmp_path).exists()


def test_a_champion_is_not_asked_a_horizon_it_does_not_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _fit_ledger(tmp_path)
    _fake_store(monkeypatch)
    monkeypatch.setattr(forecast, "champion_model", lambda champion: _ShortBreathed())

    code = forecast.main(_argv(tmp_path, _FITTED))

    out = capsys.readouterr().out
    assert code == 1
    assert [line["horizon"] for line in _read(tmp_path)] == [1]
    assert "refused SPY h5: 'har_levels' answers h<=1" in out


def test_a_champion_that_names_its_horizons_is_refused_in_those_words(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    class _NoH1(_ShortBreathed):
        domain = Domain(max_horizon=66, horizons=(5, 22, 66))

    _fit_ledger(tmp_path)
    _fake_store(monkeypatch)
    monkeypatch.setattr(forecast, "champion_model", lambda champion: _NoH1())

    assert forecast.main(_argv(tmp_path, _FITTED)) == 1

    assert "refused SPY h1: 'har_levels' answers h in {5, 22, 66}" in capsys.readouterr().out


def test_a_non_finite_forecast_is_refused_rather_than_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _fit_ledger(tmp_path)
    _fake_store(monkeypatch)
    monkeypatch.setattr(
        walkforward, "_har_levels_forecast", lambda *_: (float("nan"), 9), raising=True
    )

    code = forecast.main(_argv(tmp_path, _FITTED))

    assert code == 1
    assert "refused SPY h1: the fit gave a non-finite forecast (nan)" in capsys.readouterr().out
    assert not forecast_log_path(tmp_path).exists()


def test_a_second_run_of_a_written_day_adds_nothing_and_succeeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _fit_ledger(tmp_path)
    _fake_store(monkeypatch)
    forecast.main(_argv(tmp_path, _FITTED))
    first = _digest(forecast_log_path(tmp_path))
    capsys.readouterr()

    code = forecast.main(_argv(tmp_path, _FITTED))

    out = capsys.readouterr().out
    assert code == 0
    assert _digest(forecast_log_path(tmp_path)) == first
    assert out.count("already in the log") == 4
    assert "wrote 0 forecast line(s)" in out


def test_retrying_a_partly_refused_day_neither_duplicates_nor_rewrites_the_lines_it_has(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _fit_ledger(tmp_path)
    _fake_store(monkeypatch)
    forecast.main(_argv(tmp_path, _THIN))
    first = _digest(forecast_log_path(tmp_path))
    capsys.readouterr()

    code = forecast.main(_argv(tmp_path, _THIN))

    out = capsys.readouterr().out
    assert code == 1, "the refused configuration is still refused, so the day is still not done"
    assert _digest(forecast_log_path(tmp_path)) == first
    assert out.count("already in the log") == 3
    assert "refused SPY h66" in out


def test_a_forecast_is_not_a_trial_so_no_ledger_is_written_or_created(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fit_ledger(tmp_path)
    _fake_store(monkeypatch)

    def tripwire(*args: object, **kwargs: object) -> int:
        raise AssertionError("a forecast stage appended a trial")

    monkeypatch.setattr(walkforward, "append_trials", tripwire)
    repo_trials = _REPO_ROOT / "data" / "trials.jsonl"
    repo_comparisons = _REPO_ROOT / "data" / "comparisons.jsonl"
    before = (_digest(tmp_path / "data" / "trials.jsonl"), _digest(repo_trials))
    before_repo = (_digest(repo_comparisons), _digest(_REPO_ROOT / "data" / "decisions.jsonl"))

    assert forecast.main(_argv(tmp_path, _FITTED)) == 0

    assert (_digest(tmp_path / "data" / "trials.jsonl"), _digest(repo_trials)) == before
    assert (
        _digest(repo_comparisons),
        _digest(_REPO_ROOT / "data" / "decisions.jsonl"),
    ) == before_repo
    assert sorted(p.name for p in (tmp_path / "data").iterdir()) == [
        "forecasts.jsonl",
        "trials.jsonl",
    ]


def test_a_refusing_stage_in_a_fresh_interpreter_exits_one_and_says_what_it_is(
    tmp_path: Path,
) -> None:
    """The refusal as an unattended job meets it, with no store read: the ledger is empty, so
    every configuration is refused at the champion, which is derived before any panel is read."""
    repo_log = _REPO_ROOT / FORECAST_LOG
    before = _digest(repo_log)

    completed = subprocess.run(
        [sys.executable, "-m", "volab.daily.forecast", *_argv(tmp_path, _FITTED)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 1
    assert "NOT the registered champion" in completed.stdout
    assert "the trial ledger is empty" in completed.stdout
    assert "wrote 0 forecast line(s)" in completed.stdout
    assert not forecast_log_path(tmp_path).exists()
    assert _digest(repo_log) == before, "the child moved the repository's own forecast log"


# --- the repository's own forecast log is left exactly as it was found -------------------------


def _assert_log_unchanged(before: str | None, after: str | None, path: Path) -> None:
    """``path`` holds what it held: the same bytes, or the same absence.

    ``before`` and ``after`` are ``_digest`` readings, so ``None`` is "absent at that moment" and
    absent both times passes, as does present both times with the same bytes. Each of the three
    ways this can fail names itself first, so a witness can match the one branch it means.
    """
    if before is None:
        how = f"created: {path} did not exist before and does now"
    elif after is None:
        how = f"removed: {path} existed before and does not now"
    else:
        how = f"changed: {path} holds different bytes than it did"
    assert after == before, how


@pytest.fixture(autouse=True)
def _forbid_changing_the_repositorys_forecast_log() -> Iterator[None]:
    """Report any test in this file that creates, changes or removes ``data/forecasts.jsonl``.

    The floor under the whole file, present tests and future ones: each writes under its own
    ``tmp_path``, and the repository's own log belongs to whatever real run wrote it. What is
    read is bytes and existence, so a byte-identical rewrite is no complaint and neither is
    absence both times; a file created, changed or removed is one, raised in teardown.

    "Reported" and not "failed", precisely: an ``AssertionError`` raised in teardown is an error
    against the teardown, so pytest counts the test itself as passed and its teardown as an
    error, and exits 1. That is as loud as a failure and is what the floor needs -- it is simply
    not a failed test, and a reader scanning the summary for one would not find it.

    Reading "as it was found" rather than "absent" is the point. The daily job can legitimately
    run in a checkout, and once it has, "absent" is false while the code is correct -- but a test
    that writes the repository's own log is still reported here.

    Function-scoped: one reading per test, taken before it runs and compared when it ends, so the
    window is one test wide. That is the narrowest attribution available and not a proof of
    authorship: whatever moves the log inside the window is charged to the test *in flight*, so a
    real daily run overlapping a suite run would be charged to an innocent test -- the same class
    of false red this guard's byte comparison removed, narrowed to one test's window rather than
    abolished. A wider scope would be worse: one comparison when that scope ends, charged to the
    last test it covered.
    """
    path = _REPO_ROOT / FORECAST_LOG
    before = _digest(path)
    yield
    _assert_log_unchanged(before, _digest(path), path)


def test_a_forecast_log_a_test_created_is_not_unchanged(tmp_path: Path) -> None:
    path = tmp_path / "forecasts.jsonl"
    before = _digest(path)

    path.write_text('{"planted": true}\n', encoding="utf-8")

    with pytest.raises(AssertionError, match=r"^created\b"):
        _assert_log_unchanged(before, _digest(path), path)


def test_a_forecast_log_a_test_changed_in_place_is_not_unchanged(tmp_path: Path) -> None:
    """The bytes and not merely the existence: this rewrite keeps the length."""
    path = tmp_path / "forecasts.jsonl"
    path.write_text('{"n": 1}\n', encoding="utf-8")
    before = _digest(path)

    path.write_text('{"n": 2}\n', encoding="utf-8")

    with pytest.raises(AssertionError, match=r"^changed\b"):
        _assert_log_unchanged(before, _digest(path), path)


def test_a_forecast_log_a_test_removed_is_not_unchanged(tmp_path: Path) -> None:
    path = tmp_path / "forecasts.jsonl"
    path.write_text('{"n": 1}\n', encoding="utf-8")
    before = _digest(path)

    path.unlink()

    with pytest.raises(AssertionError, match=r"^removed\b"):
        _assert_log_unchanged(before, _digest(path), path)


def test_a_forecast_log_still_present_with_its_own_bytes_is_unchanged(tmp_path: Path) -> None:
    """The comparison is not trivially red: two readings with nothing in between agree."""
    path = tmp_path / "forecasts.jsonl"
    path.write_text('{"n": 1}\n', encoding="utf-8")

    _assert_log_unchanged(_digest(path), _digest(path), path)


def test_a_forecast_log_absent_before_and_after_is_unchanged(tmp_path: Path) -> None:
    """Absence is a reading and not a failure -- the checkout where the daily job never ran."""
    path = tmp_path / "forecasts.jsonl"

    before = _digest(path)

    assert before is None
    _assert_log_unchanged(before, _digest(path), path)


def test_the_guard_reports_the_log_it_watches_being_created(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The fixture's own body, stepped against a fake root: it reads a path and it compares.

    The five witnesses above call ``_assert_log_unchanged`` directly, which leaves the body that
    calls it unwitnessed: cut it to a bare ``yield``, or point it at ``_REPO_ROOT /
    "nowhere.jsonl"``, and every one of them still passes. Here the first ``next`` runs the setup
    that takes the ``before`` reading and the second runs the teardown, so under either mutant
    the teardown has nothing to say and this is the test that notices.

    Patching the module global cannot reach the autouse instance already covering this test. That
    instance resolved its own ``path`` from ``_REPO_ROOT`` during its setup, before this body
    ran, and holds it in a local; so the repository's own log stays under guard while the
    instance stepped here watches ``tmp_path``.
    """
    monkeypatch.setattr(sys.modules[__name__], "_REPO_ROOT", tmp_path)
    (tmp_path / "data").mkdir()
    body = _forbid_changing_the_repositorys_forecast_log._fixture_function

    with contextlib.closing(body()) as guard:
        next(guard)
        (tmp_path / FORECAST_LOG).write_text('{"planted": true}\n', encoding="utf-8")

        # ``next``'s default and not a bare call: under either mutant the teardown says nothing
        # and the generator just ends, which DID NOT RAISE names and a StopIteration does not.
        with pytest.raises(AssertionError, match=r"^created\b"):
            next(guard, None)


def test_the_guard_passes_a_log_already_there_and_a_write_beside_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same body, not trivially red, and watching one file rather than its directory.

    The checkout where the daily job has already run: the log exists before this test and is
    untouched by it, and the write goes elsewhere under ``data``. The body must complete, which
    is what makes two plausible over-reaches red. A teardown asking ``not path.exists()`` rather
    than comparing bytes -- the assertion the byte comparison replaced -- makes this the one
    failed test in the file. It errors every test here as well, this one included, but only
    because the repository's own log exists in this checkout: those errors are a fact about the
    checkout, where this failure is a fact about the fixture. A teardown reading the whole of
    ``path.parent`` rather than the one file is red here and in the test above.

    The note in the test above about the outer autouse instance applies here unchanged.
    """
    monkeypatch.setattr(sys.modules[__name__], "_REPO_ROOT", tmp_path)
    (tmp_path / "data").mkdir()
    (tmp_path / FORECAST_LOG).write_text('{"a real run wrote this": true}\n', encoding="utf-8")
    body = _forbid_changing_the_repositorys_forecast_log._fixture_function

    with contextlib.closing(body()) as guard:
        next(guard)
        (tmp_path / "data" / "other.jsonl").write_text('{"n": 1}\n', encoding="utf-8")

        with pytest.raises(StopIteration):
            next(guard)


def test_the_forecast_log_guard_is_autouse_and_function_scoped(
    request: pytest.FixtureRequest,
) -> None:
    """Who the guard above is called for, which the witnesses do not say.

    They show that ``_assert_log_unchanged`` bites and that the body calling it reads
    ``_REPO_ROOT / FORECAST_LOG``; drop ``autouse=True`` and every one of them still passes,
    while of the tests here only the two that measure the log inline would still check it. So:
    the fixture is in this test's closure although this test does not ask for it, and it is
    function-scoped -- a wider scope compares once, when that scope ends, and reports the error
    against the last test it covered rather than against the test in flight when the log moved.

    ``_fixture_function_marker`` is pytest's own record of the arguments the decorator was given;
    on pytest 9 a fixture is a ``FixtureFunctionDefinition`` and that is where it is kept.
    """
    marker = _forbid_changing_the_repositorys_forecast_log._fixture_function_marker

    assert "_forbid_changing_the_repositorys_forecast_log" in request.fixturenames
    assert (marker.autouse, marker.scope) == (True, "function")


# --- finding the champion's model: the leaderboard's cohort name is the way back ---------------


def test_the_baseline_champion_is_found_in_the_baseline_cohort() -> None:
    champion = PseudoChampion(
        symbol="SPY", horizon=1, loss="qlike", model="har_semilog", value=-8.0, origins=10,
        cohort="phase2-baseline", run_at="2026-10-28T08:00:00+00:00", run_sha="f" * 40,
    )  # fmt: skip

    assert champion_model(champion).name == "har_semilog"


def test_a_shootout_champion_is_found_in_the_registry_of_named_cohorts() -> None:
    champion = PseudoChampion(
        symbol="SPY", horizon=1, loss="qlike", model="egarch11_skewt", value=-8.0, origins=10,
        cohort="phase2-shootout", run_at="2026-10-28T08:00:00+00:00", run_sha="f" * 40,
    )  # fmt: skip

    model = champion_model(champion)

    assert model.name == "egarch11_skewt"
    assert not model.domain.answers(5), "the model found must be the one that declares h<=1"


def test_a_cohort_nobody_can_rebuild_is_refused_by_name() -> None:
    champion = PseudoChampion(
        symbol="SPY", horizon=1, loss="qlike", model="har_levels", value=-8.0, origins=10,
        cohort="a-cohort-from-nowhere", run_at="2026-10-28T08:00:00+00:00", run_sha="f" * 40,
    )  # fmt: skip

    with pytest.raises(NoChampionError, match="cohort 'a-cohort-from-nowhere' is not one"):
        champion_model(champion)


def test_a_model_the_named_cohort_does_not_hold_is_refused_by_name() -> None:
    champion = PseudoChampion(
        symbol="SPY", horizon=1, loss="qlike", model="har_fantasy", value=-8.0, origins=10,
        cohort="phase2-baseline", run_at="2026-10-28T08:00:00+00:00", run_sha="f" * 40,
    )  # fmt: skip

    with pytest.raises(NoChampionError, match="cohort 'phase2-baseline' holds no model 'har_fan"):
        champion_model(champion)


# --- no private name crosses a package boundary ------------------------------------------------


_DAILY_PACKAGE = "volab.daily"
# A relative import that climbs past ``volab`` has no module to name, so it is reported under this
# owner rather than dropped: a spelling the scan cannot resolve is not a spelling it clears.
_ABOVE_VOLAB = "a relative import above volab"


def _dotted(node: ast.expr) -> str | None:
    """The dotted spelling of ``node`` when it is a name or a chain of attributes rooted at one.

    ``None`` for a chain rooted at anything else -- a call, a subscript, a literal -- because there
    is no name to resolve such a root through.
    """
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    parts.append(node.id)
    return ".".join(reversed(parts))


def _through(dotted: str | None, bound: dict[str, str]) -> str | None:
    """``dotted`` with its root replaced by the module that root is bound to.

    ``None`` when there is nothing to resolve: no chain at all, or a root no import in the file
    bound.
    """
    if dotted is None:
        return None
    root, _, rest = dotted.partition(".")
    if root not in bound:
        return None
    return f"{bound[root]}.{rest}" if rest else bound[root]


def _imported_module(node: ast.ImportFrom) -> str:
    """The module ``node`` imports from, a relative spelling resolved against ``volab.daily``.

    Every source ``_daily_sources`` yields lives in that package, so level 1 is ``volab.daily`` and
    level 2 is ``volab``. A level that climbs above ``volab`` names no module this scan can resolve
    and is reported under ``_ABOVE_VOLAB`` rather than cleared.
    """
    if node.level == 0:
        return node.module or ""
    parts = _DAILY_PACKAGE.split(".")
    if node.level > len(parts):
        return _ABOVE_VOLAB
    base = ".".join(parts[: len(parts) - node.level + 1])
    return f"{base}.{node.module}" if node.module else base


def _is_foreign(owner: str) -> bool:
    """Whether ``owner`` is a ``volab`` package other than ``volab.daily`` or a submodule of it.

    Both boundaries are tested with the dot, so ``volab.dailyx`` is foreign and ``volabx`` is not
    ``volab`` at all. The owner ``_imported_module`` invents for an import that climbs above
    ``volab`` is foreign too: a module this scan cannot name is not one it can clear.
    """
    if owner.startswith(_ABOVE_VOLAB):
        return True
    if owner == _DAILY_PACKAGE or owner.startswith(f"{_DAILY_PACKAGE}."):
        return False
    return owner == "volab" or owner.startswith("volab.")


def _foreign_reference(resolved: str) -> str | None:
    """``"<name> from <owner>"`` when the dotted path ``resolved`` crosses the boundary, else None.

    The last component is the name and everything before it the owner, so a path of one component
    -- a bare name, owned by nothing -- names no boundary to cross. A dunder is a module's own
    public surface (``m.__file__``), not another package's business, so it is excluded.
    """
    owner, _, name = resolved.rpartition(".")
    if not owner or not _is_foreign(owner):
        return None
    if name.startswith("__") and name.endswith("__"):
        return None
    return f"{name} from {owner}"


def _foreign_references(source: str) -> list[str]:
    """Every name ``source`` reaches that belongs to a ``volab`` package other than ``volab.daily``
    and its submodules, public or private alike but never a dunder, as ``"<name> from <owner>"``.

    Its reach, one spelling at a time. ``import volab.leaderboard`` binds the root it makes
    available, ``volab``, to ``volab``; ``import volab.leaderboard as m`` binds ``m`` to the whole
    dotted module; either way the statement itself reports ``leaderboard from volab``.
    ``from <module> import x as y`` reports ``x`` against the module -- a relative spelling
    resolved by ``_imported_module``, which fails closed above ``volab`` -- and binds ``y`` (or
    ``x``, unaliased) to ``<module>.x``, so an attribute off it resolves too. An attribute chain
    is flattened by ``_dotted`` and its root mapped through those bindings, as is the first
    argument of ``getattr(<binding>, "name")`` when the second argument is a constant string.
    Every node of a chain is judged, not just the outermost, which is why one chain can yield
    several entries: ``m._ranked.index`` reports ``_ranked`` as a name of its own rather than
    burying it in the owner of ``index``. A dunder is the one name never reported, whatever it is
    reached off: ``m.__file__`` is a module's own public surface, not another package's business.

    Its bounds, equally. Bindings come from ``import`` statements alone, and are file-global and
    flow-insensitive: a local or parameter that shadows one still resolves to the module, and a
    binding reassigned at runtime still reads as its import. Nothing dynamic is followed --
    ``importlib.import_module``, ``__import__``, subscripting ``__dict__``, a ``getattr`` whose
    name is computed -- nor is a chain whose root is a call or a subscript. The ``getattr`` match
    is positional, over the two- and three-argument forms alike, so ``getattr(m, name="_x")`` is
    not followed either; CPython rejects that call too, ``getattr`` being positional-only, so it
    is a spelling no module can use rather than a gap one could walk through. A star import is
    reported, but not as a name: ``from volab.leaderboard import *``
    yields the pseudo-entry ``* from volab.leaderboard``, and since the scan never opens the
    module it names, a star import of a package whose ``__all__`` exported an underscore name
    would carry that name in unreported.

    Privacy is judged on the reached name alone and never on the owner. One way round that reads
    as a clearance: ``from volab.ingest._http import fetch`` is reported here as the foreign
    reference it is, but the name it reaches is public and ``_private_imports`` drops it. The
    other way round it reads as an accusation, which is the practical consequence -- a
    single-underscore name that *is* public API, reached off an object imported from another
    ``volab`` package, is reported as a private import. ``volab.daily.__init__`` already
    imports ``Region`` from ``volab.config``, so one line adding ``Region._member_names_`` would
    be reported as ``_member_names_ from volab.config.Region``; ``_make``, ``_fields``,
    ``_replace`` and ``_asdict`` reached off an imported ``NamedTuple`` are the same shape.
    Nothing under ``daily`` reaches such a name today, so this is a bound and not a defect.
    """
    tree = ast.parse(source)
    bound: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                bound[alias.asname or root] = alias.name if alias.asname else root
        elif isinstance(node, ast.ImportFrom):
            module = _imported_module(node)
            for alias in node.names:
                bound[alias.asname or alias.name] = f"{module}.{alias.name}"
    found: list[str] = []
    for node in ast.walk(tree):
        resolved: list[str | None]
        if isinstance(node, ast.Import):
            resolved = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            module = _imported_module(node)
            resolved = [f"{module}.{alias.name}" for alias in node.names]
        elif isinstance(node, ast.Attribute):
            resolved = [_through(_dotted(node), bound)]
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "getattr"
            and len(node.args) >= 2
            and isinstance(node.args[1], ast.Constant)
            and isinstance(node.args[1].value, str)
        ):
            owner = _through(_dotted(node.args[0]), bound)
            resolved = [None if owner is None else f"{owner}.{node.args[1].value}"]
        else:
            continue
        found.extend(
            entry
            for path in resolved
            if path is not None and (entry := _foreign_reference(path)) is not None
        )
    return found


def _private_imports(source: str) -> list[str]:
    """The private half of ``_foreign_references``: the names it reports that start with an
    underscore. A package's own privates are its own business; another's are not. That function
    states the reach and the bounds, dunders among them."""
    return [
        entry
        for entry in _foreign_references(source)
        if entry.partition(" from ")[0].startswith("_")
    ]


def test_nothing_under_daily_imports_a_private_name_from_another_package() -> None:
    sources = _daily_sources()

    assert {"forecast", "champion", "runner", "runlog"} <= sources.keys()
    for name, source in sources.items():
        assert _private_imports(source) == [], name


@pytest.mark.parametrize(
    ("planted", "expected"),
    [
        ("from volab.leaderboard import _ranked\n", "_ranked from volab.leaderboard"),
        (
            "from volab.leaderboard import TrialLine, _ranked, read_trials\n",
            "_ranked from volab.leaderboard",
        ),
        (
            "from volab.walkforward import _har_levels_forecast as h\n",
            "_har_levels_forecast from volab.walkforward",
        ),
        ("import volab.leaderboard as m\n\nm._ranked\n", "_ranked from volab.leaderboard"),
        (
            "import volab.leaderboard\n\nvolab.leaderboard._ranked\n",
            "_ranked from volab.leaderboard",
        ),
        (
            "from volab import leaderboard as lb\n\nlb._ranked\n",
            "_ranked from volab.leaderboard",
        ),
        (
            'import volab.leaderboard as m\n\ngetattr(m, "_ranked")\n',
            "_ranked from volab.leaderboard",
        ),
        ("from ..leaderboard import _ranked\n", "_ranked from volab.leaderboard"),
        ("from volab import _x\n", "_x from volab"),
        ("from ...elsewhere import _x\n", f"_x from {_ABOVE_VOLAB}"),
        ("from volab.dailyx import _x\n", "_x from volab.dailyx"),
    ],
    ids=[
        "imported by name",
        "imported among public names",
        "imported under an alias",
        "an attribute off an aliased module",
        "an attribute off an unaliased dotted chain",
        "an attribute off a submodule imported from the root",
        "getattr with a constant name",
        "a relative import",
        "imported from the root package itself",
        "a relative import that climbs above volab",
        "a package whose name merely starts with daily",
    ],
)
def test_the_private_import_scan_bites_on_a_planted_import(planted: str, expected: str) -> None:
    assert expected in _private_imports(planted)


def test_the_private_import_scan_lets_public_names_and_the_packages_own_through() -> None:
    clean = (
        "from volab.leaderboard import ranked_trials\n"
        "from volab.daily.forecast import _existing_keys\n"
        "from volab.daily import _dated\n"
    )

    assert _private_imports(clean) == []


def test_the_private_import_scan_lets_the_packages_own_privates_through_in_every_spelling() -> None:
    """``volab.daily``'s own privates are its own business, in each of these spellings.

    ``own`` holds six: four imports, an attribute off an imported module, and a ``getattr`` with
    a constant name. Every owner they name is ``volab.daily`` or a submodule of it, so the scan
    reports no foreign reference at all and the private filter is handed nothing to drop -- both
    assertions on ``own`` are empty.

    ``through_the_root`` reaches those same two privates through the root package instead:
    ``volab.daily.forecast._existing_keys`` off an unaliased ``import``, and ``d._dated`` off
    ``from volab import daily as d``. The privates are owned by the daily package there too, so
    they are no foreign reference either; what the scan reports is the step to ``daily`` from
    ``volab`` -- public, and reported twice, once by the ``from`` statement and once by the
    ``volab.daily`` prefix of the attribute chain, which is why that assertion compares a set.
    The filter is what keeps that public step out of ``_private_imports``.
    """
    own = (
        "from volab.daily import _dated\n"
        "from volab.daily.forecast import _existing_keys\n"
        "from .forecast import _existing_keys as e\n"
        "import volab.daily.forecast as f\n"
        "\n"
        "f._existing_keys\n"
        'getattr(f, "_existing_keys")\n'
    )
    through_the_root = (
        "import volab.daily.forecast\n"
        "from volab import daily as d\n"
        "\n"
        "volab.daily.forecast._existing_keys\n"
        "d._dated\n"
    )

    assert _foreign_references(own) == []
    assert _private_imports(own) == []
    assert set(_foreign_references(through_the_root)) == {"daily from volab"}
    assert _private_imports(through_the_root) == []


def test_a_public_foreign_name_is_a_foreign_reference_but_not_a_private_import() -> None:
    """The split itself: public foreign names are seen by the walk, then dropped by the filter."""
    public = (
        "from volab.leaderboard import ranked_trials\n"
        "from volab import leaderboard as lb\n"
        "\n"
        "lb.ranked_trials\n"
    )

    assert "ranked_trials from volab.leaderboard" in _foreign_references(public)
    assert "ranked_trials from volab.leaderboard" not in _private_imports(public)
    assert _private_imports(public) == []


def test_a_dunder_off_a_foreign_binding_is_not_a_private_import() -> None:
    """``m.__file__`` is a module's public surface, not another package's private."""
    dunder = "import volab.leaderboard as m\n\nm.__file__\n"

    assert [entry for entry in _foreign_references(dunder) if "__file__" in entry] == []
    assert _private_imports(dunder) == []


def test_a_third_party_private_is_not_a_private_import() -> None:
    """The rule is about crossing a ``volab`` package boundary; neither of these is one.

    ``pandas`` is nobody's ``volab``. ``volabx`` is the other half of the dot boundary
    ``_is_foreign`` names -- the half ``volab.dailyx`` pins from the inside. Until it was pinned
    here, dropping the dot from that function's last line, so that it read
    ``startswith("volab")`` and swept ``volabx`` in, left every assertion in this file green.
    """
    third_party = "import pandas as pd\n\npd._libs\nfrom pandas._libs import tslibs\n"
    neighbour = "from volabx import _x\n\nimport volabx.thing as t\n\nt._y\n"

    assert _foreign_references(third_party) == []
    assert _private_imports(third_party) == []
    assert _foreign_references(neighbour) == []
    assert _private_imports(neighbour) == []


def test_at_least_these_four_daily_modules_show_a_foreign_reference() -> None:
    """The floor: a scan that matched nothing would report every module as clean.

    ``runner`` is rightly absent -- it imports only from ``volab.daily`` and
    ``volab.daily.runlog``, so it reaches no other package and has nothing to report; ``runlog``
    reaches only ``volab.jsonl``, for its append (R235). Which is
    why this is a floor over four named stems and not a claim about every module: it is satisfied
    by those four whatever else is there, and ``_daily_sources`` states the further bound that a
    module in a subpackage under ``daily/`` is not among the sources at all.
    """
    reaching = {name for name, source in _daily_sources().items() if _foreign_references(source)}

    assert {"__init__", "__main__", "champion", "forecast"} <= reaching


# --- the run verb, end to end on a dev date ----------------------------------------------------

_SHIM = '''\
"""A stage module for tests: the real forecast ``main`` with its three seams reading a pickle.

The stage runner executes ``python -m <module>``, so a test cannot patch a function inside the
child. This module is the real ``volab.daily.forecast.main`` -- same parser, same fit, same writer
-- with ``load_settings``, ``load_curated_panel`` and ``load_targets`` answering from the frames in
the file named by ``--data``, so no real store is read. It honours ``end`` as the store does.
"""
import dataclasses
import pickle
import sys

import volab.daily.forecast as forecast
import volab.daily.runlog as runlog
from volab.config import load_settings
from volab.panel import truncate

argv = sys.argv[1:]
where = argv.index("--data")
panel, targets = pickle.loads(open(argv[where + 1], "rb").read())
del argv[where : where + 2]
settings = dataclasses.replace(load_settings(), universe=("SPY",))

forecast.load_settings = lambda: settings
forecast.load_curated_panel = lambda _s, symbol, *, end, report=None: truncate(panel, end)
forecast.load_targets = lambda _s, symbol, horizon, *, end: truncate(targets[horizon], end)
sys.exit(forecast.main(argv))
'''

_START = dt.datetime(2026, 11, 5, 9, 30, tzinfo=dt.UTC)
_END = dt.datetime(2026, 11, 5, 9, 45, tzinfo=dt.UTC)


def _stages_with_the_real_forecast(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    panel, targets, _ = _synthetic_store()
    data = tmp_path / "store.pickle"
    data.write_bytes(pickle.dumps((panel, targets)))
    probes = tmp_path / "probes"
    probes.mkdir()
    (probes / "probe_ok.py").write_text("print('probe ran')\n", encoding="utf-8")
    (probes / "forecast_shim.py").write_text(_SHIM, encoding="utf-8")
    inherited = os.environ.get("PYTHONPATH")
    monkeypatch.setenv(
        "PYTHONPATH", f"{probes}{os.pathsep}{inherited}" if inherited else str(probes)
    )
    monkeypatch.setattr(
        daily_package,
        "LIVE_STAGES",
        (
            Stage(name="probe", module="probe_ok", argv=()),
            Stage(
                name="forecast",
                module="forecast_shim",
                argv=("--data", str(data), "--root", str(tmp_path)),
                needs_as_of=True,
                needs_at=True,
            ),
        ),
    )
    monkeypatch.setattr(daily_cli, "git_state", lambda scope=None: ("abc1234", False))


def _clock(*instants: dt.datetime):  # type: ignore[no-untyped-def]
    """Yields exactly these instants and raises if asked for another."""
    remaining = iter(instants)
    return lambda: next(remaining)


def test_a_work_plan_on_a_dev_date_completes_done_with_a_forecast_line_per_configuration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fit_ledger(tmp_path)
    _stages_with_the_real_forecast(monkeypatch, tmp_path)
    repo_log = _REPO_ROOT / FORECAST_LOG
    before = _digest(repo_log)

    code = daily_cli.main(["run", "--as-of", _FITTED], root=tmp_path, clock=_clock(_START, _END))

    records = [
        json.loads(text) for text in run_log_path(tmp_path).read_text(encoding="utf-8").splitlines()
    ]
    start, complete = records
    assert code == 0
    assert (start["kind"], complete["kind"]) == ("start", "complete")
    assert complete["outcome"] == "done"
    assert [stage["exit_code"] for stage in complete["stages"]] == [0, 0]
    assert completed_dates(run_log_path(tmp_path)) == frozenset({dt.date.fromisoformat(_FITTED)})
    lines = _read(tmp_path)
    assert [(line["symbol"], line["horizon"]) for line in lines] == [("SPY", h) for h in HORIZONS]
    # The instant on every forecast line is the run's own: the start line's, from the one seam.
    assert {line["at"] for line in lines} == {start["started_at"]} == {_START.isoformat()}
    assert "wrote 4 forecast line(s)" in complete["stages"][1]["output"]
    assert _digest(repo_log) == before, "the run moved the repository's own forecast log"


def test_a_run_whose_forecast_refuses_a_configuration_is_recorded_failed_not_done(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The refusal cannot be mistaken for a success where it matters: the run log. The three
    configurations that could be fitted are written, and the day is still not completed."""
    _fit_ledger(tmp_path)
    _stages_with_the_real_forecast(monkeypatch, tmp_path)

    code = daily_cli.main(["run", "--as-of", _THIN], root=tmp_path, clock=_clock(_START, _END))

    _, complete = [
        json.loads(text) for text in run_log_path(tmp_path).read_text(encoding="utf-8").splitlines()
    ]
    assert code == daily_cli.STAGE_FAILED_EXIT_CODE
    assert complete["outcome"] == "failed"
    assert complete["stages"][1]["exit_code"] == 1
    assert "refused SPY h66" in complete["stages"][1]["output"]
    assert completed_dates(run_log_path(tmp_path)) == frozenset()
    assert [line["horizon"] for line in _read(tmp_path)] == [1, 5, 22]


def test_a_pseudo_champion_is_a_value_object_with_the_run_it_came_from(tmp_path: Path) -> None:
    _ledger(tmp_path, [_trial("a", -8.0), _trial("b", -7.0)])

    champion = pseudo_champion(tmp_path, "SPY", 1)

    assert isinstance(champion, PseudoChampion)
    assert champion.configuration()["model"] == "a"
    assert champion.configuration()["run_sha"] == "f" * 40


def test_the_batch_is_fsynced_and_not_merely_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    synced: list[int] = []
    real_fsync = jsonl.os.fsync

    def recording(descriptor: int) -> None:
        synced.append(descriptor)
        real_fsync(descriptor)

    monkeypatch.setattr(jsonl.os, "fsync", recording)

    append_forecasts([_line(), _line(horizon=1)], root=tmp_path, at=_AT)

    assert len(synced) == 1


# --- P4-08b2 item 1: the registered kind is unreachable, not merely unspelled -----------------


def test_no_spelling_of_registered_reaches_a_fingerprint_because_none_is_accepted() -> None:
    """Every spelling the lexical scan was shown to miss, built at run time, is refused anyway.

    The scan reads source text; these are computed, which is the point -- nothing here can be
    caught by reading the code, and the constructor refuses all of them regardless.
    """
    spellings = [
        "reg" + "istered",
        f"regist{'ered'}",
        "REGISTERED".lower(),
        "".join(["regis", "tered"]),
    ]
    for spelling in spellings:
        with pytest.raises(TypeError):
            Fingerprint(  # type: ignore[call-arg]
                model="m", kind=spelling, git_sha="a", git_dirty=False, definition_hash="b" * 64
            )
        with pytest.raises(ValueError, match="kind"):
            dataclasses.replace(_FINGERPRINT, kind=spelling)


def test_the_pre_reveal_path_has_no_parameter_through_which_a_kind_can_arrive() -> None:
    import inspect

    assert "kind" not in inspect.signature(take_fingerprint).parameters
    assert "kind" not in inspect.signature(pseudo_fingerprint).parameters
    assert "kind" not in inspect.signature(Fingerprint).parameters
    assert "kind" not in inspect.signature(ForecastLine).parameters


def test_take_fingerprint_given_a_kind_by_keyword_is_refused(tmp_path: Path) -> None:
    kind = "".join(["regis", "tered"])

    with pytest.raises(TypeError, match="kind"):
        take_fingerprint(  # type: ignore[call-arg]
            model="m", kind=kind, configuration={}, sources=[], repo_root=tmp_path
        )


def test_the_only_kind_there_is_comes_out_as_the_word_pseudo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The literal, not ``PSEUDO_KIND``: a constant compared with itself cannot notice a rename."""
    monkeypatch.setattr(forecast, "git_state", lambda scope=None: ("c" * 40, False))

    taken = take_fingerprint(model="m", configuration={}, sources=[], repo_root=tmp_path)

    assert taken.kind == "pseudo"
    assert taken.record()["kind"] == "pseudo"
    assert _FINGERPRINT.record()["kind"] == "pseudo"


def test_the_vocabulary_holds_no_registered_kind_to_be_picked_from() -> None:
    """``next(k for k in vocabulary if k != "pseudo")`` found it before; there is nothing now."""
    assert [k for k in getattr(forecast, "_KINDS", ()) if k != "pseudo"] == []


# --- P4-08b2 item 3: the training minimum has one definition here, and the others are watched --

_MINIMUM_TRAINING_CLIS = (
    "src/volab/walkforward/__main__.py",
    "src/volab/compare/__main__.py",
    "src/volab/evaluators/__main__.py",
)


def _minimum_training_defaults(source: str) -> list[object]:
    """The ``default=`` of every ``add_argument("--minimum-training", ...)`` in ``source``."""
    found: list[object] = []
    for node in ast.walk(ast.parse(source)):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "add_argument"
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and node.args[0].value == "--minimum-training"
        ):
            for keyword in node.keywords:
                if keyword.arg == "default" and isinstance(keyword.value, ast.Constant):
                    found.append(keyword.value.value)
    return found


def test_the_minimum_training_is_derived_from_the_fit_it_is_passed_to_and_not_retyped() -> None:
    import inspect

    tree = ast.parse(Path(forecast.__file__).read_text(encoding="utf-8"))
    (value,) = [
        node.value
        for node in tree.body
        if (
            isinstance(node, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "MINIMUM_TRAINING" for t in node.targets)
        )
        or (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == "MINIMUM_TRAINING"
        )
    ]

    assert not isinstance(value, ast.Constant), "a literal is a second definition"
    default = inspect.signature(walkforward.evaluate).parameters["minimum_training"].default
    assert default == forecast.MINIMUM_TRAINING


@pytest.mark.parametrize("relative", _MINIMUM_TRAINING_CLIS)
def test_each_cli_that_writes_the_trial_ledger_defaults_to_the_same_minimum(relative: str) -> None:
    """The drift guard: the CLIs' ``default=`` are literals this module cannot import."""
    source = (_REPO_ROOT / relative).read_text(encoding="utf-8")

    assert _minimum_training_defaults(source) == [forecast.MINIMUM_TRAINING], relative


def test_the_drift_guard_bites_on_a_cli_whose_default_has_moved() -> None:
    moved = 'parser.add_argument("--minimum-training", type=int, default=300)\n'

    assert _minimum_training_defaults(moved) != [forecast.MINIMUM_TRAINING]
    assert _minimum_training_defaults("parser.add_argument('--other', default=250)\n") == []


# --- P4-08b2 item 4: the refusal names the region the date is actually in ---------------------


def _settings_with(*, holdout_end: dt.date) -> Settings:
    base = load_settings()
    return dataclasses.replace(
        base, splits=dataclasses.replace(base.splits, holdout_end=holdout_end)
    )


_HOLDOUT_END = dt.date(2026, 10, 30)


@pytest.mark.parametrize(
    "day",
    [dt.date(2026, 1, 1), dt.date(2026, 3, 2), _HOLDOUT_END],
    ids=["in the seam after dev_end", "mid holdout", "the last holdout day"],
)
def test_a_holdout_date_is_refused_as_sealed(day: dt.date) -> None:
    plan = plan_for(_settings_with(holdout_end=_HOLDOUT_END), day)

    assert plan.outcome == "refused"
    assert plan.stages == ()
    assert plan.reason.startswith(f"{day} is past dev_end 2025-12-31")
    assert "the holdout is sealed" in plan.reason
    assert "live" not in plan.reason
    assert "no key" in plan.reason


@pytest.mark.parametrize(
    "day", [dt.date(2026, 11, 2), dt.date(2026, 11, 4), dt.date(2027, 1, 4)], ids=str
)
def test_a_live_date_is_refused_as_live_and_not_as_the_holdout(day: dt.date) -> None:
    plan = plan_for(_settings_with(holdout_end=_HOLDOUT_END), day)

    assert plan.outcome == "refused"
    assert plan.stages == ()
    assert plan.reason.startswith(f"{day} is past dev_end 2025-12-31")
    assert "in the live region" in plan.reason
    assert "after the holdout window" in plan.reason
    assert "holdout is sealed" not in plan.reason
    assert "no key" in plan.reason


def test_the_wording_follows_the_configured_holdout_end_and_not_a_hardcoded_date() -> None:
    later = _settings_with(holdout_end=dt.date(2027, 6, 30))
    day = dt.date(2026, 11, 4)

    assert "the holdout is sealed" in plan_for(later, day).reason
    assert "live" in plan_for(_settings_with(holdout_end=_HOLDOUT_END), day).reason


@pytest.mark.parametrize("day", [dt.date(2026, 3, 2), dt.date(2026, 11, 4)], ids=str)
def test_both_refusals_exit_one_and_write_nothing_through_the_verb(
    day: dt.date, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        daily_cli, "load_settings", lambda: _settings_with(holdout_end=_HOLDOUT_END)
    )

    code = daily_cli.main(["run", "--as-of", day.isoformat()], root=tmp_path)

    assert code == 1
    assert list(tmp_path.iterdir()) == []


# --- P4-08b2 item 5: what the runner's timeout bounds, and what it does not ------------------

_LEAVER = """\
import os, pathlib, subprocess, sys, time

# A descendant that leaves the stage's process group and keeps the output pipe open.
escaped = subprocess.Popen(["sleep", "30"], start_new_session=True)
pathlib.Path(sys.argv[1]).write_text(str(escaped.pid))
print("stage output", flush=True)
if sys.argv[2] == "hang":
    time.sleep(60)
"""

_HANGER = """\
import os, pathlib, sys, time

pathlib.Path(sys.argv[1]).write_text(str(os.getpid()))
print("before sleep", flush=True)
time.sleep(60)
"""


def _probe_stage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: str, *args: str) -> Stage:
    (tmp_path / "probe_p408b2.py").write_text(source, encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    return Stage(name="probe", module="probe_p408b2", argv=args)


def _kill_quietly(pid_file: Path) -> None:
    import contextlib
    import signal

    if pid_file.exists():
        with contextlib.suppress(ProcessLookupError):
            os.kill(int(pid_file.read_text(encoding="utf-8")), signal.SIGKILL)


def _gone_within(pid: int, seconds: float) -> bool:
    import time

    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.02)
    return False


def test_a_timeout_returns_promptly_even_when_a_descendant_left_the_group_holding_the_pipe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Probed at 6.05 s for a 0.4 s timeout before the read loop stopped waiting for end-of-file."""
    import time

    from volab.daily.runner import TIMED_OUT_EXIT_CODE, run_stages

    pid_file = tmp_path / "escaped.pid"
    stage = _probe_stage(tmp_path, monkeypatch, _LEAVER, str(pid_file), "hang")
    started = time.monotonic()
    try:
        (run,) = run_stages((stage,), timeout_seconds=0.4)
        elapsed = time.monotonic() - started
    finally:
        _kill_quietly(pid_file)

    assert run.timed_out
    assert run.exit_code == TIMED_OUT_EXIT_CODE
    assert "stage output" in run.output
    assert elapsed < 5, elapsed  # the escaped descendant sleeps thirty seconds


def test_a_stage_that_exits_leaving_the_pipe_held_is_not_waited_for_past_its_own_exit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The timeout never applied here (the stage had exited), so the read waited without bound."""
    import time

    from volab.daily.runner import run_stages

    pid_file = tmp_path / "escaped.pid"
    stage = _probe_stage(tmp_path, monkeypatch, _LEAVER, str(pid_file), "exit")
    started = time.monotonic()
    try:
        (run,) = run_stages((stage,), timeout_seconds=30)
        elapsed = time.monotonic() - started
    finally:
        _kill_quietly(pid_file)

    assert (run.exit_code, run.timed_out) == (0, False)
    assert "stage output" in run.output
    assert elapsed < 5, elapsed


def test_an_escaped_descendant_is_left_running_and_that_is_the_stated_bound(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The docstring says own-session descendants are abandoned, not killed; this is that claim."""
    from volab.daily.runner import run_stages

    pid_file = tmp_path / "escaped.pid"
    stage = _probe_stage(tmp_path, monkeypatch, _LEAVER, str(pid_file), "hang")
    try:
        run_stages((stage,), timeout_seconds=0.4)
        escaped = int(pid_file.read_text(encoding="utf-8"))
        os.kill(escaped, 0)  # still there: raises ProcessLookupError if it had been killed
    finally:
        _kill_quietly(pid_file)


def test_an_interrupt_during_a_stage_kills_the_stage_instead_of_abandoning_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ctrl-C reaches ``run``, not the stage's own session; ``run_stages`` must pass it on."""
    from volab.daily import runner

    pid_file = tmp_path / "stage.pid"
    stage = _probe_stage(tmp_path, monkeypatch, _HANGER, str(pid_file))
    real_select = runner.select.select
    calls = 0

    def interrupted(*args: object, **kwargs: object) -> object:
        nonlocal calls
        calls += 1
        if calls > 3:  # let the stage start and print first
            raise KeyboardInterrupt
        return real_select(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(runner.select, "select", interrupted)
    try:
        with pytest.raises(KeyboardInterrupt):
            runner.run_stages((stage,), timeout_seconds=30)
        assert _gone_within(int(pid_file.read_text(encoding="utf-8")), 3)
    finally:
        _kill_quietly(pid_file)


# --- P4-08b2 item 6: what ``run`` says about the clock and about ``root``, executed -----------


class _CountingClock:
    """A clock seam that says how often it was asked, and answers with a fixed instant."""

    def __init__(self, instant: dt.datetime) -> None:
        self.instant = instant
        self.calls = 0

    def __call__(self) -> dt.datetime:
        self.calls += 1
        return self.instant


def test_a_refused_run_given_a_date_never_asks_the_clock(tmp_path: Path) -> None:
    clock = _CountingClock(dt.datetime(2026, 11, 4, 12, tzinfo=dt.UTC))

    code = daily_cli.main(["run", "--as-of", "2026-11-04"], root=tmp_path, clock=clock)

    assert (code, clock.calls) == (1, 0)
    assert list(tmp_path.iterdir()) == []


def test_a_refused_run_without_a_date_asks_the_clock_exactly_once_for_the_date(
    tmp_path: Path,
) -> None:
    """The shipped plist passes no ``--as-of``, so the one read is for "today" and nothing else."""
    clock = _CountingClock(dt.datetime(2026, 11, 4, 17, tzinfo=dt.UTC))

    code = daily_cli.main(["run"], root=tmp_path, clock=clock)

    assert (code, clock.calls) == (1, 1)
    assert list(tmp_path.iterdir()) == []


def test_a_closed_exchange_run_without_a_date_asks_the_clock_once_and_writes_nothing(
    tmp_path: Path,
) -> None:
    saturday = dt.datetime(2025, 12, 13, 17, tzinfo=dt.UTC)
    clock = _CountingClock(saturday)

    code = daily_cli.main(["run"], root=tmp_path, clock=clock)

    assert (code, clock.calls) == (0, 1)
    assert list(tmp_path.iterdir()) == []


def test_an_already_done_run_without_a_date_asks_the_clock_once_and_writes_nothing_more(
    tmp_path: Path,
) -> None:
    from volab.daily.runlog import record_completion, record_start

    log = run_log_path(tmp_path)
    plan = plan_for(load_settings(), _SESSION)
    start = dt.datetime(2025, 12, 15, 21, tzinfo=dt.UTC)
    run_id = record_start(log, plan, at=start, sha="a" * 40, dirty=False)
    record_completion(log, run_id, outcome="done", stages=(), at=start)
    before = log.read_bytes()
    clock = _CountingClock(dt.datetime(2025, 12, 15, 22, tzinfo=dt.UTC))

    code = daily_cli.main(["run"], root=tmp_path, clock=clock)

    assert (code, clock.calls) == (0, 1)
    assert log.read_bytes() == before


def test_the_root_a_run_is_handed_moves_the_run_log_and_no_stage_is_given_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``root`` is the run record's, and the docstring says so: no stage argv carries ``--root``.

    A stage that reads the trial ledger or writes the forecast log takes its own ``--root`` or
    none; an injected ``root`` that was meant to keep ``run`` out of the repository's ``data/``
    would not, which is what the docstring used to claim.
    """
    (tmp_path / "echo_argv_p408b2.py").write_text(
        "import sys\nprint('ARGV', sys.argv[1:])\n", encoding="utf-8"
    )
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    monkeypatch.setattr(
        daily_package,
        "LIVE_STAGES",
        (
            Stage(name="echo", module="echo_argv_p408b2", argv=("one",)),
            Stage(
                name="forecast",
                module="echo_argv_p408b2",
                argv=("two",),
                needs_as_of=True,
                needs_at=True,
            ),
        ),
    )
    repo_log = run_log_path(_REPO_ROOT)
    before = repo_log.stat().st_mtime_ns if repo_log.exists() else None
    clock = _CountingClock(dt.datetime(2025, 12, 15, 21, tzinfo=dt.UTC))

    code = daily_cli.main(["run", "--as-of", _SESSION.isoformat()], root=tmp_path, clock=clock)

    assert code == 0
    assert completed_dates(run_log_path(tmp_path)) == frozenset({_SESSION})
    assert (repo_log.stat().st_mtime_ns if repo_log.exists() else None) == before
    text = run_log_path(tmp_path).read_text(encoding="utf-8")
    assert "ARGV" in text
    assert "--root" not in text
    assert "--as-of" in text  # the stages did receive their arguments, so this is not vacuous
