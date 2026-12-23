"""Model-free implied variance (MFIV) from one ETF option chain, by the Cboe VIX white-paper method.

Pure functions, no I/O. The DuckDB read of the mirror and the archiving live in
``tools/option_mirror.py derive`` (R270); this module only computes, and writes and parses the
payload format (B1 task 2; design ``docs/superpowers/specs/2026-12-15-option-implied-
variance-b1-design.md``). A chain frame holds one symbol on one date, with columns ``expiration``
(date), ``strike``, ``type`` (``"call"``/``"put"``), ``bid`` and ``ask``.

Rules a reader would otherwise have to reverse-engineer:

- A quote is dropped before anything else if its bid or ask is missing, its ask is not positive,
  or it is crossed (bid > ask). Strike spacing ``ΔK`` is then taken over the strikes that survive
  the walk, so a dropped quote gives exactly the result of deleting it.
- A K0 with only one valid side gets the other from parity, ``C - P = e^(-rτ)(F - K0)``.
- A zero bid stays in the walk: one is skipped, two in a row end it.
- Too few usable strikes, no forward, no bracketing pair of expiries, or a non-positive variance
  all give ``None``. A later expiry is never used in place of a missing one, and nothing is filled.
- Exercise is assumed European; the ETF options are American. That bias is a recorded limitation.
"""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Iterable
from zoneinfo import ZoneInfo

import pandas as pd

from volab.ingest.vix import parse_vix

# Dhruv's B1-1 decision (R270): >= 0.96 of bracketed days usable at h=5/22/66 bar SPY 2017 h=22.
MIN_STRIKES = 10
_MINUTES_PER_YEAR = 525_600
_NEW_YORK = ZoneInfo("America/New_York")
_SETTLEMENT = dt.time(16)  # ETF options are PM-settled at the 4:00 pm close


def year_fraction(start: dt.datetime, end: dt.datetime) -> float:
    """Calendar minutes from ``start`` to ``end`` over minutes per year, as in the VIX method."""
    if start.tzinfo is None or end.tzinfo is None:
        raise ValueError("year_fraction needs timezone-aware datetimes")
    return (end - start).total_seconds() / 60 / _MINUTES_PER_YEAR


def _valid(quotes: pd.DataFrame) -> pd.DataFrame:
    """Quotes with a bid and a positive, uncrossed ask, with ``mid`` added, indexed by strike."""
    ok = quotes["bid"].notna() & quotes["ask"].notna() & (quotes["ask"] > 0)
    ok &= quotes["bid"] >= 0
    ok &= quotes["bid"] <= quotes["ask"]
    out = quotes.loc[ok, ["strike", "bid", "ask"]].copy()
    out["mid"] = (out["bid"] + out["ask"]) / 2
    return out.drop_duplicates("strike").set_index("strike").sort_index()


def forward_and_k0(
    calls: pd.DataFrame, puts: pd.DataFrame, tau: float, rate: float
) -> tuple[float, float]:
    """Put-call-parity forward at the strike minimising |C - P|, and K0 (max strike <= F).

    Raises ``ValueError`` if no strike has a valid call and put quote.
    """
    c, p = _valid(calls)["mid"], _valid(puts)["mid"]
    both = c.index.intersection(p.index)
    if both.empty:
        raise ValueError("no strike has both a valid call and a valid put quote")
    gap = (c[both] - p[both]).abs()
    k_star = float(gap.index[int(gap.to_numpy().argmin())])
    forward = k_star + math.exp(rate * tau) * float(c[k_star] - p[k_star])
    strikes = c.index.union(p.index)
    # shortcut: tolerance keeps parity's float noise (F = 99.999...) from pushing K0 down a strike
    below = strikes[strikes <= forward * (1 + 1e-12)]
    if below.empty:
        raise ValueError("no strike at or below the forward")
    return forward, float(below.max())


def _walk(mids: pd.DataFrame, strikes: list[float]) -> list[tuple[float, float]]:
    """(strike, mid) outward along ``strikes``: skip a zero bid, stop after two in a row."""
    bids, mid = mids["bid"].to_dict(), mids["mid"].to_dict()
    taken: list[tuple[float, float]] = []
    zeros = 0
    for k in strikes:
        if k not in bids:
            continue
        if bids[k] == 0:
            zeros += 1
            if zeros == 2:
                break
            continue
        zeros = 0
        taken.append((k, float(mid[k])))
    return taken


def _strikes_used(
    chain_one_expiry: pd.DataFrame, tau: float, rate: float
) -> tuple[float, float, list[tuple[float, float]]] | None:
    """(F, K0, [(strike, Q)] ascending) the variance sums over, or ``None`` without a forward."""
    calls = chain_one_expiry[chain_one_expiry["type"] == "call"]
    puts = chain_one_expiry[chain_one_expiry["type"] == "put"]
    try:
        forward, k0 = forward_and_k0(calls, puts, tau, rate)
    except ValueError:
        return None
    c, p = _valid(calls), _valid(puts)
    below = _walk(p, sorted((k for k in p.index if k < k0), reverse=True))
    above = _walk(c, sorted(k for k in c.index if k > k0))
    p_mid, c_mid = p["mid"].to_dict(), c["mid"].to_dict()
    gap = math.exp(-rate * tau) * (forward - k0)  # C - P at K0, by parity
    put = float(p_mid[k0]) if k0 in p_mid else float(c_mid[k0]) - gap
    call = float(c_mid[k0]) if k0 in c_mid else put + gap
    centre = (k0, (put + call) / 2)
    return forward, k0, sorted([*below, centre, *above])


