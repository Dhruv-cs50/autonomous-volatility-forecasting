"""The four matched-IV feature columns, appended last and kept out of the agent vocabulary.

Plan task 2 of ``docs/superpowers/plans/2026-12-05-matched-implied-vol-indices.md``. Synthetic
data only: the panel is ``test_truncation_equivalence``'s, which carries all seven VIX-family
series beside one subject.
"""

from __future__ import annotations

import pandas as pd
import pytest
from test_agent_vocabulary import good, refusal_of
from test_truncation_equivalence import Synthetic, _synthetic

from volab.agent.vocabulary import VOCABULARY, RefusalCode
from volab.compare.cohorts import PHASE3_IV
from volab.config import load_settings
from volab.features.build import (
    FEATURE_COLUMNS,
    MATCHED_IV_COLUMNS,
    MATCHED_IV_SERIES,
    MFIV_COLUMNS,
    SESSIONS_PER_YEAR,
    build_features,
)
from volab.features.targets import build_targets
from volab.panel import EXOGENOUS_READS
from volab.sessions import get_calendar
from volab.walkforward import evaluate, target_panel_for

CALENDAR = get_calendar(load_settings())


@pytest.fixture(scope="module")
def synthetic() -> Synthetic:
    return _synthetic(CALENDAR)


def _as(panel: pd.DataFrame, subject: str) -> pd.DataFrame:
    """The same panel with the subject's bars relabelled as ``subject``."""
    out = panel.copy()
    out.loc[out["symbol"] == "SPY", "symbol"] = subject
    return out


def _without(panel: pd.DataFrame, names: tuple[str, ...]) -> pd.DataFrame:
    return panel[~panel["symbol"].isin(names)].reset_index(drop=True)


def _build(panel: pd.DataFrame, synthetic: Synthetic) -> pd.DataFrame:
    return build_features(panel, through=synthetic.sessions[-1], calendar=CALENDAR)


def _close_by_session(panel: pd.DataFrame, series: str, sessions: pd.Series) -> pd.Series:
    rows = panel[panel["symbol"] == series]
    lookup = dict(zip(pd.to_datetime(rows["as_of"]).dt.date, rows["close"], strict=True))
    return pd.Series([lookup.get(day, float("nan")) for day in sessions], dtype="float64")


def _sessions(table: pd.DataFrame) -> pd.Series:
    return pd.to_datetime(table["as_of"]).dt.date


@pytest.mark.parametrize("subject, series", [("QQQ", "VXN"), ("IWM", "RVX"), ("SPY", "VIX")])
def test_own_iv_follows_the_subject(synthetic: Synthetic, subject: str, series: str) -> None:
    table = _build(_as(synthetic.panel, subject), synthetic)
    expected = _close_by_session(synthetic.panel, series, _sessions(table))
    own = table["iv_own_h22"].astype("float64").reset_index(drop=True)
    assert own.notna().any()
    pd.testing.assert_series_equal(own, expected, check_names=False, check_exact=True)
    variance = (own / 100) ** 2 * (22 / SESSIONS_PER_YEAR)
    pd.testing.assert_series_equal(
        table["iv_var_own_h22"].reset_index(drop=True), variance, check_names=False, rtol=1e-12
    )
    if subject == "SPY":
        pd.testing.assert_series_equal(
            table["iv_own_h22"], table["iv_h22"], check_names=False, check_exact=True
        )


def test_a_subject_without_a_matched_index_gets_nulls(synthetic: Synthetic) -> None:
    table = _build(_as(synthetic.panel, "TEST"), synthetic)
    assert table["iv_own_h22"].isna().all()
    assert table["iv_var_own_h22"].isna().all()
    assert table["iv_h66"].notna().any(), "the h66 column does not depend on the subject"


def test_iv_h66_is_vix3m_scaled_to_66_sessions(synthetic: Synthetic) -> None:
    table = _build(synthetic.panel, synthetic)
    expected = _close_by_session(synthetic.panel, "VIX3M", _sessions(table))
    h66 = table["iv_h66"].astype("float64").reset_index(drop=True)
    assert h66.notna().any()
    pd.testing.assert_series_equal(h66, expected, check_names=False, check_exact=True)
    pd.testing.assert_series_equal(
        table["iv_var_h66"].reset_index(drop=True),
        (h66 / 100) ** 2 * (66 / SESSIONS_PER_YEAR),
        check_names=False,
        rtol=1e-12,
    )


