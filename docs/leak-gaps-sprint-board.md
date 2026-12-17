# Leak-gaps sprint board

The design is in `docs/leak-gap-checks-design.md`. One implementer runs at a time, as the 8 GB
machine requires, and each story is committed with explicit pathspecs and pushed before the next
one starts.

**Every story starts the same way:** confirm which group the miss belongs to, by naming the
nearest existing test and saying why it did not fire. "Trigger absent" is fixed in the data, not
with a new property.

## Sprint LG-1: truncation at every stage · CLOSED 2026-12-11: audited 2026-12-05; CI green on `agent/leak-gap-checks` with R234 merged in (run `48722230694` on `0796a46`, and every run since)

| Story | Goal | Witness | Role | Depends on | Acceptance | State |
|---|---|---|---|---|---|---|
| LG-1.1 | Curate truncation: `curate_*(end=t)` equals the `dev_end` run up to `t`, each into its own scratch store | `blind1` | implementer | — | clean passes on real data; fails with `blind1` rebuilt; awkward cutoffs asserted present | done `bf9d0b3`, review fixes `7bfc95e` |
| LG-1.2 | Load truncation: `load_exogenous` and `load_curated_panel` with `end=t` equal the `dev_end` read up to `t` | `blind2` | implementer | LG-1.1 (shared cutoff rules) | same as above, with `blind2` | done `81a0020`, review fixes `58c78fb` |
| LG-1.3 | Targets: truncation of `build_targets`, plus an independent recount from bars of each `as_of` and value | `blind3` | implementer | LG-1.1 | same as above, with `blind3` | done `2d716c2`, review fixes `2e9b866`, `fb7b844` |
| LG-1.4 | Isolated children get an empty temp folder, home and working directory, plus a write-audit hook | `author1` | implementer | — | clean passes; fails with `author1`; the hook refuses a planted stray write | done `6310c7a`, review fixes `a31d0f5`, Linux-safe probe `a66ed6e` (Linux CI passed on `6a49c1d`, which contains it: 3,112 passed) |
| LG-1.5 | Model-input truncation through `load_for` with an earlier `dev_end`, comparing captured `TrainingView` values in isolated children | `author4`, `blind4` | implementer | LG-1.4 | clean passes; fails with each witness | done `46fca01`; rejected in review (an in-process memo filled by run B hid a leak from run A), reworked `869aadc`, `b81e232`, `1a8a563`: run A in one guarded child that never reads at `dev_end` and writes nothing |

## Sprint LG-2: scoring and hard-coded dates · IN PROGRESS

