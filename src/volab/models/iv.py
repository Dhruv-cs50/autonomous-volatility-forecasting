"""The HAR with implied variance: the HAR regressors plus the matched implied variance (P3-03).

Realized variance over the next ``h`` sessions is regressed on the three HAR components and on the
variance the options market implies for the same ``h`` sessions: ``iv_var_h1`` from VIX1D at h=1,
``iv_var_h5`` from VIX9D at h=5, ``iv_var_h22`` from VIX at h=22. It exists to answer whether the
market's own forecast adds anything to a HAR, so it is in the shootout to be tested and not to
make up the numbers.

**The column enters the regression untransformed.** ``volab.features.build`` writes
``iv_var_h{h}`` as ``(iv / 100) ** 2 * (h / 252)``, which is already the target's scale --
annualised percent turned into the variance accrued over ``h`` sessions -- so nothing here converts
units, and the training frame and the origin's row carry the same values. What is pinned is that
identity.
A *consistent* rescale would not move the forecast at all (OLS with an intercept is
scale-equivariant: the coefficient absorbs the factor), so no forecast value could witness its
absence; a one-sided or non-linear transform would move it. Witness:
``test_the_matched_column_reaches_the_regression_untransformed_on_both_sides``.

**It cannot answer h=66.** ``IV_SERIES`` has no three-month entry, so the domain says
``max_horizon=22``; a cohort holding this contestant is refused at h=66 by ``Cohort.refusal``
rather than having the contestant dropped from it.

**``max_horizon=22`` overstates: it answers only h in {1, 5, 22}.** ``Domain`` can express a prefix
and nothing else, so a configured horizon in 2-4 or 6-21 would pass ``Cohort.refusal`` and then
raise the ``ValueError`` below inside ``fit``. ``HORIZONS`` is ``(1, 5, 22, 66)`` and nothing
configures one, so no non-prefix domain is built for a case that cannot occur; whoever adds such
a horizon meets this paragraph first.

**A null or degenerate column is a refusal, not a fit around it.** Null at the origin, too thin in
the training window, or singular only because of the column (constant, or collinear with the HAR
regressors, where the HAR alone would fit), the contestant raises ``ModelSkip`` naming the column
(R87): recorded against this contestant, not filed as an unfittable window for the whole cohort.
Conformance clause 10 nulls the column in the view's training window and its row together, so it
exercises only the first check: ``fit`` tests the row before it counts the training rows, and the
null row always fires first. Each branch is pinned by its own test (null at the origin,
``test_it_skips_an_origin_whose_iv_column_is_null``; too thin,
``test_it_skips_when_too_few_training_rows_carry_the_iv_column``). A window the
HAR regressors cannot fit either stays the window's ``SchemaError``. There is no fallback to the
plain HAR -- that would make the contestant become the baseline while still being reported as
implied-variance.

The regression is ``volab.walkforward.fit_ols``, reached through the module attribute for the
reason ``volab.models.recalibrated`` gives, and no numpy, scipy or arch is imported.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

import volab.walkforward as wf
from volab.errors import ModelSkip, SchemaError
from volab.features.build import B1_HORIZONS
from volab.models.base import Domain, Forecast, Forecaster, TrainingView

# The horizons with an implied-variance maturity (``IV_SERIES``: VIX1D, VIX9D, VIX) and the column
# each reads. Spelled out here, not derived, because the Domain is a declaration the conformance
# suite checks against the view's real columns.
DOMAIN = Domain(
    max_horizon=22,
    per_horizon=((1, "iv_var_h1"), (5, "iv_var_h5"), (22, "iv_var_h22")),
)


class _IvForecaster:
    """The fitted regression. ``forecast`` only checks it is asked what it was fitted for."""

    def __init__(self, value: float, observations: int, horizon: int) -> None:
        self.observations = observations
        self._value = value
        self._horizon = horizon

    def forecast(self, horizon: int) -> Forecast:
        # ``ValueError`` and not ``SchemaError``: ``evaluate`` files the second under "the window
        # was unfittable", so a wiring bug would pass as a data problem (see ``Forecaster``).
        if horizon != self._horizon:
            raise ValueError(
                f"fitted for horizon {self._horizon}, asked to forecast horizon {horizon}"
            )
        return Forecast(self._value, self.observations)


def _fit_matched(view: TrainingView, column: str, name: str) -> Forecaster:
    """The HAR regressors plus ``column``, fitted on ``view``; shared by both IV contestants.

    The caller has already checked that ``column`` is the one it declares at ``view.horizon`` and
    that the view carries it. Every refusal names ``name``, the contestant that read it.
    """
    if pd.isna(view.row[column]):
        raise ModelSkip(f"{name}: {column} is null at the origin {view.origin}")
    regressors = (*wf.HAR_REGRESSORS, column)
    # The rows ``fit_ols`` will actually use, by the harness's own definition of enough rows.
    carried = wf.training_rows(view.training, view.response, (column,))
    if carried < view.minimum_training:
        raise ModelSkip(
            f"{name}: {carried} training row(s) at {view.origin} carry {column} together "
            f"with the HAR regressors and the response, fewer than the "
            f"{view.minimum_training} required"
        )
    try:
        fit = wf.fit_ols(view.training, regressors, view.response)
    except SchemaError as singular:
        # Only this contestant reads ``column``, so a singular system it alone causes is its
        # refusal: a ``SchemaError`` out of ``fit`` skips the origin for the whole cohort (R87).
        # It is this column's fault only if the HAR regressors alone still fit the window; if
        # they do not, the window is unfittable for everyone and the error is left to say so.
        # That refit sees every training row, not only those carrying ``column``, so a system
        # singular on the carrying subset alone is also counted as the column's.
        try:
            wf.fit_ols(view.training, wf.HAR_REGRESSORS, view.response)
        except SchemaError:
            raise singular from None
        raise ModelSkip(
            f"{name}: the regression with {column} at {view.origin} is unfittable "
            f"although the HAR regressors alone fit: {singular}"
        ) from singular
    return _IvForecaster(fit.predict(view.row), fit.observations, view.horizon)


@dataclass(frozen=True)
class HarRvIv:
    # Read-only properties, for the reason given on ``Forecaster.observations``: a settable
    # Protocol member would reject a frozen dataclass under ``mypy --strict``.
    @property
    def name(self) -> str:
        return "har_rv_iv"

    @property
    def fit_depends_on_horizon(self) -> bool:
        return True

    @property
    def domain(self) -> Domain:
        return DOMAIN

    def fit(self, view: TrainingView) -> Forecaster:
        column = f"iv_var_h{view.horizon}"
        # Not a data problem: ``evaluate`` never hands a horizon the domain refuses, so a view
        # without the column is wiring, and a ``SchemaError`` would file it as an unfittable window.
        # The declared horizons too, not only the column's presence: ``iv_var_h66`` exists since
        # the matched-IV columns (VIX3M), and this contestant must still refuse h=66 as wiring.
        declared = dict(DOMAIN.per_horizon)
        if (
            declared.get(view.horizon) != column
            or column not in view.row.index
            or column not in view.training.columns
        ):
            raise ValueError(
                f"{self.name} has no {column!r} in the view at h={view.horizon}: it declares a "
                f"column at h={[at for at, _ in DOMAIN.per_horizon]} only"
            )
        return _fit_matched(view, column, self.name)


def har_rv_iv() -> HarRvIv:
    """The shipped contestant."""
    return HarRvIv()


# The own-index variant (exploratory, plan 2026-12-05): at h=22 the subject's own 30-day index
# (``iv_var_own_h22``: VIX for SPY, VXN for QQQ, RVX for IWM) and at h=66 VIX3M (``iv_var_h66``).
# There is no matched short-dated index for QQQ or IWM, so h=1 and h=5 reuse VIX1D and VIX9D,
# exactly as ``har_rv_iv`` does; that way it answers all four horizons.
OWN_DOMAIN = Domain(
    max_horizon=66,
    per_horizon=(
        (1, "iv_var_h1"),
        (5, "iv_var_h5"),
        (22, "iv_var_own_h22"),
        (66, "iv_var_h66"),
    ),
)


@dataclass(frozen=True)
class HarRvIvOwn:
    """``har_rv_iv`` with each ETF's own implied-vol index at h=22, and VIX3M at h=66.

    Exploratory and outside the R130 registration. VXN and RVX index the Nasdaq-100 and the
    Russell 2000, a close but not exact match for QQQ and IWM; VIX3M is an S&P 500 index, so at
    h=66 it is the same cross-index proxy for QQQ and IWM that VIX is at h=22 for ``har_rv_iv``.
    At h=1 and h=5 it reads VIX1D and VIX9D, the columns ``har_rv_iv`` reads, because no matched
    short-dated index exists. The fit, and every refusal, is ``har_rv_iv``'s (``_fit_matched``).
    """

    @property
    def name(self) -> str:
        return "har_rv_iv_own"

    @property
    def fit_depends_on_horizon(self) -> bool:
        return True

    @property
    def domain(self) -> Domain:
        return OWN_DOMAIN

    def fit(self, view: TrainingView) -> Forecaster:
        column = dict(OWN_DOMAIN.per_horizon).get(view.horizon)
        # Wiring, not data, for the reason ``HarRvIv.fit`` gives.
        if column is None or column not in view.row.index or column not in view.training.columns:
            raise ValueError(
                f"{self.name} has no column for h={view.horizon} in the view: it declares "
                f"{dict(OWN_DOMAIN.per_horizon)}"
            )
        return _fit_matched(view, column, self.name)


def har_rv_iv_own() -> HarRvIvOwn:
    """The exploratory own-index contestant."""
    return HarRvIvOwn()


# B1's own-chain contestant (exploratory, R270): at each kept horizon the subject's own model-free
# implied variance from its option chain (``mfiv_var_own_h{h}``). B1 dropped h=1, so it has no
# column there and never falls back to a Cboe index, which would make it ``har_rv_iv`` again.
MFIV_DOMAIN = Domain(
    max_horizon=max(B1_HORIZONS),
    per_horizon=tuple((h, f"mfiv_var_own_h{h}") for h in B1_HORIZONS),
)


@dataclass(frozen=True)
class HarRvMfiv:
    """The HAR plus the subject's own option-chain MFIV for the same ``h`` sessions.

    Exploratory and outside the R130 registration. The fit, and every refusal, is ``har_rv_iv``'s
    (``_fit_matched``): a null or too-thin column is the contestant's ``ModelSkip``.
    """

    @property
    def name(self) -> str:
        return "har_rv_mfiv"

    @property
    def fit_depends_on_horizon(self) -> bool:
        return True

    @property
    def domain(self) -> Domain:
        return MFIV_DOMAIN

    def fit(self, view: TrainingView) -> Forecaster:
        column = dict(MFIV_DOMAIN.per_horizon).get(view.horizon)
        # Wiring, not data, for the reason ``HarRvIv.fit`` gives.
        if column is None or column not in view.row.index or column not in view.training.columns:
            raise ValueError(
                f"{self.name} has no column for h={view.horizon} in the view: it declares "
                f"{dict(MFIV_DOMAIN.per_horizon)}"
            )
        return _fit_matched(view, column, self.name)


def har_rv_mfiv() -> HarRvMfiv:
    """The exploratory own-chain MFIV contestant."""
    return HarRvMfiv()
