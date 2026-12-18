"""The own-index implied-variance HAR, ``har_rv_iv_own``, and its two exploratory cohorts.

Plan task 3 of ``docs/superpowers/plans/2026-12-05-matched-implied-vol-indices.md``. Mirrors
``test_iv_model.py``, which must still pass unchanged: the fit is the same regression through a
shared helper, and only the column per horizon differs.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
from unittest import mock

import pytest
import test_truncation_equivalence as equivalence
from model_conformance import SYMBOL, Toy, conformance_suite, make_toy, views_of

import volab.walkforward as wf
from volab.compare.cohorts import (
    COHORTS,
    MATCHED_IV,
    MATCHED_IV_H66,
    MULTISTEP,
    PHASE3_IV,
    SHOOTOUT,
)
from volab.config import load_settings
from volab.errors import ModelSkip
from volab.features.targets import build_targets
from volab.models.base import Model, TrainingView
from volab.models.iv import OWN_DOMAIN, har_rv_iv, har_rv_iv_own
from volab.sessions import get_calendar
from volab.walkforward import target_panel_for


def _view(horizon: int) -> TrainingView:
    return views_of(make_toy(horizon, minimum_training=20))[-1]


def _long_toy_at_66() -> Toy:
    """``make_toy(66)`` scores no origin: seven months cannot hold a 66-session HAR window, a
    66-session target and 20 training rows. The same synthetic panel over seventeen months can,
    the way ``test_daily_forecast`` stretches it."""
    settings = load_settings()
    calendar = get_calendar(settings)
    with mock.patch.object(equivalence, "SYNTHETIC_FIRST", dt.date(2023, 3, 1)):
        synthetic = equivalence._synthetic(calendar)
    bars = synthetic.panel[synthetic.panel["symbol"] == SYMBOL].reset_index(drop=True)
    targets = build_targets(target_panel_for(bars, calendar), horizon=66, calendar=calendar)
    stride = 12
    usable = list(synthetic.sessions[170:-68])
    return Toy(
        panel=synthetic.panel,
        targets=targets,
        origins=tuple(usable[::stride]),
        settings=settings,
        horizon=66,
        minimum_training=20,
        stride=stride,
    )


def test_it_declares_the_own_column_at_each_horizon_and_answers_h66() -> None:
    domain = har_rv_iv_own().domain
    assert domain is OWN_DOMAIN
    assert domain.max_horizon == 66
    assert domain.requires_at(1) == ("iv_var_h1",)
    assert domain.requires_at(5) == ("iv_var_h5",)
    assert domain.requires_at(22) == ("iv_var_own_h22",)
    assert domain.requires_at(66) == ("iv_var_h66",)
    assert domain.answers(66)


def test_it_is_named_and_fits_the_target_side() -> None:
    model = har_rv_iv_own()
    assert isinstance(model, Model)
    assert model.name == "har_rv_iv_own"
    assert model.fit_depends_on_horizon is True


def test_it_skips_an_origin_whose_own_column_is_null() -> None:
    view = _view(22)
    row = view.row.copy()
    row["iv_var_own_h22"] = float("nan")
    with pytest.raises(ModelSkip, match="har_rv_iv_own: iv_var_own_h22 is null at the origin"):
        har_rv_iv_own().fit(dataclasses.replace(view, row=row))


def test_it_skips_when_too_few_training_rows_carry_the_own_column() -> None:
    view = _view(22)
    training = view.training.copy()
    # Thin among the rows fit_ols can use: response and HAR regressors all known.
    usable = training[[view.response, *wf.HAR_REGRESSORS]].notna().all(axis=1)
    known = training.index[usable]
    rows = view.minimum_training - 1
    kept = training["iv_var_own_h22"].where(training.index.isin(known[-rows:]))
    thin = dataclasses.replace(view, training=training.assign(iv_var_own_h22=kept))
    with pytest.raises(ModelSkip, match=r"19 training row\(s\) .* carry iv_var_own_h22 together"):
        har_rv_iv_own().fit(thin)


def test_the_full_conformance_suite_passes() -> None:
    conformance_suite(
        har_rv_iv_own(),
        toy=make_toy(1, minimum_training=20),
        rebuild=lambda _: har_rv_iv_own(),
        also_at=(
            make_toy(5, minimum_training=20),
            make_toy(22, minimum_training=20),
            _long_toy_at_66(),
        ),
    )


def test_the_cohorts_are_exploratory_and_leave_the_registered_ones_alone() -> None:
    assert COHORTS["matched-iv"] is MATCHED_IV
    assert COHORTS["matched-iv-h66"] is MATCHED_IV_H66
    assert MATCHED_IV.contestants == (*MULTISTEP.contestants, "har_rv_iv", "har_rv_iv_own")
    assert MATCHED_IV_H66.contestants == (*MULTISTEP.contestants, "har_rv_iv_own")
    assert MATCHED_IV.contestants[0] == MATCHED_IV_H66.contestants[0] == "har_levels"  # R87
    assert MATCHED_IV.refusal(66) is not None
    assert MATCHED_IV.refusal(22) is None
    assert MATCHED_IV_H66.refusal(66) is None
    assert COHORTS[SHOOTOUT.name] is SHOOTOUT
    assert COHORTS[MULTISTEP.name] is MULTISTEP
    assert COHORTS[PHASE3_IV.name] is PHASE3_IV


@pytest.mark.parametrize("horizon", [1, 5, 22])
def test_for_spy_it_forecasts_exactly_what_har_rv_iv_does(horizon: int) -> None:
    """The toy's subject is SPY, whose own index is VIX, so every column read is ``har_rv_iv``'s
    and the shared ``_fit_matched`` must give the identical number."""
    view = _view(horizon)
    own = har_rv_iv_own().fit(view).forecast(horizon)
    assert own == har_rv_iv().fit(view).forecast(horizon)