def test_a_gap_in_vxn_stays_null(synthetic: Synthetic) -> None:
    panel = _as(synthetic.panel, "QQQ")
    gap = synthetic.sessions[100]
    dropped = panel[~((panel["symbol"] == "VXN") & (panel["as_of"] == gap))]
    assert len(dropped) == len(panel) - 1
    table = _build(dropped, synthetic).set_index(_sessions(_build(dropped, synthetic)))
    assert pd.isna(table.loc[gap, "iv_own_h22"])
    assert pd.isna(table.loc[gap, "iv_var_own_h22"])
    before, after = synthetic.sessions[99], synthetic.sessions[101]
    assert pd.notna(table.loc[before, "iv_own_h22"]) and pd.notna(table.loc[after, "iv_own_h22"])


@pytest.mark.parametrize("subject", ["SPY", "QQQ", "IWM", "TEST"])
def test_existing_columns_do_not_move(synthetic: Synthetic, subject: str) -> None:
    panel = _as(synthetic.panel, subject)
    with_series = _build(panel, synthetic)
    without = _build(_without(panel, MATCHED_IV_SERIES), synthetic)
    before = FEATURE_COLUMNS[: FEATURE_COLUMNS.index(MATCHED_IV_COLUMNS[0])]
    existing = ["ts", "as_of", "symbol", "ingested_at", *before]
    pd.testing.assert_frame_equal(with_series[existing], without[existing], check_exact=True)


def test_a_reveal_style_panel_builds_with_null_matched_columns(synthetic: Synthetic) -> None:
    """The reveal reads ``EXOGENOUS_READS`` alone, so its panel carries no matched series."""
    read = {name for _, series, _ in EXOGENOUS_READS for name in series}
    for subject in ("SPY", "QQQ", "IWM"):
        panel = _as(synthetic.panel, subject)
        panel = panel[panel["symbol"].isin({subject, *read})]
        table = _build(panel, synthetic)
        assert table["iv_h66"].isna().all() and table["iv_var_h66"].isna().all()
        if subject == "SPY":
            pd.testing.assert_series_equal(
                table["iv_own_h22"], table["iv_h22"], check_names=False, check_exact=True
            )
        else:
            assert table["iv_own_h22"].isna().all() and table["iv_var_own_h22"].isna().all()


def test_registered_forecasts_do_not_move(synthetic: Synthetic) -> None:
    """``PHASE3_IV`` at h=22 forecasts the same with and without the three new series.

    ``evaluate`` appends nothing to the trial ledger: that is ``append_trials``, which this test
    never calls.
    """
    bars = synthetic.panel[synthetic.panel["symbol"] == "SPY"].reset_index(drop=True)
    targets = build_targets(target_panel_for(bars, CALENDAR), horizon=22, calendar=CALENDAR)
    origins = tuple(list(synthetic.sessions[70:-23])[::15])

    def run(panel: pd.DataFrame) -> pd.DataFrame:
        evaluation = evaluate(
            panel,
            targets,
            origins,
            symbol="SPY",
            horizon=22,
            calendar=CALENDAR,
            minimum_training=20,
            cohort=PHASE3_IV,
        )
        # A frame, so a contestant's NaN forecast compares equal to itself.
        return pd.DataFrame(
            [result.forecasts for result in evaluation.results],
            index=[result.origin for result in evaluation.results],
        )

    with_series = run(synthetic.panel)
    assert len(with_series) > 0, "no origin was scored, so the comparison is vacuous"
    assert with_series["har_rv_iv"].notna().any(), "har_rv_iv never forecast"
    pd.testing.assert_frame_equal(
        with_series, run(_without(synthetic.panel, MATCHED_IV_SERIES)), check_exact=True
    )


def test_the_new_columns_are_last_and_out_of_vocabulary() -> None:
    assert MATCHED_IV_COLUMNS == ("iv_own_h22", "iv_var_own_h22", "iv_h66", "iv_var_h66")
    # Last when added; B1's MFIV columns (R270) now follow them.
    start = FEATURE_COLUMNS.index(MATCHED_IV_COLUMNS[0])
    assert FEATURE_COLUMNS[start:] == (*MATCHED_IV_COLUMNS, *MFIV_COLUMNS)
    assert set(MATCHED_IV_COLUMNS).isdisjoint(VOCABULARY)
    refused = refusal_of(good(extra_regressors=["iv_own_h22"]))
    assert refused.code is RefusalCode.OUT_OF_VOCABULARY and "iv_own_h22" in str(refused)
