"""B1 task 2: the VIX white-paper MFIV maths, on synthetic Black-Scholes chains only."""

from __future__ import annotations

import datetime as dt
import math
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from volab.ingest.option_mfiv import (
    MIN_STRIKES,
    bracketing_expiries,
    expiry_variance,
    forward_and_k0,
    mfiv,
    to_vix_points,
    usable_strikes,
    year_fraction,
)

NY = ZoneInfo("America/New_York")
RATE = 0.03
TAU = 30 / 365
FORWARD = 100.0


def _ncdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _bs(strike: float, sigma: float, tau: float, *, call: bool, forward: float = FORWARD) -> float:
    d1 = (math.log(forward / strike) + 0.5 * sigma**2 * tau) / (sigma * math.sqrt(tau))
    d2 = d1 - sigma * math.sqrt(tau)
    disc = math.exp(-RATE * tau)
    if call:
        return disc * (forward * _ncdf(d1) - strike * _ncdf(d2))
    return disc * (strike * _ncdf(-d2) - forward * _ncdf(-d1))


def _chain(
    sigma: float = 0.20,
    tau: float = TAU,
    strikes: range = range(50, 201),
    expiration: dt.date = dt.date(2024, 2, 1),
    forward: float = FORWARD,
) -> pd.DataFrame:
    rows = []
    for k in strikes:
        for kind in ("call", "put"):
            price = _bs(float(k), sigma, tau, call=kind == "call", forward=forward)
            rows.append(
                {
                    "expiration": expiration,
                    "strike": float(k),
                    "type": kind,
                    "bid": price,
                    "ask": price,
                }
            )
    return pd.DataFrame(rows)


def _set(chain: pd.DataFrame, strike: float, kind: str, **values: float) -> pd.DataFrame:
    out = chain.copy()
    mask = (out["strike"] == strike) & (out["type"] == kind)
    for column, value in values.items():
        out.loc[mask, column] = value
    return out


def test_flat_vol_chain_recovers_sigma_squared() -> None:
    assert expiry_variance(_chain(), TAU, RATE) == pytest.approx(0.04, rel=0.02)


def test_forward_comes_from_put_call_parity() -> None:
    chain = _chain()
    calls = chain[chain["type"] == "call"]
    puts = chain[chain["type"] == "put"]
    forward, k0 = forward_and_k0(calls, puts, TAU, RATE)
    assert forward == pytest.approx(100.0, abs=0.01)
    assert k0 == 100.0


def _forward_and_k0(chain: pd.DataFrame) -> tuple[float, float]:
    return forward_and_k0(chain[chain["type"] == "call"], chain[chain["type"] == "put"], TAU, RATE)


def test_forward_off_a_listed_strike_needs_the_k0_correction() -> None:
    # F = 100.99 sits between strikes, so -(F/K0 - 1)^2 / tau is non-zero; dropping it is +3.5%.
    assert expiry_variance(_chain(forward=100.99), TAU, RATE) == pytest.approx(0.04, rel=0.02)


def test_k0_is_the_strike_below_the_forward() -> None:
    assert _forward_and_k0(_chain(forward=100.5))[1] == 100.0


@pytest.mark.parametrize("days", [30, 5])
@pytest.mark.parametrize("kind", ["put", "call"])
def test_a_one_sided_k0_is_filled_by_parity(kind: str, days: int) -> None:
    tau = days / 365
    intact = _chain(tau=tau, forward=100.99)
    damaged = _set(intact, 100.0, kind, bid=float("nan"))
    calls, puts = damaged[damaged["type"] == "call"], damaged[damaged["type"] == "put"]
    assert forward_and_k0(calls, puts, tau, RATE)[1] == 100.0
    result = expiry_variance(damaged, tau, RATE)
    assert result == pytest.approx(expiry_variance(intact, tau, RATE), rel=0.01)


def test_two_consecutive_zero_bids_stop_the_walk() -> None:
    chain = _set(_set(_chain(), 60.0, "put", bid=0.0), 59.0, "put", bid=0.0)
    truncated = _chain(strikes=range(61, 201))
    assert expiry_variance(chain, TAU, RATE) == pytest.approx(
        expiry_variance(truncated, TAU, RATE), rel=1e-12
    )


def test_a_single_zero_bid_is_skipped_not_a_stop() -> None:
    chain = _set(_chain(), 60.0, "put", bid=0.0)
    deleted = _chain()
    deleted = deleted[~((deleted["strike"] == 60.0) & (deleted["type"] == "put"))]
    assert expiry_variance(chain, TAU, RATE) == pytest.approx(
        expiry_variance(deleted, TAU, RATE), rel=1e-12
    )


