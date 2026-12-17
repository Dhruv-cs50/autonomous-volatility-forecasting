"""Run A of ``tests/test_model_input_truncation.py`` in a process of its own. Run as a script.

Not a test module: pytest does not collect it. The parent starts it with
``[sys.executable, "-B", "-W", "error", __file__, ...]`` from the clean slate
``test_process_isolation._clean_slate`` builds (a new empty working directory, ``TMPDIR``,
``HOME`` and cache, and an environment with nothing from the parent), the way the LG-1.4 build
children are started.

**One child for every symbol.** The child runs all the symbols' origins in one process, origin
by origin, so it starts once and the reads that do not depend on the symbol (the exogenous
series) are made once per ``t``. Its read cache (``memoized_reads``) is keyed on the dataset, the
symbol or series, the column and **``end``**, and a cache hit can only be for the same ``end``. The
guard allows only ``end <= t`` for the origin being worked on, so a cached read made at one ``t``
can answer only a call whose ``end`` is that same date and never a different ``t``, and nothing
read at ``dev_end`` is in it. Origins run in increasing order and a read at one ``t`` is never
reused for another.

**Why a child at all.** In one process, run A (``dev_end`` moved back to ``t``) and run B (the real
``dev_end``) share memory. A memo that ignores ``end`` -- the fence of ``blind4`` computed once per
``(symbol, horizon)`` and reused -- is filled by whichever run goes first and read by the other, so
the two agree and the leak is invisible. Measured by the reviewer of the first version of this
story. ``tests/test_process_isolation.py`` measures the same class on the feature build (its test
``test_a_memoised_full_sample_statistic_escapes_an_in_process_comparison``). Here run A never
shares a process with run B, and this child never reads at ``dev_end``, so nothing run B computed
from later data can reach it.

**This is a deliberate exception to "a child never reads the store".** That rule exists because
``conftest``'s holdout police does not exist in a child. The exception is made safe by a guard of
the child's own, installed before anything is read (``install_guard``):

* ``VOLAB_HOLDOUT_UNLOCK`` must be absent from the environment, or the process ends at once;
* every reference to ``volab.store.load_panel`` in every loaded module is replaced by a wrapper
  that refuses a call with ``allow_holdout`` true, and a call whose ``end`` is later than the
  origin ``t`` this child is currently working on (initially none, so a read before the first
  origin is refused too).

A refusal writes the reason to stderr and ends the process with ``EXIT_REFUSED``. It exits rather
than raises because a raised error can be swallowed by a broad ``except`` in the code under test.
The guard sees reads that go through ``load_panel``, the only reader in ``volab.store``; a reader
that bypassed it would not be seen, which is the same limit the conftest police has.

**What crosses the boundary, and how.** The child writes the results as a pickle on **stdout**,
and the parent reads ``finished.stdout`` as bytes. The child therefore writes nothing, and the
LG-1.4 write hook (``isolated_build.forbid_writes``) is installed in it: any file opened for
writing, and the other events that hook names, end the process with ``EXIT_REFUSED``.

**What this does and does not cover, precisely.**

* A cache **in memory** that ignores ``end`` (``blind4``'s fence computed once per
  ``(symbol, horizon)``): caught, because run A shares no process with run B and never reads at
  ``dev_end``, so A is computed from data up to ``t`` and B from data up to ``dev_end``.
* A cache **file written during the run** at a fixed path: caught, because the child cannot write
  it (the hook ends it) and the parent starts the child before it loads anything at ``dev_end``,
  so the parent cannot have filled the file first. The parent asserts that order.
* A cache **left on disk by an earlier process** at a fixed or package-relative path, then read
  by both runs: **not** caught. That is the limit LG-1.4 recorded: reads are allowed.
* The hook is blind to writes made inside C extensions (see ``isolated_build``'s docstring).

``--probe-past`` and ``--probe-write`` exist for the guards' own tests: a read one day past ``t``
and a file opened for writing must each end the process with ``EXIT_REFUSED``.
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import inspect
import json
import os
import pickle
import sys
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from unittest import mock

# Exit code of a child the guard ended. Distinct from 1, an ordinary Python failure.
EXIT_REFUSED = 86
UNLOCK_VARIABLE = "VOLAB_HOLDOUT_UNLOCK"

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for entry in (str(ROOT / "src"), str(HERE)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

if __name__ == "__main__" and UNLOCK_VARIABLE in os.environ:
    os.write(
        2, f"{UNLOCK_VARIABLE} is set in the child's environment: refusing to start\n".encode()
    )
    os._exit(EXIT_REFUSED)

# The first ``gettempdir()`` in a process writes a probe file, so it is made before the hook goes
# in, as ``isolated_build`` does. The hook is ``isolated_build.forbid_writes``, armed through a
# trampoline: importing ``isolated_build`` imports the engine, and the hook has to be registered
# (``sys.addaudithook`` cannot be undone) before that import to be the first one in the process,
# but it can only be *named* after it. It is armed (``ARMED``) straight after the imports, before
# ``load_settings`` and before any read; nothing the imports do writes, because of ``-B``.
ARMED: list[Any] = [None]


def _trampoline(event: str, args: tuple[Any, ...]) -> None:
    if ARMED[0] is not None:
        ARMED[0](event, args)


if __name__ == "__main__":
    tempfile.gettempdir()
    sys.addaudithook(_trampoline)

import isolated_build  # noqa: E402
import pandas as pd  # noqa: E402

import volab.panel as panel_module  # noqa: E402
import volab.walkforward as wf  # noqa: E402
from volab.config import Settings, load_settings  # noqa: E402
from volab.models.base import UNRESTRICTED, Cohort, Domain, Forecast, TrainingView  # noqa: E402
from volab.sessions import get_calendar  # noqa: E402

if __name__ == "__main__":
    ARMED[0] = isolated_build.forbid_writes

# What one origin came to: the one view the contestant saw, or the skip ``evaluate`` wrote.
Outcome = tuple[str, Any]


class _Answer:
    observations = 1

    def forecast(self, horizon: int) -> Forecast:
        return Forecast(1e-4, 1)


class Capture:
    """A contestant that records the views it is handed and forecasts a constant; nothing is fit."""

    name = "capture"
    fit_depends_on_horizon = False
    domain: Domain = UNRESTRICTED

    def __init__(self) -> None:
        self.views: list[TrainingView] = []

    def fit(self, view: TrainingView) -> _Answer:
        self.views.append(view)
        return _Answer()


def capture_at(
    panel: pd.DataFrame,
    targets: pd.DataFrame,
    *,
    symbol: str,
    horizon: int,
    origin: dt.date,
    minimum_training: int,
    settings: Settings,
) -> Outcome:
    """What ``evaluate`` hands the contestant at ``origin``.

    ``("view", view)`` if it was evaluated, else ``("skipped", the skips evaluate recorded)``.

    Asserts the contestant saw exactly one view when the origin was evaluated and none when it was
    skipped, so a count that drifted from the evaluation cannot pass quietly.
    """
    contestant = Capture()
    evaluation = wf.evaluate(
        panel,
        targets,
        [origin],
        symbol=symbol,
        horizon=horizon,
        calendar=get_calendar(settings),
        minimum_training=minimum_training,
        cohort=Cohort("capture", (contestant,)),
    )
    label = f"{symbol} h{horizon} {origin}"
    if evaluation.skipped:
        assert not contestant.views, f"{label}: skipped, yet the contestant saw a view"
        return "skipped", tuple(evaluation.skipped)
    assert len(contestant.views) == 1, f"{label}: {len(contestant.views)} views, expected 1"
    assert contestant.views[0].origin == origin
    return "view", contestant.views[0]


# Reads are made once per distinct call (same dataset, symbol or series, column and ``end``) in a
# process and handed out as copies. A call with a different ``end`` is a different read.
_BARS: dict[tuple[str, dt.date], pd.DataFrame] = {}
_EXOGENOUS: dict[tuple[str, tuple[str, ...], str, dt.date], pd.DataFrame | None] = {}


@contextmanager
def memoized_reads() -> Iterator[None]:
    """Read each ``(dataset, symbol or series, end)`` once per process; same calls, no repeats."""
    real_bars, real_exogenous = panel_module.load_bars, panel_module.load_exogenous

    def bars(settings: Settings, symbol: str, *, end: dt.date) -> pd.DataFrame:
        key = (symbol, end)
        if key not in _BARS:
            _BARS[key] = real_bars(settings, symbol, end=end)
        return _BARS[key].copy(deep=True)

    def exogenous(
        settings: Settings,
        dataset: str,
        series: Any,
        column: str,
        *,
        end: dt.date,
        report: Callable[[str], None] | None = None,
    ) -> pd.DataFrame | None:
        key = (dataset, tuple(series), column, end)
        if key not in _EXOGENOUS:
            _EXOGENOUS[key] = real_exogenous(settings, dataset, series, column, end=end)
        cached = _EXOGENOUS[key]
        return None if cached is None else cached.copy(deep=True)

    with (
        mock.patch.object(panel_module, "load_bars", bars),
        mock.patch.object(panel_module, "load_exogenous", exogenous),
    ):
        yield


# ---------------------------------------------------------------------------
# The child's own guard.
# ---------------------------------------------------------------------------

STATE: dict[str, dt.date | None] = {"limit": None}


def refusal(end: object, allow_holdout: bool, limit: dt.date | None) -> str | None:
    """Why a read to ``end`` is refused while the child works on ``limit``, or ``None``. Pure."""
    if allow_holdout:
        return "the read sets allow_holdout"
    if limit is None:
        return f"a read to end={end} before any origin was set"
    if type(end) is not dt.date:
        # A ``pd.Timestamp`` is a ``datetime.date`` that cannot be compared with one, so it would
        # raise ``TypeError`` instead of being refused; no read in this sweep passes one.
        return f"a read to end={end!r}, which is not a plain date"
    if end > limit:
        return f"a read to end={end}, later than the origin t={limit}"
    return None


def install_guard() -> None:
    """Replace every module's reference to ``store.load_panel`` with the checking wrapper."""
    import volab.store as store

    original = store.load_panel
    signature = inspect.signature(original)

    def guarded(*args: Any, **kwargs: Any) -> pd.DataFrame:
        bound = signature.bind(*args, **kwargs)
        bound.apply_defaults()
        reason = refusal(
            bound.arguments.get("end"),
            bool(bound.arguments.get("allow_holdout", False)),
            STATE["limit"],
        )
        if reason is not None:
            os.write(2, f"the child may read only to t, but it tried: {reason}\n".encode())
            os._exit(EXIT_REFUSED)
        return original(*args, **kwargs)

    for module in list(sys.modules.values()):
        for name, value in list(vars(module).items()):
            if value is original:
                setattr(module, name, guarded)