def usable_strikes(chain_one_expiry: pd.DataFrame, tau: float, rate: float) -> int:
    """How many strikes ``expiry_variance`` would sum over; 0 without a forward."""
    found = _strikes_used(chain_one_expiry, tau, rate)
    return 0 if found is None else len(found[2])


def expiry_variance(chain_one_expiry: pd.DataFrame, tau: float, rate: float) -> float | None:
    """Annualised σ² for one expiry, or ``None`` (fewer than ``MIN_STRIKES`` usable, or σ² <= 0)."""
    found = _strikes_used(chain_one_expiry, tau, rate)
    if found is None or len(found[2]) < MIN_STRIKES:
        return None
    forward, k0, used = found
    ks = [k for k, _ in used]
    total = 0.0
    for i, (k, q) in enumerate(used):
        lo = ks[i - 1] if i > 0 else k
        hi = ks[i + 1] if i < len(ks) - 1 else k
        dk = (hi - lo) / (2 if 0 < i < len(ks) - 1 else 1)
        total += dk / k**2 * q
    sigma2 = 2 / tau * math.exp(rate * tau) * total - (forward / k0 - 1) ** 2 / tau
    return sigma2 if math.isfinite(sigma2) and sigma2 > 0 else None


def bracketing_expiries(
    expirations: Iterable[dt.date], asof: dt.datetime, target: dt.datetime
) -> tuple[tuple[dt.date, float], tuple[dt.date, float]] | None:
    """((near, τ1), (next, τ2)) with τ1 <= τ(target) < τ2, both at least one calendar day out.

    Expiries settle at 16:00 America/New_York. ``None`` if no such pair exists.
    """
    tau = year_fraction(asof, target)
    one_day = 1440 / _MINUTES_PER_YEAR
    taus = {
        expiry: year_fraction(asof, dt.datetime.combine(expiry, _SETTLEMENT, tzinfo=_NEW_YORK))
        for expiry in set(expirations)
    }
    taus = {e: t for e, t in taus.items() if t >= one_day}
    near = [e for e, t in taus.items() if t <= tau]
    far = [e for e, t in taus.items() if t > tau]
    if not near or not far:
        return None
    e1, e2 = max(near, key=taus.__getitem__), min(far, key=taus.__getitem__)
    return (e1, taus[e1]), (e2, taus[e2])


def mfiv(chain: pd.DataFrame, asof: dt.datetime, target: dt.datetime, rate: float) -> float | None:
    """Annualised σ² at ``target``, interpolated in total variance between the bracketing expiries.

    ``None`` if ``bracketing_expiries`` finds no pair, or if either leg has no variance. A later
    expiry never stands in for a missing leg.
    """
    pair = bracketing_expiries(chain["expiration"], asof, target)
    if pair is None:
        return None
    (e1, tau1), (e2, tau2) = pair
    v1 = expiry_variance(chain[chain["expiration"] == e1], tau1, rate)
    v2 = expiry_variance(chain[chain["expiration"] == e2], tau2, rate)
    if v1 is None or v2 is None:
        return None
    tau = year_fraction(asof, target)
    w = (tau2 - tau) / (tau2 - tau1)
    sigma2 = (w * tau1 * v1 + (1 - w) * tau2 * v2) / tau
    return sigma2 if sigma2 > 0 else None


def to_vix_points(sigma2: float) -> float:
    """σ² as an annualised volatility in VIX points, ``100 * sqrt(σ²)``."""
    return 100 * math.sqrt(sigma2)


def payload_body(series: str, values: pd.Series) -> bytes:
    """A derived series as Cboe's close-only CSV (``DATE,<series>``, as VVIX's), VIX points.

    ``values`` is indexed by session date. A null day is omitted, never filled: the curated
    series then has no row for it, and the feature built on it is null that session. ``repr``
    keeps every float exactly, so the archive round-trips.
    """
    lines = [f"DATE,{series}"]
    lines += [f"{d:%m/%d/%Y},{float(v)!r}" for d, v in values.sort_index().items() if pd.notna(v)]
    return ("\r\n".join(lines) + "\r\n").encode("utf-8")


def parse_mfiv(
    body: bytes, *, symbol: str, fetched_at: dt.datetime, source_url: str
) -> pd.DataFrame:
    """Raw rows from a ``payload_body`` CSV, in ``parse_vix``'s schema with ``as_of`` = the date.

    The format is VVIX's, so ``parse_vix`` reads it unchanged: ``close`` only, no
    ``open``/``high``/``low``.
    """
    return parse_vix(body, symbol=symbol, fetched_at=fetched_at, source_url=source_url)
