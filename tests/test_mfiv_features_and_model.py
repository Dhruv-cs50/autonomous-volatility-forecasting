"""B1 task 4: the MFIV feature columns and ``har_rv_mfiv``. Synthetic data only.

The panel is ``test_truncation_equivalence``'s, with the nine ``MFIV_<subject>_<h>`` series added
beside it, because no fixture carries them.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import itertools
from unittest import mock

import pandas as pd
import pytest
import test_truncation_equivalence as equivalence
from model_conformance import SYMBOL, Toy, conformance_suite, make_toy, views_of
from test_agent_vocabulary import good, refusal_of
from test_truncation_equivalence import Synthetic, _series, _synthetic

import volab.walkforward as wf
from volab.agent.vocabulary import VOCABULARY, RefusalCode
from volab.compare.cohorts import (
    B1_MFIV,
    COHORTS,
    MATCHED_IV,
    MATCHED_IV_H66,
    MULTISTEP,
    PHASE3_IV,
    SHOOTOUT,
)
from volab.config import load_settings
from volab.errors import ModelSkip
from volab.features.build import (
    B1_HORIZONS,
    FEATURE_COLUMNS,
    MATCHED_IV_COLUMNS,
    MFIV_COLUMNS,
    MFIV_SERIES,
    SESSIONS_PER_YEAR,
    build_features,
)
from volab.features.targets import HORIZONS, build_targets
from volab.models.base import Cohort, Model, TrainingView
from volab.models.iv import MFIV_DOMAIN, har_rv_mfiv
from volab.sessions import get_calendar
from volab.walkforward import target_panel_for

CALENDAR = get_calendar(load_settings())


def _sessions_of(panel: pd.DataFrame) -> list[dt.date]:
    return sorted(set(panel.loc[panel["symbol"] == "VIX", "as_of"]))


def _with_mfiv(panel: pd.DataFrame) -> pd.DataFrame:
    """``panel`` plus every MFIV series, each with its own level so a mix-up shows."""
    sessions = _sessions_of(panel)
    extra = [
        _series(name, sessions, "close", 12.0 + 3.0 * index)
        for index, name in enumerate(MFIV_SERIES.values())
    ]
    return pd.concat([panel, *extra], ignore_index=True)


@pytest.fixture(scope="module")
def synthetic() -> Synthetic:
    return _synthetic(CALENDAR)


def _as(panel: pd.DataFrame, subject: str) -> pd.DataFrame:
    out = panel.copy()
    out.loc[out["symbol"] == "SPY", "symbol"] = subject
    return out


def _build(panel: pd.DataFrame, synthetic: Synthetic) -> pd.DataFrame:
    return build_features(panel, through=synthetic.sessions[-1], calendar=CALENDAR)


def _by_session(table: pd.DataFrame) -> pd.DataFrame:
    return table.set_index(pd.to_datetime(table["as_of"]).dt.date)


@pytest.mark.parametrize("subject", ["SPY", "QQQ", "IWM"])
def test_mfiv_columns_follow_the_subject_and_scale(synthetic: Synthetic, subject: str) -> None:
    panel = _with_mfiv(_as(synthetic.panel, subject))
    table = _by_session(_build(panel, synthetic))
    for h in B1_HORIZONS:
        rows = panel[panel["symbol"] == MFIV_SERIES[(subject, h)]]
        expected = pd.Series(rows["close"].to_numpy(), index=list(rows["as_of"]), dtype="float64")
        own = table[f"mfiv_own_h{h}"].astype("float64")
        assert own.notna().any()
        pd.testing.assert_series_equal(
            own, expected.reindex(own.index), check_names=False, check_exact=True
        )
        pd.testing.assert_series_equal(
            table[f"mfiv_var_own_h{h}"],
            (own / 100) ** 2 * (h / SESSIONS_PER_YEAR),
            check_names=False,
            rtol=1e-12,
        )


def test_a_subject_without_its_own_chain_gets_nulls(synthetic: Synthetic) -> None:
    table = _build(_with_mfiv(_as(synthetic.panel, "TEST")), synthetic)
    assert table[list(MFIV_COLUMNS)].isna().all().all()


def test_a_gap_stays_null(synthetic: Synthetic) -> None:
    panel = _with_mfiv(synthetic.panel)
    gap = synthetic.sessions[100]
    name = MFIV_SERIES[("SPY", 22)]
    dropped = panel[~((panel["symbol"] == name) & (panel["as_of"] == gap))]
    assert len(dropped) == len(panel) - 1
    table = _by_session(_build(dropped, synthetic))
    assert pd.isna(table.loc[gap, "mfiv_own_h22"]) and pd.isna(table.loc[gap, "mfiv_var_own_h22"])
    for day in (synthetic.sessions[99], synthetic.sessions[101]):
        assert pd.notna(table.loc[day, "mfiv_own_h22"])
    assert pd.notna(table.loc[gap, "mfiv_own_h5"]), "a gap in one series leaves the others"


@pytest.mark.parametrize("subject", ["SPY", "QQQ", "IWM", "TEST"])
def test_existing_and_A_columns_do_not_move(synthetic: Synthetic, subject: str) -> None:
    panel = _as(synthetic.panel, subject)
    with_series = _build(_with_mfiv(panel), synthetic)
    without = _build(panel, synthetic)
    before = FEATURE_COLUMNS[: FEATURE_COLUMNS.index(MFIV_COLUMNS[0])]
    assert set(MATCHED_IV_COLUMNS) <= set(before)
    existing = ["ts", "as_of", "symbol", "ingested_at", *before]
    pd.testing.assert_frame_equal(with_series[existing], without[existing], check_exact=True)
    assert without[list(MFIV_COLUMNS)].isna().all().all()


def test_the_new_columns_are_last_and_out_of_vocabulary() -> None:
    assert MFIV_COLUMNS == (
        "mfiv_own_h5",
        "mfiv_var_own_h5",
        "mfiv_own_h22",
        "mfiv_var_own_h22",
        "mfiv_own_h66",
        "mfiv_var_own_h66",
    )
    assert FEATURE_COLUMNS[-len(MFIV_COLUMNS) :] == MFIV_COLUMNS
    assert set(MFIV_COLUMNS).isdisjoint(VOCABULARY)
    refused = refusal_of(good(extra_regressors=["mfiv_var_own_h22"]))
    assert refused.code is RefusalCode.OUT_OF_VOCABULARY and "mfiv_var_own_h22" in str(refused)


# ---- the contestant ------------------------------------------------------------------------


def _toy(horizon: int) -> Toy:
    toy = make_toy(horizon, minimum_training=20)
    return dataclasses.replace(toy, panel=_with_mfiv(toy.panel))


def _long_toy_at_66() -> Toy:
    """Seventeen months, as ``test_iv_own_model`` stretches the panel to score h=66 origins."""
    settings = load_settings()
    with mock.patch.object(equivalence, "SYNTHETIC_FIRST", dt.date(2023, 3, 1)):
        synthetic = equivalence._synthetic(CALENDAR)
    bars = synthetic.panel[synthetic.panel["symbol"] == SYMBOL].reset_index(drop=True)
    targets = build_targets(target_panel_for(bars, CALENDAR), horizon=66, calendar=CALENDAR)
    stride = 12
    return Toy(
        panel=_with_mfiv(synthetic.panel),
        targets=targets,
        origins=tuple(list(synthetic.sessions[170:-68])[::stride]),
        settings=settings,
        horizon=66,
        minimum_training=20,
        stride=stride,
    )


def _view(horizon: int) -> TrainingView:
    return views_of(_toy(horizon))[-1]


def test_it_declares_its_own_column_at_each_kept_horizon() -> None:
    model = har_rv_mfiv()
    assert isinstance(model, Model)
    assert model.name == "har_rv_mfiv" and model.fit_depends_on_horizon is True
    assert model.domain is MFIV_DOMAIN
    for h in B1_HORIZONS:
        assert MFIV_DOMAIN.requires_at(h) == (f"mfiv_var_own_h{h}",)


def test_it_never_reads_a_cboe_column(synthetic: Synthetic) -> None:
    """Every column it may read is its own MFIV column, at every horizon it is ever handed."""
    for h in (1, *B1_HORIZONS):
        assert not [c for c in MFIV_DOMAIN.requires_at(h) if not c.startswith("mfiv_")]
    view = _view(5)
    with pytest.raises(ValueError, match="har_rv_mfiv has no column for h=1"):
        har_rv_mfiv().fit(dataclasses.replace(view, horizon=1))


def test_it_skips_an_origin_whose_column_is_null() -> None:
    view = _view(22)
    row = view.row.copy()
    row["mfiv_var_own_h22"] = float("nan")
    with pytest.raises(ModelSkip, match="har_rv_mfiv: mfiv_var_own_h22 is null at the origin"):
        har_rv_mfiv().fit(dataclasses.replace(view, row=row))


def test_it_skips_when_too_few_training_rows_carry_the_column() -> None:
    view = _view(22)
    training = view.training.copy()
    usable = training[[view.response, *wf.HAR_REGRESSORS]].notna().all(axis=1)
    known = training.index[usable]
    kept = training["mfiv_var_own_h22"].where(
        training.index.isin(known[-(view.minimum_training - 1) :])
    )
    thin = dataclasses.replace(view, training=training.assign(mfiv_var_own_h22=kept))
    with pytest.raises(ModelSkip, match=r"19 training row\(s\) .* carry mfiv_var_own_h22"):
        har_rv_mfiv().fit(thin)


def test_the_full_conformance_suite_passes() -> None:
    conformance_suite(
        har_rv_mfiv(),
        toy=_toy(5),
        rebuild=lambda _: har_rv_mfiv(),
        also_at=(_toy(22), _long_toy_at_66()),
    )


def _identical_pairs(cohort: Cohort, subject: str, horizon: int, table: pd.DataFrame) -> list:
    """Pairs of ``cohort`` that would forecast identically: the HAR plus one implied-variance
    column (all share ``_fit_matched``), reading the same **values**. Names are not enough: SPY's
    ``iv_var_own_h22`` is ``iv_var_h22`` under another name, and that pair was the R251 duplicate.
    """
    read = {m.name: m.domain.requires_at(horizon) for m in cohort.models if m.domain.per_horizon}
    assert len(read) >= 2 and all(len(columns) == 1 for columns in read.values())
    for (column,) in read.values():
        assert table[column].notna().any(), f"{subject}: {column} is all null, so it proves nothing"
    return [
        (one, two)
        for one, two in itertools.combinations(read, 2)
        if table[read[one][0]].equals(table[read[two][0]])
    ]


@pytest.mark.parametrize("subject", ["SPY", "QQQ", "IWM"])
def test_no_two_b1_contestants_read_the_same_values(synthetic: Synthetic, subject: str) -> None:
    """The confidence set refuses identical contestants, so such a pair spends trials for nothing
    (R251, R273). ``matched-iv`` is the control: the check must see the pairs R251 met."""
    panel = _as(synthetic.panel, subject)
    own = [
        _series(name, _sessions_of(panel), "close", level)
        for name, level in (("VXN", 22.0), ("RVX", 27.0), ("VIX3M", 19.0))
        if name not in set(panel["symbol"])
    ]
    table = _build(_with_mfiv(pd.concat([panel, *own], ignore_index=True)), synthetic)
    for horizon in B1_MFIV.horizons(HORIZONS):
        assert _identical_pairs(B1_MFIV, subject, horizon, table) == []
    pair = [("har_rv_iv", "har_rv_iv_own")]
    assert _identical_pairs(MATCHED_IV, subject, 5, table) == pair
    assert _identical_pairs(MATCHED_IV, subject, 22, table) == (pair if subject == "SPY" else [])


def test_the_b1_cohort_is_exploratory_and_leaves_the_others_alone() -> None:
    assert COHORTS["b1-mfiv"] is B1_MFIV
    assert "b1-mfiv-h66" not in COHORTS, "one cohort, not two (R273)"
    assert B1_MFIV.contestants == (*MULTISTEP.contestants, "har_rv_iv_own", "har_rv_mfiv")
    assert "har_rv_iv" not in B1_MFIV.contestants
    assert B1_MFIV.contestants[0] == "har_levels"  # R87
    assert B1_MFIV.horizons(HORIZONS) == (5, 22, 66)
    reason = B1_MFIV.refusal(1)
    assert reason is not None and "'har_rv_mfiv' answers h in {5, 22, 66}" in reason
    for name, cohort in (
        (SHOOTOUT.name, SHOOTOUT),
        (MULTISTEP.name, MULTISTEP),
        (PHASE3_IV.name, PHASE3_IV),
        (MATCHED_IV.name, MATCHED_IV),
        (MATCHED_IV_H66.name, MATCHED_IV_H66),
    ):
        assert COHORTS[name] is cohort
    assert MATCHED_IV.contestants == (*MULTISTEP.contestants, "har_rv_iv", "har_rv_iv_own")
