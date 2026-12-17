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

**Four checks**, on SPY's real development store, read at ``dev_end`` and never past it
(``allow_holdout`` is never set and nothing is written):

1. For every horizon in ``HORIZONS``, every outcome ``evaluate`` records
   (``OriginResult.realized``), on the live ``load_for`` path, equals the persisted target for its
   base session **exactly**, read independently through ``store.load_panel``. The origins are the
   sessions with the largest persisted targets, where a cap or a winsorisation would bite, and a
   few near the median, so the check is not only about the tail.
2. ``loss_series(...).origins`` equals ``sorted(evaluation.comparable(loss))`` for every loss and
   every horizon, on the whole persisted h=1 series (2016 to 2025, crashes included).
3. Metamorphic: multiplying a few typical outcomes by 1e6 (positive and finite still) leaves the
   origin set ``loss_series`` scores unchanged. Typical ones, not the largest: an outlier filter
   has already removed the largest, and scaling them again would move nothing.
4. ``scoreable_origins`` on the ``load_for`` targets equals every calendar session in the
   window whose target is persisted: origin selection drops nothing the store holds (F1-05c's
   ``variant_scoring`` dropped the top 0.5% there, and checks 1 to 3 choose their own origins).

Checks 2 and 3 run on a hand-built ``Evaluation`` whose **outcomes are real** (every persisted h=1
target) and whose **forecasts are synthetic** (the previous session's outcome, and a constant that
is zero at a few origins so QLIKE's ``comparable`` is a strict subset). ``comparable`` depends
only on the forecasts and not on the horizon, so the same evaluation is relabelled with each
horizon (``dataclasses.replace``): a filter keyed on the horizon is still exercised at every one.
Running ``evaluate`` over thousands of origins to get real forecasts would cost minutes and test
nothing more.

**Cost.** ``real_panel.load_for("SPY", h)`` for each horizon is the same cached read
``tests/test_coverage_real.py`` makes (and, at h=1, ``test_walkforward``'s real tier), so in a
whole-suite process it is shared; ``evaluate`` runs on six origins per horizon. ``evaluate`` and
``loss_series`` append to no ledger (``run_configuration`` does, and is not called).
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
from volab.features.targets import HORIZONS, target_column, targets_dataset
from volab.panel import KEYS
from volab.paths import Tier
from volab.sessions import get_calendar, sessions_between
from volab.walkforward import LOSSES, Evaluation, OriginResult

SYMBOL = "SPY"
# The sessions with the largest persisted targets, and as many nearest the median.
EXTREMES = 3
MINIMUM_TRAINING = 250
# Sessions before the first eligible origin beyond the training floor and the horizon: the
# monthly HAR component is null for its first 22 sessions, with room to spare.
WARMUP = 44
SCALE = 1e6
SCALED = 3
# Every this-many-th origin gets a zero ``flat`` forecast, where QLIKE is undefined.
ZERO_EVERY = 97


@functools.cache
def _persisted(horizon: int) -> pd.Series:
    """The persisted targets by base session, read through ``store.load_panel`` itself.

    Not through ``load_targets`` or ``load_for``: those are the path under test, and a loader that
    alters a value must not also be the reference it is compared with.
    """
    settings = real_panel.settings()
    column = target_column(horizon)
    try:
        frame = store.load_panel(
            targets_dataset(horizon),
            end=settings.splits.dev_end,
            symbols=[SYMBOL],
            columns=(*KEYS, column),
            tier=Tier.FEATURES,
            settings=settings,
        )
    except DatasetNotFound:
        pytest.fail(f"the store holds no h{horizon} targets for {SYMBOL}")
    bases = [stamp.date() for stamp in pd.to_datetime(frame["ts"], utc=True)]
    series = pd.Series(frame[column].to_numpy(dtype=float), index=bases).sort_index()
    assert series.index.is_unique, "two persisted targets for one base session"
    return series


def _origins(persisted: pd.Series, horizon: int) -> list[dt.date]:
    """The largest persisted targets and those nearest the median, among sessions with history."""
    eligible = persisted.iloc[MINIMUM_TRAINING + horizon + WARMUP :]
    largest = eligible.nlargest(EXTREMES).index
    typical = (eligible - eligible.median()).abs().nsmallest(EXTREMES).index
    return sorted({*largest, *typical})


@functools.cache
def _evaluation(horizon: int) -> Evaluation:
    """The baseline cohort on the live ``load_for`` path, at ``_origins``. Once per horizon."""
    try:
        panel, targets = real_panel.load_for(SYMBOL, horizon)
    except DatasetNotFound as absent:
        pytest.fail(f"the store holds no panel for {SYMBOL} h{horizon}: {absent}")
    return wf.evaluate(
        panel,
        targets,
        _origins(_persisted(horizon), horizon),
        symbol=SYMBOL,
        horizon=horizon,
        calendar=get_calendar(real_panel.settings()),
        minimum_training=MINIMUM_TRAINING,
    )


@pytest.mark.parametrize("horizon", HORIZONS)
def test_every_scored_outcome_is_the_persisted_target_exactly(horizon: int) -> None:
    """Check 1. ``float.hex`` equality: a value capped, rounded or rescaled in any bit differs.

    The inherent limit: the reference is read through ``store.load_panel``, which ``load_for``
    also reads through, so a cap inside ``load_panel`` itself would move both sides alike.
    """
    persisted = _persisted(horizon)
    evaluation = _evaluation(horizon)
    chosen = _origins(persisted, horizon)
    scored = {result.origin: result.realized for result in evaluation.results}
    peak = persisted.loc[chosen].idxmax()
    # The premises: the session a cap would bite on hardest was scored, and so was every other.
    assert peak in scored, (
        f"h{horizon}: the largest target's session {peak} was not scored: {evaluation.skipped}"
    )
    assert sorted(scored) == chosen, f"h{horizon}: origins skipped: {evaluation.skipped}"
    for origin, realized in scored.items():
        assert math.isfinite(realized) and realized >= 0, f"{origin}: outcome {realized!r}"
        assert float(realized).hex() == float(persisted[origin]).hex(), (
            f"{SYMBOL} h{horizon} {origin}: scored against {realized!r}, "
            f"but the persisted target is {float(persisted[origin])!r}"
        )


def _real_outcomes() -> Evaluation:
    """Every persisted h=1 outcome with synthetic forecasts; see the module docstring."""
    series = _persisted(1)
    assert len(series) > 2000, f"only {len(series)} persisted h=1 targets"
    values = series.to_list()
    results = tuple(
        OriginResult(
            origin=day,
            realized=values[i],
            forecasts={
                "lagged": values[i - 1],
                "flat": 0.0 if i % ZERO_EVERY == 0 else 1e-4,
            },
            training_rows=MINIMUM_TRAINING,
        )
        for i, day in enumerate(series.index)
        if i > 0
    )
    return Evaluation(
        symbol=SYMBOL,
        horizon=1,
        results=results,
        features=pd.DataFrame(),
        skipped=(),
        requested=len(results),
        contestants=("lagged", "flat"),
        cohort="accounting",
    )


@pytest.mark.parametrize("horizon", HORIZONS)
def test_every_loss_series_scores_exactly_the_comparable_origins_on_real_outcomes(
    horizon: int,
) -> None:
    """Check 2: no origin is dropped, or added, between ``comparable`` and the loss series."""
    evaluation = dataclasses.replace(_real_outcomes(), horizon=horizon)
    outcomes = sorted(result.realized for result in evaluation.results)
    attempted = {result.origin for result in evaluation.results}
    # The premises: the series holds a tail, many times the typical outcome, and QLIKE's
    # ``comparable`` really is narrower than the origins attempted, so the seam has work to do.
    assert outcomes[-1] > 100 * outcomes[len(outcomes) // 2]
    assert evaluation.comparable("qlike") < attempted
    for loss in LOSSES:
        series = loss_series(evaluation, loss, cohort=evaluation.cohort)
        expected = tuple(sorted(evaluation.comparable(loss)))
        missing = sorted(set(expected) - set(series.origins))
        assert series.origins == expected, (
            f"h{horizon} {loss}: loss_series scores {series.n} origins, comparable holds "
            f"{len(expected)}; missing {missing[:5]}"
        )


@pytest.mark.parametrize("horizon", HORIZONS)
def test_scaling_typical_outcomes_up_leaves_the_scored_origins_unchanged(horizon: int) -> None:
    """Check 3, metamorphic: which origins are scored cannot depend on how large an outcome is."""
    evaluation = dataclasses.replace(_real_outcomes(), horizon=horizon)
    everywhere = set.intersection(*(evaluation.comparable(loss) for loss in LOSSES))
    middle = sorted(
        (r for r in evaluation.results if r.realized > 0 and r.origin in everywhere),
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
        # The premise: the scaled origins are scored before scaling, so dropping them can show.
        assert chosen <= set(before), f"h{horizon} {loss}: {sorted(chosen - set(before))}"
        after = loss_series(scaled, loss, cohort=scaled.cohort).origins
        assert after == before, (
            f"h{horizon} {loss}: scaling the outcomes at {sorted(chosen)} by {SCALE:g} changed "
            f"the scored origins; dropped {sorted(set(before) - set(after))}"
        )


@pytest.mark.parametrize("horizon", HORIZONS)
def test_scoreable_origins_are_every_session_with_a_persisted_target(horizon: int) -> None:
    """Check 4 (F1-05c): origin selection drops nothing the store holds.

    ``variant_scoring`` dropped origins above a whole-sample 99.5th percentile inside
    ``scoreable_origins``. Checks 1 to 3 pick their own origins, so none of them ran it.
    """
    settings = real_panel.settings()
    persisted = _persisted(horizon)
    _, targets = real_panel.load_for(SYMBOL, horizon)
    first, last = persisted.index[0], settings.splits.dev_end
    expected = [
        day
        for day in sessions_between(get_calendar(settings), first, last)
        if day in persisted.index
    ]
    # The premise: the window holds the largest persisted target, where a filter would bite.
    assert persisted.idxmax() in expected
    chosen = wf.scoreable_origins(settings, targets, first=first, last=last)
    dropped = sorted(set(expected) - set(chosen))
    assert chosen == expected, (
        f"{SYMBOL} h{horizon}: scoreable_origins holds {len(chosen)} of {len(expected)} "
        f"sessions with a persisted target; dropped {dropped[:5]}"
    )
