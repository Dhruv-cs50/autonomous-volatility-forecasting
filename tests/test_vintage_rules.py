"""The vintage rule in ``vintage_rules`` can fail: a later-vintage row is reported."""

from __future__ import annotations

import pandas as pd
import real_panel
from vintage_rules import vintage_violations


def test_the_vintage_guard_fails_on_a_later_vintage_row() -> None:
    """A revision filed under a later ``as_of`` is reported; first publications are not."""
    settings = real_panel.settings()
    for dataset, symbol, as_of, clean in [
        ("nasdaq_bars", "SPY", ["2024-03-05", "2024-03-07"], ["2024-03-04", "2024-03-05"]),
        ("fred", "DGS10", ["2024-03-05", "2024-03-08"], ["2024-03-05", "2024-03-06"]),
    ]:
        stamps = ["2024-03-04", "2024-03-05"]
        if dataset == "fred":
            ts = pd.to_datetime(stamps).tz_localize("UTC")
        else:
            ts = pd.to_datetime([s + " 21:00" for s in stamps]).tz_localize("UTC")
        planted = pd.DataFrame({"ts": ts, "as_of": pd.to_datetime(as_of)})
        good = pd.DataFrame({"ts": ts, "as_of": pd.to_datetime(clean)})
        assert not vintage_violations(good, dataset=dataset, symbol=symbol, settings=settings)
        assert vintage_violations(planted, dataset=dataset, symbol=symbol, settings=settings)
