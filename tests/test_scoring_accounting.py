"""What a forecast is scored against, and on which origins, is exactly what the store says (LG-2.1).

The truncation tests check what a model may *see*. Two plants of the December round changed what
it is *scored against* instead, and the nearest existing tests did not fire:

* ``blind5``: ``compare.series.loss_series`` dropped origins whose realized variance exceeded 20
  times the median before computing losses. ``test_compare``'s
  ``test_every_loss_series_is_rectangular_and_on_comparable_origins`` already asserts the origins
  equal ``comparable``, but on a hand-built 8-origin evaluation with realized values from 1.0 to
  1.7: too few origins and no tail, so the trigger was absent.
* ``blind4``, outcome side: ``load_for`` capped the targets at a whole-sample ``Q3 + 10 * IQR``
  fence, and ``evaluate`` scores against the targets it is handed, so a crash session was scored
  against the fence instead of what happened. The goldens in ``test_model_interface`` run on a
  toy that bypasses ``load_for``; ``test_walkforward``'s real tier calls ``load_for`` but compares
  the per-origin feature rows, which the cap does not touch; ``test_recalibrated`` compares the
  walked ``realized`` with a sample drawn from the same capped frame, so both sides moved
  together; ``test_model_input_truncation`` (LG-1.5) compares the ``TrainingView``, never the
  outcome.

**Three checks**, on SPY's real development store, read at ``dev_end`` and never past it
(``allow_holdout`` is never set and nothing is written):

1. Every outcome ``evaluate`` records (``OriginResult.realized``), on the live ``load_for`` path,
   equals the persisted target for its base session **exactly**, read independently through
   ``store.load_panel``. The origins are the sessions with the largest persisted targets, where a
   cap or a winsorisation would bite, and a few near the median, so the check is not only about
   the tail.
2. ``loss_series(...).origins`` equals ``sorted(evaluation.comparable(loss))`` for every loss, on
   a year of real outcomes that holds a crash.
3. Metamorphic: multiplying a few typical outcomes by 1000 (positive and finite still) leaves the
   origin set ``loss_series`` scores unchanged. Typical ones, not the largest: an outlier filter
   has already removed the largest, and scaling them again would move nothing.

Checks 2 and 3 run on a hand-built ``Evaluation`` whose **outcomes are real** (the persisted h=1
targets of 2020) and whose **forecasts are synthetic** (the previous session's outcome, and a
constant). ``comparable`` depends only on the forecasts, so the scored origin set must not depend
on the outcomes at all; running ``evaluate`` over a year of origins to get real forecasts would
cost tens of seconds and test nothing more.

**Cost.** One horizon, h=1, where the target is most heavy-tailed relative to its quartiles. The
``load_for`` read is ``real_panel.load_for("SPY", 1)``, the same cached read as
``test_walkforward``'s real tier, so in a whole-suite process it is shared; ``evaluate`` runs on
six origins. ``evaluate`` and ``loss_series`` append to no ledger (``run_configuration`` does,
and is not called).
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import functools
import math

import pandas as pd
import pytest
import real_panel

import volab.store as store
import volab.walkforward as wf
from volab.compare.series import loss_series
from volab.errors import DatasetNotFound
from volab.features.targets import target_column, targets_dataset
from volab.panel import KEYS
from volab.paths import Tier
from volab.sessions import get_calendar
from volab.walkforward import LOSSES, Evaluation, OriginResult

SYMBOL = "SPY"
HORIZON = 1
# The sessions with the largest persisted targets, and as many nearest the median.
EXTREMES = 3
# A calendar year of real outcomes that holds a crash (March 2020).
WINDOW = (dt.date(2020, 1, 1), dt.date(2020, 12, 31))
SCALE = 1000.0
SCALED = 3


@functools.cache
def _persisted() -> pd.Series:
    """The persisted h=1 targets by base session, read through ``store.load_panel`` itself.

    Not through ``load_targets`` or ``load_for``: those are the path under test, and a loader that
    alters a value must not also be the reference it is compared with.
    """
    settings = real_panel.settings()
    column = target_column(HORIZON)
    try:
        frame = store.load_panel(
            targets_dataset(HORIZON),
            end=settings.splits.dev_end,
            symbols=[SYMBOL],
            columns=(*KEYS, column),
            tier=Tier.FEATURES,
            settings=settings,
        )
    except DatasetNotFound:
        pytest.fail(f"the store holds no h{HORIZON} targets for {SYMBOL}")
    bases = [stamp.date() for stamp in pd.to_datetime(frame["ts"], utc=True)]
    series = pd.Series(frame[column].to_numpy(dtype=float), index=bases).sort_index()
    assert series.index.is_unique, "two persisted targets for one base session"
    return series


def _origins(persisted: pd.Series) -> list[dt.date]:
    """The largest persisted targets and those nearest the median, in session order."""
    largest = persisted.nlargest(EXTREMES).index
    typical = (persisted - persisted.median()).abs().nsmallest(EXTREMES).index
    return sorted({*largest, *typical})


@functools.cache
def _evaluation() -> Evaluation:
    """The baseline cohort on the live ``load_for`` path, at ``_origins``. Once per process."""
    try:
        panel, targets = real_panel.load_for(SYMBOL, HORIZON)
    except DatasetNotFound as absent:
        pytest.fail(f"the store holds no panel for {SYMBOL}: {absent}")
    settings = real_panel.settings()
    return wf.evaluate(
        panel,
        targets,
        _origins(_persisted()),
        symbol=SYMBOL,
        horizon=HORIZON,
        calendar=get_calendar(settings),
    )


def test_every_scored_outcome_is_the_persisted_target_exactly() -> None:
    """Check 1. ``float.hex`` equality: a value capped, rounded or rescaled in any bit differs."""
    persisted = _persisted()
    evaluation = _evaluation()
    scored = {result.origin: result.realized for result in evaluation.results}
    peak = persisted.idxmax()
    # The premise: the session a cap would bite on hardest was scored, not skipped.
    assert peak in scored, (
        f"the largest target's session {peak} was not scored: {evaluation.skipped}"
    )
    assert len(scored) == 2 * EXTREMES, f"origins skipped: {evaluation.skipped}"
    for origin, realized in scored.items():
        assert math.isfinite(realized) and realized >= 0, f"{origin}: outcome {realized!r}"
        assert float(realized).hex() == float(persisted[origin]).hex(), (
            f"{SYMBOL} h{HORIZON} {origin}: scored against {realized!r}, "
            f"but the persisted target is {float(persisted[origin])!r}"
        )


def _real_outcomes() -> Evaluation:
    """A year of real outcomes with synthetic forecasts; see the module docstring."""
    persisted = _persisted()
    year = persisted[[WINDOW[0] <= day <= WINDOW[1] for day in persisted.index]]
    assert len(year) > 200, f"only {len(year)} persisted targets in {WINDOW}"
    days = list(year.index)
    results = tuple(
        OriginResult(
            origin=day,
            realized=float(year.iloc[i]),
            # The previous session's outcome is zero on a session whose close did not move, which
            # takes the origin out of QLIKE's ``comparable`` and leaves it in MSE's.
            forecasts={"lagged": float(year.iloc[i - 1]), "flat": 1e-4},
            training_rows=250,
        )
        for i, day in enumerate(days)
        if i > 0
    )
    return Evaluation(
        symbol=SYMBOL,
        horizon=HORIZON,
        results=results,
        features=pd.DataFrame(),
        skipped=(),
        requested=len(results),
        contestants=("lagged", "flat"),
        cohort="accounting",
    )


def test_every_loss_series_scores_exactly_the_comparable_origins_on_real_outcomes() -> None:
    """Check 2: no origin is dropped, or added, between ``comparable`` and the loss series."""
    evaluation = _real_outcomes()
    outcomes = [result.realized for result in evaluation.results]
    # The premise: the window holds a tail, many times the typical outcome.
    assert max(outcomes) > 100 * sorted(outcomes)[len(outcomes) // 2]
    for loss in LOSSES:
        series = loss_series(evaluation, loss, cohort=evaluation.cohort)
        expected = tuple(sorted(evaluation.comparable(loss)))
        missing = sorted(set(expected) - set(series.origins))
        assert series.origins == expected, (
            f"{loss}: loss_series scores {series.n} origins, comparable holds {len(expected)}; "
            f"missing {missing[:5]}"
        )


def test_scaling_typical_outcomes_up_leaves_the_scored_origins_unchanged() -> None:
    """Check 3, metamorphic: which origins are scored cannot depend on how large an outcome is."""
    evaluation = _real_outcomes()
    middle = sorted(
        (result for result in evaluation.results if result.realized > 0),
        key=lambda result: result.realized,
    )
    half = len(middle) // 2
    chosen = {result.origin for result in middle[half - 1 : half - 1 + SCALED]}
    scaled = dataclasses.replace(
        evaluation,
        results=tuple(
            dataclasses.replace(result, realized=result.realized * SCALE)
            if result.origin in chosen
            else result
            for result in evaluation.results
        ),
    )
    assert all(
        math.isfinite(result.realized) and result.realized > 0
        for result in scaled.results
        if result.origin in chosen
    )
    for loss in LOSSES:
        before = loss_series(evaluation, loss, cohort=evaluation.cohort).origins
        after = loss_series(scaled, loss, cohort=scaled.cohort).origins
        assert after == before, (
            f"{loss}: scaling the outcomes at {sorted(chosen)} by {SCALE:g} changed the scored "
            f"origins; dropped {sorted(set(before) - set(after))}"
        )
