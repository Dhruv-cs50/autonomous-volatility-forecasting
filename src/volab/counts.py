"""The ledgers' line counts, side by side (P5-C3, R183, R186).

``data/trials.jsonl`` is the project's trial ledger. R183 gives the agent its own ledgers,
``data/agent_trials.jsonl`` and ``data/agent_comparisons.jsonl``, so a trial an agent ran is not
in the first file's count. :func:`count_all` counts all three and keeps them separate, with
``total`` the sum of the two *trial* ledgers: ``agent_comparisons`` is comparison records, not
trials, and is reported beside the total rather than inside it.

**This module imports only the standard library and ``volab.jsonl`` (R212)**, which imports no
``volab`` module. It does not import ``volab.candidate``,
which defines the agent ledgers' paths: that resolves reference models and loads ``arch``, which
costs three seconds, and ``volab.leaderboard`` imports this module and was engineered not to pay
that (``leaderboard/__init__.py``). Nor does it import ``volab.walkforward``, whose
``count_trials`` is the trial ledger's writers' own counter: that module reaches ``volab.store``,
and the agent CLI is inside the R192 store-reach fence. All three paths are therefore repeated as
literals and ``tests/test_counts.py`` pins each to its original, and pins ``count_all(...).trials``
to ``count_trials`` on the same healthy files.

**A count is of parsed records, not lines** (audit finding 2): a non-blank line that is not a
JSON object -- a write torn by a killed process -- is not a record and is not counted, which is
how ``volab.leaderboard`` reads the same files, so its headline and its cohort breakdown agree.
``count_trials`` still counts non-blank lines, so on a torn ledger it is one higher.

**What this claims (R186).** ``count_trials`` is reachable only from its definition:
``tests/test_counts.py`` derives that by walking ``src/volab``, so every surface that prints a
trial count holds the agent ledgers' counts and prints :func:`agent_ledgers_line` beside it. That
test also walks the import graph to show this module does not reach ``volab.store``.

An absent ledger counts as zero and is not created.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from volab.jsonl import read_records

# Repeated from ``volab.candidate`` and ``volab.walkforward``, which are not imported (see the
# module docstring); ``tests/test_counts.py`` pins each to its original.
TRIAL_LEDGER: Path = Path("data") / "trials.jsonl"
AGENT_TRIAL_LEDGER: Path = Path("data") / "agent_trials.jsonl"
AGENT_COMPARISON_LEDGER: Path = Path("data") / "agent_comparisons.jsonl"


@dataclass(frozen=True)
class LedgerCounts:
    """Record counts of the three ledgers; ``total`` is ``trials + agent_trials`` only."""

    trials: int
    agent_trials: int
    agent_comparisons: int
    total: int


def agent_ledgers_line(counts: LedgerCounts) -> str:
    """The one line every surface printing a trial count prints beside it (R186).

    Zeros are printed when the agent ledgers are absent: an omitted line cannot be read as "no
    agent trials". The wording is the leaderboard's, which builds the line from this function.
    """
    return (
        f"  agent ledgers: {counts.agent_trials} agent trial(s) in "
        f"{AGENT_TRIAL_LEDGER.as_posix()}, {counts.agent_comparisons} agent comparison "
        f"record(s) in {AGENT_COMPARISON_LEDGER.as_posix()}; {counts.total} trial(s) across "
        "both trial ledgers"
    )


def _count_lines(path: Path) -> int:
    return len(read_records(path)[0])


def count_all(root: Path) -> LedgerCounts:
    """The parsed-record count of each ledger under ``root``; an absent file is ``0``.

    ``root`` is the **parent** of the storage root, i.e. ``settings.storage_root.parent``, since
    every ledger path (``data/trials.jsonl``, ``data/agent_trials.jsonl``, ...) already begins with
    ``data/``. Passing ``settings.storage_root`` itself finds no file and reports zeros (R211).
    """
    trials = _count_lines(root / TRIAL_LEDGER)
    agent_trials = _count_lines(root / AGENT_TRIAL_LEDGER)
    return LedgerCounts(
        trials=trials,
        agent_trials=agent_trials,
        agent_comparisons=_count_lines(root / AGENT_COMPARISON_LEDGER),
        total=trials + agent_trials,
    )