# ---------------------------------------------------------------------------
# The work.
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--plan",
        required=True,
        help='JSON {"SYMBOL": ["ISO date", ...]}: each symbol\'s origins, each < dev_end',
    )
    parser.add_argument("--horizons", required=True, help="comma-separated horizons")
    parser.add_argument("--minimum-training", type=int, required=True)
    parser.add_argument(
        "--probe-write", action="store_true", help="open a file for writing, then stop"
    )
    parser.add_argument(
        "--probe-past", action="store_true", help="read one day past the first origin, then stop"
    )
    arguments = parser.parse_args(argv)
    horizons = [int(value) for value in arguments.horizons.split(",")]
    plan = {
        symbol: {dt.date.fromisoformat(value) for value in days}
        for symbol, days in json.loads(arguments.plan).items()
    }
    every_origin = sorted({day for days in plan.values() for day in days})

    if arguments.probe_write:
        open("stray.txt", "w").close()
        print("the probe wrote a file and was not stopped")
        return 1

    real = load_settings()
    install_guard()
    results: dict[tuple[str, int, dt.date], Outcome] = {}
    with memoized_reads():
        # Origin outermost, so every read at one ``t`` is made while ``t`` is the limit, and the
        # reads that do not depend on the symbol are made once for all of them.
        for origin in every_origin:
            assert origin < real.splits.dev_end, f"{origin} is not before dev_end"
            settings = dataclasses.replace(
                real, splits=dataclasses.replace(real.splits, dev_end=origin)
            )
            STATE["limit"] = origin
            for symbol, days in sorted(plan.items()):
                if origin not in days:
                    continue
                if arguments.probe_past:
                    wf.load_targets(
                        settings, symbol, horizons[0], end=origin + dt.timedelta(days=1)
                    )
                    print("the probe read past t and was not stopped")
                    return 1
                for horizon in horizons:
                    panel, targets = wf.load_for(settings, symbol, horizon)
                    results[(symbol, horizon, origin)] = capture_at(
                        panel,
                        targets,
                        symbol=symbol,
                        horizon=horizon,
                        origin=origin,
                        minimum_training=arguments.minimum_training,
                        settings=real,
                    )
    pickle.dump(results, sys.stdout.buffer)
    sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
