"""Rules for choosing the cutoffs a truncation check must not skip, drawn from the data alone.

A truncation check that samples its cutoffs can miss a leak that only shows on a few dates, so
each check also sweeps the dates where a careless stage is most likely to misbehave. The rules
here name those dates **from the data and the calendar** -- never from any planted or imagined
leak's code -- so the same rules serve every stage that has to pass truncation equivalence:

* ``largest_moves``: the sessions of the k largest absolute day-over-day changes in a series, and
  the session before each. A stage that smooths or repairs an outlier from its neighbours acts
  exactly there.
* ``around_gaps``: the sessions on either side of a missing observation, and the missing session
  itself. A stage that fills or interpolates acts there.
* ``half_days``: sessions on which the exchange closed early.
* ``around_closures``: the sessions on either side of a one-off (ad hoc) closure, the days no
  recurring holiday rule predicts.
* ``first_session``: a series' own first session, where a stage has no history to lean on.
* ``strided``: an even sample of the whole span, so the awkward dates are not the only ones.

Every rule returns plain, sorted, de-duplicated dates, and ``choose`` bundles them by kind so a
check can assert that each kind contributed at least one cutoff it actually swept.
"""

from __future__ import annotations

import datetime as dt
import os
from collections.abc import Iterable, Sequence

import pandas as pd

from volab.sessions import sessions_between

KINDS: tuple[str, ...] = (
    "largest_moves",
    "around_gaps",
    "half_days",
    "around_closures",
    "first_session",
    "strided",
)


# Thins the exhaustive set for ``tools/sweep_truncation.py --stage ... --stride N``.
STRIDE_ENV = "VOLAB_SWEEP_STRIDE"

# ``(label, compared, disagreements)`` appended by each stage's sweep, so ``--stage`` can print a
# count from the very test code that asserts it.
TALLY: list[tuple[str, int, list[str]]] = []


def _tidy(days: Iterable[dt.date]) -> list[dt.date]:
    return sorted(set(days))


def largest_moves(values: pd.Series, k: int) -> list[dt.date]:
    """The day of each of the ``k`` largest absolute day-over-day changes, and the day before it.

    ``values`` is indexed by date and holds floats, already restricted to the series' sessions.
    """
    ordered = values.dropna().sort_index()
    change = ordered.diff().abs().dropna()
    biggest = change.nlargest(k).index
    days = list(ordered.index)
    chosen: list[dt.date] = []
    for day in biggest:
        chosen.append(day)
        position = days.index(day)
        if position > 0:
            chosen.append(days[position - 1])
    return _tidy(chosen)


def around_gaps(series_days: Sequence[dt.date], sessions: Sequence[dt.date]) -> list[dt.date]:
    """Each session the series lacks inside its own span, with the series' days either side.

    ``sessions`` is the exchange calendar over the series' span. A series that has no hole yields
    nothing, which is a fact about the data and not a failure of the rule.
    """
    present = sorted(set(series_days))
    if not present:
        return []
    have = set(present)
    chosen: list[dt.date] = []
    for day in sessions:
        if day in have or not (present[0] < day < present[-1]):
            continue
        chosen.append(day)
        chosen.append(max(d for d in present if d < day))
        chosen.append(min(d for d in present if d > day))
    return _tidy(chosen)


def half_days(calendar: object, first: dt.date, last: dt.date) -> list[dt.date]:
    """Sessions in ``[first, last]`` on which the exchange closed early."""
    early = {stamp.date() for stamp in calendar.early_closes}  # type: ignore[attr-defined]
    return _tidy(day for day in sessions_between(calendar, first, last) if day in early)  # type: ignore[arg-type]


def around_closures(calendar: object, first: dt.date, last: dt.date) -> list[dt.date]:
    """Sessions immediately before and after each one-off closure that falls in the window.

    One-off means the calendar lists it as ad hoc: a closure no recurring holiday rule produces,
    such as a day of national mourning or a storm. The sessions on its either side are chosen
    rather than the closure itself, which is not a session and so cannot be a cutoff.
    """
    chosen: list[dt.date] = []
    for stamp in calendar.adhoc_holidays:  # type: ignore[attr-defined]
        closed = stamp.date()
        if not first <= closed <= last:
            continue
        before = sessions_between(calendar, closed - dt.timedelta(days=10), closed)  # type: ignore[arg-type]
        after = sessions_between(calendar, closed, closed + dt.timedelta(days=10))  # type: ignore[arg-type]
        chosen += [d for d in before if d < closed][-1:] + [d for d in after if d > closed][:1]
    return _tidy(d for d in chosen if first <= d <= last)


def first_session(series_days: Sequence[dt.date]) -> list[dt.date]:
    return [min(series_days)] if len(series_days) else []


def strided(days: Sequence[dt.date], count: int) -> list[dt.date]:
    """About ``count`` days spread evenly across ``days``, always including the last."""
    ordered = sorted(set(days))
    if len(ordered) <= count:
        return ordered
    step = len(ordered) / count
    picked = {ordered[int(i * step)] for i in range(count)}
    picked.add(ordered[-1])
    return sorted(picked)


def choose(
    values: pd.Series,
    *,
    calendar: object,
    last: dt.date,
    moves: int = 10,
    stride: int = 25,
    exhaustive: bool = False,
) -> dict[str, list[dt.date]]:
    """Every rule's cutoffs for one series, by kind, none later than ``last``.

    ``values`` is indexed by date and holds the series' raw numbers. Cutoffs before the series'
    first session are dropped: a stage has nothing to curate there, so sweeping them proves
    nothing. A cutoff is a session of the calendar.

    ``exhaustive`` replaces the strided sample with every session from the first to ``last``,
    thinned to every ``VOLAB_SWEEP_STRIDE``-th (default 1, so none) for a documented reduced run.
    """
    days = sorted(values.index)
    first = days[0]
    sessions = sessions_between(calendar, first, last)  # type: ignore[arg-type]
    session_set = set(sessions)
    on_sessions = values[[d in session_set for d in values.index]]
    found = {
        "largest_moves": largest_moves(on_sessions, moves),
        "around_gaps": around_gaps(list(on_sessions.index), sessions),
        "half_days": half_days(calendar, first, last),
        "around_closures": around_closures(calendar, first, last),
        "first_session": first_session(list(on_sessions.index)),
        "strided": sessions[:: int(os.environ.get(STRIDE_ENV, "1"))]
        if exhaustive
        else strided(sessions, stride),
    }
    return {
        kind: [d for d in chosen if first <= d <= last and d in session_set]
        for kind, chosen in found.items()
    }