| Story | Goal | Witness | Role | Depends on | Acceptance | State |
|---|---|---|---|---|---|---|
| LG-2.1 | Scoring accounting: outcome equals the persisted target; `loss_series` origins equal `comparable`; scaling outcomes up keeps the origin set | `blind5`, `blind4` outcomes | implementer | — | clean passes; fails with each witness | done `486355a`; review fixes `77990b7` (every horizon, whole series): `blind5` and its two variants fail checks 2 and 3, `blind4` and its h>1 variant fail check 1 |
| LG-2.2 | AST ban on date literals in model, walk-forward and scoring code, with its own allow-list (not the ratchet's) | `author5` | implementer | — | clean passes; fails with `author5`; documented as a lint, not a leak test | done (8c83411) |

## Sprint LG-3: tools, records and acceptance · NOT STARTED

| Story | Goal | Role | Depends on | Acceptance | State |
|---|---|---|---|---|---|
| LG-3.1 | `sweep_truncation.py --stage {curate,load,targets,views}` exhaustive tiers; README corrections; decisions R234 onwards | implementer | LG-1, LG-2 | each tier prints a count; README states SPY-only default and pre-load blind spot | done (6cc3cfa); R238 |
| LG-3.2 | Acceptance: whole suite clean with measured time delta; each witness rescored; a variant per check written after it exists, by an author who has not read it | controller + delivery-auditor | LG-3.1 | results recorded as confirmation, not as a detection rate | todo |

## Per-commit time budget

The design allows about 3 minutes of added per-commit time in total. After LG-1.1 and LG-1.2, the
four new test files take 114 s (pytest's clock, measured 2026-12-04 on the 8 GB machine, under
memory pressure). `tests/test_load_truncation.py` accounts for about 95 s, of which its
faithfulness test, with real reads at every FRED gap, is about 55 s. If later stories exceed the
budget, LG-3.1 moves part of that faithfulness sweep to the exhaustive tier.

After LG-1.3: `tests/test_targets_truncation.py` adds about 18 s, so the new files total about
132 s of the 180 s budget. About 48 s is left for LG-1.4 to LG-2.2.

After LG-1.5 (superseded by the audit's measurement above): LG-1.4 added little that could be measured. `tests/test_model_input_truncation.py`
adds about 34-37 s (pytest's clock, load average 6-9), so the new files total about 170 s.
About 10 s is left for LG-2.1 and LG-2.2, which should be cheap. If they are not, LG-3.1 moves
work to the exhaustive tier.

After LG-2.1 (fix round, every horizon): two different figures, kept apart.
- **Standalone** (pytest's clock, the file run alone, 2026-12-10, load average 4-9): 16.5 s for
  12 tests. That includes import and collection, and four `real_panel.load_for("SPY", h)` reads
  of about 2.3-2.8 s each.
- **Marginal in a whole-suite process**, measured by timing the parts in one process at load
  average 7-9: about 2 s. The four `load_for` reads are the same cached reads
  `tests/test_coverage_real.py` makes for every horizon (and `test_walkforward`'s real tier at
  h=1), so they are paid once per process. What this file adds is the independent targets read
  (about 0.2 s per horizon), `evaluate` on six origins (about 0.3 s per horizon), and checks 2
  and 3 (about 0.02 s per test).
- The first round's figures (8.7 s and 25.3 s) were standalone times for h=1 only, at load 9-16.
  The budget total therefore rises by about 2 s, not by the standalone time: about 193 s
  against 180 s, before LG-2.2.

The design's wording for LG-1.5 said "isolated children". As built, run B stays in the parent
under conftest's police, and run A runs in one child. That child reads the store only at
`t < dev_end`, polices its own reads, and writes nothing. This is a deliberate, recorded exception
to "a child never reads the store".

## Sprint LG-1 audit (2026-12-05, delivery-auditor)

All five stories match git:
- the named commits exist and touch only `tests/` and `docs/`;
- `src/` and `data/` are unchanged against `7bb7314`, and `data/holdout_access.jsonl` is absent;
- all seven test files pass on clean code.

The audit could not re-check the witness runs, because the plant patches are kept outside this
branch's commits. The audit corrected four things:

- **Time is over budget.** Measured one file at a time, at load average 6-7 (rising to 29 at
  the end):

  | File | pytest's clock |
  |---|---|
  | curate | 31.9 s |
  | cutoff rules | 0.2 s |
  | vintage rules | 1.7 s |
  | load | 81.5 s |
  | targets | 17.4 s |
  | process isolation | 10.0 s |
  | model input | 48.1 s |

  That is about 191 s, over the 180 s budget. The earlier running totals (114 s, 132 s, 170 s)
  were taken under different load and understated it. LG-3.1's move of work to the exhaustive
  tier is therefore required, not conditional. The first candidates are the load file's
  faithfulness sweep and the model-input horizons 5 and 66.
- **The CI claim for LG-1.4 named the wrong commit.** It now names `6a49c1d`, the commit that
  carried that run.
- **A CI run failed and the board did not record it.** The run on `d8450fd` (a board-only
  commit, run `47469787627`) failed inside pytest. GitHub reported "The hosted runner lost
  communication with the server" after about an hour; a normal run takes about 16 minutes. Every
  step before pytest passed, and the next two runs, with the same tests, passed. The cause is
  unverified; runner memory starvation is possible. Watch CI durations.
  - *Follow-up (2026-12-11):* the next run on this branch, on `e0db68d` (run `47490683333`), was
    killed with exit 137 at about 90% of pytest. The diagnosis found the cause in `main`, not this
    branch: DuckDB's external file cache on the connection `volab.store._scan` read through. The
    fix is R234, merged as PR #36 (`7c7bb17`) and merged into this branch at `0578f6d`. LG-1
    closes when CI on this branch is green with it.
- **Design-doc "As built" notes** were missing for LG-1.2, LG-1.3 and LG-1.5. They are added.

## Found along the way (not in a story yet)

- `tests/test_truncation_equivalence.py:615` asserts no duplicate `(symbol, ts)` on `load_panel`
  output, which `load_panel` already de-duplicates, so the check can never fail. The LG-1.1 review
  found it. This is existing code; fix it after LG-1.1 lands its own failing-capable guard.
- `forward_rv_proxy` (`src/volab/features/targets.py`) sums over the reversed series, so a
  target's rounding depends on returns **after** its `as_of`. The LG-1.3 review measured it: up
  to about 1e-12 relative between a truncated build and the full build. That is far too small to
  matter for any figure, but it means persisted targets are not byte-identical to what was
  knowable at their `as_of`. A fix (summing each window independently, for example with `fsum`)
  would change persisted target bytes, so it is a decision with its own decisions-log entry, not
  part of LG-1.3.

## Not on this board

A fresh registered round of plants, to give an honest new score, is a separate decision for
Dhruv.