@pytest.mark.parametrize(
    ("strike", "kind", "values"),
    [
        (80.0, "put", {"bid": 2.0, "ask": 1.0}),  # crossed
        (130.0, "call", {"bid": 0.0, "ask": 0.0}),  # zero ask
        (85.0, "put", {"bid": float("nan")}),  # missing bid
    ],
)
def test_crossed_or_zero_ask_quotes_are_skipped(
    strike: float, kind: str, values: dict[str, float]
) -> None:
    bad = _set(_chain(), strike, kind, **values)
    deleted = _chain()
    deleted = deleted[~((deleted["strike"] == strike) & (deleted["type"] == kind))]
    result = expiry_variance(bad, TAU, RATE)
    assert result is not None
    assert result == pytest.approx(expiry_variance(deleted, TAU, RATE), rel=1e-12)


def test_too_few_strikes_gives_none() -> None:
    # MIN_STRIKES - 1 strikes in all, so at most MIN_STRIKES - 1 can be usable.
    few = _chain(strikes=range(100 - MIN_STRIKES // 2, 100 - MIN_STRIKES // 2 + MIN_STRIKES - 1))
    assert expiry_variance(few, TAU, RATE) is None


def test_no_forward_strike_gives_none() -> None:
    calls_only = _chain()
    assert expiry_variance(calls_only[calls_only["type"] == "call"], TAU, RATE) is None


def _close(day: dt.date) -> dt.datetime:
    return dt.datetime.combine(day, dt.time(16), tzinfo=NY)


def test_year_fraction_counts_calendar_minutes() -> None:
    start = _close(dt.date(2024, 1, 2))
    assert year_fraction(start, _close(dt.date(2024, 1, 3))) == pytest.approx(1440 / 525_600)


def test_year_fraction_refuses_naive_datetimes() -> None:
    with pytest.raises(ValueError, match="timezone"):
        year_fraction(dt.datetime(2024, 1, 2, 16), dt.datetime(2024, 1, 3, 16))


def test_no_bracketing_pair_gives_none() -> None:
    asof = _close(dt.date(2024, 1, 2))
    target = _close(dt.date(2024, 1, 9))
    later = pd.concat(
        [
            _chain(tau=year_fraction(asof, _close(d)), expiration=d)
            for d in (dt.date(2024, 1, 19), dt.date(2024, 2, 16))
        ]
    )
    assert mfiv(later, asof, target, RATE) is None


def test_an_expiry_under_one_day_out_does_not_bracket() -> None:
    # Expiring at today's close (0 days out) cannot be the near leg.
    asof = _close(dt.date(2024, 1, 2))
    target = _close(dt.date(2024, 1, 3))
    far = dt.date(2024, 1, 5)
    chain = pd.concat(
        [
            _chain(tau=1e-9, expiration=dt.date(2024, 1, 2)),
            _chain(tau=year_fraction(asof, _close(far)), expiration=far),
        ]
    )
    assert mfiv(chain, asof, target, RATE) is None


def test_interpolation_hits_the_known_total_variance() -> None:
    asof = _close(dt.date(2024, 1, 2))
    near_day, far_day = dt.date(2024, 1, 26), dt.date(2024, 2, 23)
    tau1 = year_fraction(asof, _close(near_day))
    tau2 = year_fraction(asof, _close(far_day))
    near = _chain(sigma=0.20, tau=tau1, expiration=near_day)
    far = _chain(sigma=0.30, tau=tau2, expiration=far_day)
    v1 = expiry_variance(near, tau1, RATE)
    v2 = expiry_variance(far, tau2, RATE)
    assert v1 is not None and v2 is not None
    target = _close(dt.date(2024, 2, 9))
    tau = year_fraction(asof, target)
    w = (tau2 - tau) / (tau2 - tau1)
    expected = (w * tau1 * v1 + (1 - w) * tau2 * v2) / tau
    assert mfiv(pd.concat([near, far]), asof, target, RATE) == pytest.approx(expected, rel=1e-9)


def test_to_vix_points() -> None:
    assert to_vix_points(0.04) == pytest.approx(20.0)


def test_usable_strikes_counts_what_the_variance_sums_over() -> None:
    near = _chain(strikes=range(80, 121))  # every model price is positive here
    assert usable_strikes(near, TAU, RATE) == 41
    stopped = _set(_set(near, 85.0, "put", bid=0.0), 84.0, "put", bid=0.0)
    assert usable_strikes(stopped, TAU, RATE) == 35  # 86..120
    assert usable_strikes(near[near["type"] == "call"], TAU, RATE) == 0


def test_bracketing_expiries_picks_the_nearest_pair_at_least_a_day_out() -> None:
    asof = _close(dt.date(2024, 1, 9))  # Tuesday
    expiries = [dt.date(2024, 1, d) for d in (9, 10, 12, 19, 26)]
    target = _close(dt.date(2024, 1, 17))
    pair = bracketing_expiries(expiries, asof, target)
    assert pair is not None
    assert [e for e, _ in pair] == [dt.date(2024, 1, 12), dt.date(2024, 1, 19)]
    assert pair[0][1] == pytest.approx(3 * 1440 / 525_600)
    # Target one day out: the only expiry at or under it is 0 days out, so no pair.
    assert (
        bracketing_expiries(expiries[:1] + expiries[2:], asof, _close(dt.date(2024, 1, 10))) is None
    )
