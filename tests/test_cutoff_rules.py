"""The cutoff-choosing rules in ``cutoff_rules`` find what they name, on data built to hold it."""

from __future__ import annotations

import datetime as dt

import cutoff_rules as rules
import pandas as pd

from volab.config import load_settings
from volab.sessions import get_calendar, sessions_between

CALENDAR = get_calendar(load_settings())


def test_largest_moves_names_the_day_of_the_move_and_the_day_before() -> None:
    days = sessions_between(CALENDAR, dt.date(2024, 3, 4), dt.date(2024, 3, 15))
    values = pd.Series([10.0, 10.1, 10.2, 30.0, 10.3, 10.4, 10.5, 10.6, 10.7], index=days[:9])
    chosen = rules.largest_moves(values, 1)
    assert days[3] in chosen and days[2] in chosen


def test_around_gaps_names_the_missing_session_and_its_neighbours() -> None:
    sessions = sessions_between(CALENDAR, dt.date(2024, 3, 4), dt.date(2024, 3, 8))
    present = [sessions[0], sessions[1], sessions[3], sessions[4]]
    assert rules.around_gaps(present, sessions) == [sessions[1], sessions[2], sessions[3]]


def test_around_gaps_is_empty_for_a_series_with_no_hole() -> None:
    sessions = sessions_between(CALENDAR, dt.date(2024, 3, 4), dt.date(2024, 3, 8))
    assert rules.around_gaps(sessions, sessions) == []


def test_half_days_finds_the_day_after_thanksgiving() -> None:
    found = rules.half_days(CALENDAR, dt.date(2024, 11, 1), dt.date(2024, 12, 31))
    assert dt.date(2024, 11, 29) in found


def test_around_closures_brackets_the_2025_day_of_mourning() -> None:
    found = rules.around_closures(CALENDAR, dt.date(2025, 1, 1), dt.date(2025, 1, 31))
    assert found == [dt.date(2025, 1, 8), dt.date(2025, 1, 10)]


def test_strided_spreads_across_the_span_and_keeps_the_last_day() -> None:
    days = sessions_between(CALENDAR, dt.date(2024, 1, 2), dt.date(2024, 12, 31))
    picked = rules.strided(days, 10)
    assert days[-1] in picked and 10 <= len(picked) <= 11 and picked[0] == days[0]


def test_first_session_is_the_earliest_day_or_nothing() -> None:
    days = sessions_between(CALENDAR, dt.date(2024, 3, 4), dt.date(2024, 3, 8))
    assert rules.first_session(days[::-1]) == [days[0]]
    assert rules.first_session([]) == []


def test_choose_returns_every_kind_within_bounds() -> None:
    days = sessions_between(CALENDAR, dt.date(2024, 11, 18), dt.date(2025, 1, 31))
    values = pd.Series([10.0 + (i % 5) for i in range(len(days))], index=days)
    values.iloc[10] = 40.0
    del_day = days[20]
    values = values.drop(del_day)
    last = dt.date(2025, 1, 20)
    chosen = rules.choose(values, calendar=CALENDAR, last=last, moves=2, stride=5)
    assert set(chosen) == set(rules.KINDS)
    assert days[10] in chosen["largest_moves"]
    assert del_day in chosen["around_gaps"]
    assert dt.date(2024, 11, 29) in chosen["half_days"]
    assert dt.date(2025, 1, 8) in chosen["around_closures"]
    assert chosen["first_session"] == [days[0]]
    assert chosen["strided"]
    assert all(days[0] <= d <= last for found in chosen.values() for d in found)
