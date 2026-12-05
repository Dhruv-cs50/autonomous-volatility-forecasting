"""The first-publication rule for ``as_of``, shared by checks that serve a read from memory.

A check that answers ``load_panel(end=t)`` by slicing one ``dev_end`` read is only right while no
key carries several vintages. ``load_panel`` keeps the latest vintage per ``(symbol, ts)``, so a
duplicate check on its output cannot fail; this rule looks at the surviving row's own ``as_of``
instead, which can.
"""

from __future__ import annotations

import pandas as pd

from volab.config import Settings
from volab.ingest.fred import DEFAULT_LAG_SESSIONS, FRED_LAG_SESSIONS
from volab.sessions import get_calendar, nth_session_after


def vintage_violations(
    frame: pd.DataFrame, *, dataset: str, symbol: str, settings: Settings
) -> list[str]:
    """Rows whose ``as_of`` is not the one their first publication would have carried.

    ``load_panel`` keeps the latest vintage per ``(symbol, ts)``, so a duplicate check on its
    output cannot fail. What can fail is the row itself: a revision filed under a later ``as_of``
    survives ``keep="last"`` and carries an ``as_of`` that disagrees with the observation. Bars,
    VIX and dividends are stamped with the session of their own ``ts`` (New York date); FRED is
    stamped the fetcher's lag in sessions after the observation date. A frame with none of these
    violations has one vintage per key, so slicing it by ``as_of`` is the store's own answer.
    """
    if dataset == "fred":
        lag = FRED_LAG_SESSIONS.get(symbol, DEFAULT_LAG_SESSIONS)
        calendar = get_calendar(settings)
        expected = [nth_session_after(calendar, stamp.date(), lag) for stamp in frame["ts"]]
    else:
        expected = list(frame["ts"].dt.tz_convert("America/New_York").dt.date)
    actual = list(frame["as_of"].dt.date)
    return [
        f"{dataset}/{symbol} ts {ts}: as_of {got} but its first publication is {want}"
        for ts, got, want in zip(frame["ts"], actual, expected, strict=True)
        if got != want
    ]
