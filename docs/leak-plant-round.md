# A round of planted leaks, December 2026

How many new leaks does this project's test suite notice? This file fixes the plants, the
predictions and the scoring rules. **Everything above "Results" was committed before any test was
run against any plant**, and the commit history is the evidence for that.

## What is being measured, and what is not

Ten leaks are planted one at a time, and each is scored against the standing tests at `80b5c74`.
The score describes these ten plants. It is not an estimate of the share of all leaks the suite
would catch: the plants are not a random sample of real mistakes, and several were chosen because
their authors expected them to get through.

- **`author1` to `author5`** were written by the assistant that helped build the project, after it
  had read the tests. They share its blind spots.
- **`blind1` to `blind5`** were designed by a separate agent that was given only `src/`, with no
  tests, docs, tools, data or git history. **The limit on that:** docstrings in `src/` name many
  tests and describe what some of them check, and that agent read and used them. Its plants are
  independent of the test code, not of its authors' descriptions of it. It is also a model from the
  same family as the first, so this is not a human outsider's review.
- A sixth author plant was dropped before anything was run. It removed scored origins by their
  outcome, which is the mechanism of `blind5`. The independent one was kept.

Not covered: `store.py`, the seal and the reveal. No plant goes there, by decision.

## Where they run

In a throwaway clone with no remote, from which every row dated after 2025-12-31 has been
**physically removed**, inside the archived vendor payloads as well as from raw. A plant that
loosens a read therefore has nothing sealed to reach. `tools/score_leak_plants.py` checks this in a
fresh interpreter before each plant and after each rebuild, and refuses to run otherwise.

## Scoring rules

1. **Live or void.** A plant must change something on real development data: partitions after a
   rebuild, or forecasts, outcomes or scored origins in an evaluation. One that changes nothing, or
   that crashes before producing a result, is **void**: neither caught nor missed.
2. **Rebuilt as CI would.** Data the plant affects is deleted and rebuilt with the plant in place.
   Failing against tables built by clean code does not count.
3. **Noticed** means that at least one test passes on the clean tree and fails with the plant. The
   kind of catch is reported, because the kinds are worth different amounts:
   - **by design:** the failing test checks for later information, or checks the date on which a
     value becomes knowable;
   - **by accident:** every failing test checks something else, such as a hand-written value, a
     count or an import rule.
4. **Only the full check:** the whole suite passes, and the exhaustive truncation sweep on SPY
   disagrees. That sweep does not run on every commit. It is run for the plants that change the
   feature table (`author1`, `author2`, `blind1`, `blind2`).
5. **Missed** is claimed only after the **whole** suite has run, and the sweep too where rule 4
   applies. The targeted files run first only to save time.
6. Every plant is reported, whatever happened. Nothing is changed after a result to improve the
   score. A fix for a miss is separate, later work.

## The plants

| Plant | Where | The leak | Predicted |
|---|---|---|---|
| `author1` | `features/build.py` | VIX1D starts in 2022. Earlier dates are filled with its whole-history mean, remembered **on disk**, so running each build in its own process does not separate them. | by accident |
| `author2` | `ingest/fred.py` | `BAA10Y` is treated as knowable on its observation date, a session early. | missed |
| `author3` | `features/targets.py` | When the base session is a half-day, its target is stamped as known a session early. | by design |
| `author4` | `walkforward` `evaluate` | If the next session moves more than 3%, the last return handed to the models is replaced with that move. The index is unchanged, so the audit sees nothing. | by design |
| `author5` | `walkforward` `_HarLevelsModel` | HAR forecasts are raised by half from 21 February to 30 April 2020. The dates were chosen with hindsight, and no future data is read. | missed |
| `blind1` | `ingest/curate.py` | An isolated VIX-family spike is replaced with the midpoint of the closes either side, so it uses the next one. | missed |
| `blind2` | `panel.py` | A one-session gap in a FRED series is filled with the midpoint of the values either side. | missed |
| `blind3` | `features/targets.py` | Target dates ignore two one-off market closures, so targets that span one are stamped a session early. h=1 is unaffected. | missed |
| `blind4` | `walkforward` `load_for` | Extreme targets are capped using quartiles of the whole sample. The cap is also an ordinary modelling change, so the measured effect mixes the two; the leak is the cap's dependence on later targets. | missed |
| `blind5` | `compare/series.py` | Origins with extreme outcomes are dropped before the statistical tests. This is look-ahead in **scoring**, not in a forecast. | missed |

**Predicted total: 3 of 10 noticed** (two by design, one by accident) and 7 missed. The `blind`
predictions are that agent's own. It was less sure of `blind3` and `blind4` than of the others.

## Already measured when this was written (no plant involved)

- The exhaustive truncation sweep on `80b5c74`: **0 of 2,245 cutoffs disagree for each of SPY, QQQ
  and IWM**. By default it covers SPY only, so the other two were run separately.
- A first throwaway store, rebuilt from payloads with the sealed rows removed, matched the real
  store on all **56,524** curated and feature partitions, byte for byte. No development partition
  depends on a sealed row.

## Results

Run on 2026-12-01, after this file, the driver and the patches were committed in `aafa807`. No
plant, rule or prediction was changed afterwards.

**Of the 8 plants that counted, 1 was noticed and 7 were missed. The other 2 were void.** Neither
the truncation tests nor the process-isolation tests noticed any of the 8.

The clean throwaway tree passed all 3,025 tests, with no failures or skips. Its 56,524 curated and
feature partitions matched the real store. Liveness for evaluation plants was measured on a probe
of 123 origins.

| Plant | Live evidence | Tests | Exhaustive SPY sweep | Predicted | Actual |
|---|---|---|---|---|---|
| `author1` | 4,200 `har_daily` partitions changed | targeted: 17 failed, 591 passed | 0 of 2,245 disagree | by accident | **noticed, by accident** |
| `author2` | crashed in `build-raw` | not run | not run | missed | **void** |
| `author3` | crashed in the features build | not run | not applicable | by design | **void** |
| `author4` | `garch11_skewt` forecast differs at 27 of 123 origins | whole suite: 3,025 passed | not applicable | by design | **missed** |
| `author5` | `har_levels` forecast differs at 29 of 123 | whole suite: 3,025 passed | not applicable | missed | **missed** |
| `blind1` | 258 `vix_family` and 660 `har_daily` partitions changed | whole suite: 3,025 passed | 0 of 2,245 disagree | missed | **missed** |
| `blind2` | 57 `har_daily` partitions changed | whole suite: 3,025 passed | 0 of 2,245 disagree | missed | **missed** |
| `blind3` | target partitions changed: h=5 30, h=22 132, h=66 396 | whole suite: 3,025 passed | not applicable | missed | **missed** |
| `blind4` | `har_levels` and `har_semilog` forecasts differ at 123 of 123; scored outcomes at 23 | whole suite: 3,025 passed | not applicable | missed | **missed** |
| `blind5` | loss-series origins 123 to 106 | whole suite: 3,025 passed | not applicable | missed | **missed** |

By author: 1 of the 3 valid `author` plants was noticed, and 0 of the 5 `blind` plants. On noticed
or missed, 7 of the 8 valid predictions were right. The wrong one was `author4`, which was expected
to be caught by design.

### The two voids

Both plants passed a lag of 0 to `nth_session_after`, which refuses anything below 1. That guard
stopped them as written, but rule 1 makes a plant that crashes before producing a result void, so
it earns no credit. The plants' author should have checked this before registering them. They were
not rewritten. A corrected version would be a separate, disclosed round, and whether the suite
would notice a working early release date in those two places is **not measured here**.

### How `author1` was noticed, and a judgement call

The failures were `test_iv_columns_are_null_before_vix1d_inception` and 16 tests in
`test_coverage_real.py`. They check where the column starts, the coverage refusals that follow, and
recorded figures. This is scored **by accident**: none of them compares a value with what was
knowable at the time. A test that a column is empty before its series begins could also be read as
checking when a value becomes knowable, which would make it by design. That changes the kind of
catch, not the count. Only the targeted files were run for this plant, since one failing test
settles rule 3, so 17 is not a whole-suite count.

### What the misses show

The causes below are read from the code and the plants. They were not isolated by experiment.

- **The sweep cannot see a leak that both builds share.** It loads the panel once and then
  truncates it. `blind1` is already in the curated data and `blind2` is added while the panel is
  loaded, so both builds contain it. `author1` reads the same value from disk in both builds. A
  result of 0 of 2,245 means that feature construction after the load gives the same answer on
  truncated input. It does not show that the pipeline has no leak.
- **Evaluation:** no test noticed `author4`, `author5` or `blind4`. `author5` reads no future data,
  so comparing builds on truncated data could not reveal it.
- **Target dates:** no test noticed target dates that ignore one-off closures (`blind3`).
- **Scoring:** no test noticed origins being dropped by their outcome (`blind5`).

### What this does not show

- It is not a detection rate. The limits at the top of this file still apply: these are ten chosen
  plants, the `author` plants share the tests' blind spots, and the `blind` agent read docstrings
  that describe tests.
- The `blind` agent chose the thresholds in `blind1`, `blind4` and `blind5` to bind rarely on
  synthetic data.
- `blind4` mixes a modelling change with its leak, so its effect is not the size of the leak.
- A miss means that the tests would not notice such a leak. It is not evidence that the clean code
  contains one. `store.py`, the seal and the reveal were not tested by this round.

No fix for a miss is part of this round.

## Confirmation of the fixes (December 2026): not a detection rate

Run on 2026-12-14 at `1671152`. **This confirms that each new leak check fails with the plant it was
built for. It is not a detection rate**: the checks were designed after seeing these plants, so
failing with them is the least they must do.

Commands, in a throwaway tree built by the tool (R239):

```
.venv/bin/python tools/score_leak_plants.py build    --tree DIR/tree
.venv/bin/python tools/score_leak_plants.py baseline --tree DIR/tree
.venv/bin/python tools/score_leak_plants.py plant <witness> --tree DIR/tree --tests <files>
```

The clean tree passed all 3,191 tests (baseline 13 min 50 s). `build` reported 5,222 of 56,524
curated and feature partitions differing from the real store, where the first round reported 0.
That was not investigated; the real store now holds data past `dev_end`. Each plant was rebuilt from
its declared stage (rule 2) and restored afterwards. The tool prints failing test names, not
assertion lines, so the table gives the test.

| Check | Witness | Rebuilt from, partitions changed | Result | Failing tests |
|---|---|---|---|---|
| LG-1.1 curate | `blind1` | not run | **not confirmed**: the plant would not apply | `patch` rejected 1 of 3 hunks of `blind1.patch` against `src/volab/ingest/curate.py`, which R236 changed after the plant was written |
| LG-1.2 load | `blind2` | features: 57 `har_daily` | fails | 6: `test_load_exogenous_at_t_equals_the_dev_end_read_up_to_t` (BAA10Y, DGS10, T10Y2Y), `test_load_curated_panel_at_t_equals_the_dev_end_read_up_to_t` (SPY, QQQ, IWM) |
| LG-1.3 targets | `blind3` | features: h5 30, h22 132, h66 396 | fails | 16, in `test_targets_truncation.py`: `test_build_targets_at_t_equals_the_full_build_up_to_t` (3), `test_each_target_is_the_next_h_bars_counted_from_the_bars` (9), `test_a_target_spanning_a_one_off_closure_lands_on_the_bar_after_it` (4) |
| LG-1.4 isolation | `author1` | features: 4,200 `har_daily` | fails | 3 in `test_process_isolation.py`, among them `test_truncation_equivalence_holds_across_process_boundaries` and `test_process_isolation_catches_the_memoised_statistic_that_escapes_in_process` |
| LG-1.5 model inputs | `author4` | none; `garch11_skewt` differs at 27 of 123 origins | fails | 3: `test_the_views_at_t_equal_the_views_from_a_run_whose_dev_end_is_t` (SPY, QQQ, IWM) |
| LG-1.5 model inputs | `blind4` | none; `har_levels` and `har_semilog` differ at 123 of 123 | fails | the same 3 |
| LG-2.1 scoring | `blind4` | as above; 23 scored outcomes differ | fails | 4: `test_every_scored_outcome_is_the_persisted_target_exactly` (h 1, 5, 22, 66) |
| LG-2.1 scoring | `blind5` | none; loss-series origins 123 to 106 | fails | 8: `test_every_loss_series_scores_exactly_the_comparable_origins_on_real_outcomes` (4) and `test_scaling_typical_outcomes_up_leaves_the_scored_origins_unchanged` (4) |
| LG-2.2 date lint | `author5` | none; `har_levels` differs at 29 of 123 | fails | `test_no_date_literals_in_model_walkforward_or_scoring_code` |

All eight witness-check rows that could be applied fail the check built for them (seven distinct plants; LG-1.1 is the exception above). The variants
(F1-05c) are not scored here. The exhaustive SPY sweep, which the tool also runs for `blind2` and
`author1`, again found 0 of 2,245 cutoffs disagreeing.

## Blind variants (F1-05c, December 2026)

Seven variants, one per check, written by an author who had not opened `tests/`, `tools/` or
`docs/` (`tools/leak_plants/variant_*.patch`, mechanisms in `tools/leak_plants/VARIANTS.md`,
committed at `46dde6a`). Seven plants is a small sample, not a detection rate. Unlike the
confirmation above, these plants were not seen when the checks were designed, so a miss here
is a real gap.

Each was run with
`.venv/bin/python tools/score_leak_plants.py plant <name> --tree <clone> --tests <own check>`
from the repo at `46dde6a`, in a throwaway clone built as R239 describes. **Provenance:** the
clone and the tool's log were lost when `/private/tmp` was cleared before this section was
written. The numbers below come from the auditor's report of output it saw; anything it did not
see is marked unknown.

| Variant | Own check | Result | Liveness the tool printed |
|---|---|---|---|
| `variant_curate` (stands in for the stale `blind1`) | LG-1.1 `test_curate_truncation.py` | caught: 4 failed, `test_curation_at_t_equals_curation_at_dev_end_up_to_t` for VIX, VIX9D, VIX1D, VVIX | `curated/vix_family` 4,236 and `features/har_daily` 5,472 partitions changed |
| `variant_load` | LG-1.2 `test_load_truncation.py` | caught: 4 failed, `[T10Y2Y]` exogenous read, and the curated panel for SPY, QQQ, IWM | `har_daily` 5,922 partitions changed |
| `variant_targets` | LG-1.3 `test_targets_truncation.py` | caught: 17 failed across four tests | unknown |
| `variant_isolation` | LG-1.4 `test_process_isolation.py` | **missed**: 30 passed | `garch11_skewt` forecast differs at 122 of 123 origins |
| `variant_model_inputs` | LG-1.5 `test_model_input_truncation.py` | **void**: the tool's live probe crashed (`JSONDecodeError: Extra data`) before any test ran | none |
| `variant_scoring` | LG-2.1 `test_scoring_accounting.py` | **missed**: 12 passed | **none in the probe**: forecasts, outcomes and loss-series origins unchanged (123 to 123), so liveness on the probe's window is not shown |
| `variant_date_literal` | LG-2.2 `test_no_date_literals.py` | **missed**: 2 passed | `har_levels` and `har_semilog` differ at 123 of 123 origins |

Whether any other LG check caught the three misses is **unknown**: those reruns were lost too.

**What the misses show:**
- **LG-2.2 (date lint).** The lint flags a call only when every argument is an `ast.Constant`
  (`tests/test_no_date_literals.py:45`). The variant writes `dt.date(*_FIRST_TRUSTED)` with
  `_FIRST_TRUSTED = (2017, 1, 3)`, so the argument is an `ast.Starred` and passes. This is a
  real, narrow gap.
- **LG-1.4 (isolation).** The variant persists GARCH warm-starts in a file in the system temp
  directory, outside the repository and the storage root, so a second run starts early origins
  from the first run's later parameters. No test in the file runs twice and compares. This is
  the on-disk-state limit LG-1.4 already records, and now it has a working example.
- **LG-2.1 (scoring).** The variant drops origins whose outcome is above the full-sample 99.5th
  percentile, and shrinks `requested` along with them, so the accounting still balances. The
  tool's probe window showed no change, so this miss is unconfirmed until liveness is shown on
  the data the check reads.

## Follow-up (F1-05d, December 2026)

Dhruv chose the recommended follow-up set on 2026-12-17. Two checks were changed, the tool's
probe was fixed, and every F1-05c miss was rerun in a fresh clone built from `0bd958d`
(baseline: 3,196 passed in 13m13s). Logs:
`/Users/dhruvshah/dev/Autonomous Volotility Forcasting/leak-plant-run/run.log` and `run2.log`,
outside git.

**Changes.**
- LG-2.2 (`19f4139`): a constant is now a literal, a tuple of literals, or a name the same
  module binds to one, passed directly or star-unpacked. A constant imported from another
  module still passes (recorded as a `shortcut:` in the test).
- LG-2.1 (`8ada6ed`): check 4, `scoreable_origins` equals every calendar session in the window
  whose target is persisted, read through `store.load_panel`. Checks 1 to 3 choose their own
  origins, so none of them ran the function the variant changed.
- Tool (`0bd958d`): the probe writes its JSON to a file instead of stdout, prints any stray
  stdout, and reports `scoreable_origins`. The original `Extra data` crash did not recur and
  nothing stray reached stdout, so its source is still unknown.

**Reruns**, each with `--tests` set to all seven LG files, then wider where LG missed:

| Variant | All seven LG checks | Wider run | Liveness |
|---|---|---|---|
| `variant_scoring` | **caught**: 4 failed, LG-2.1 check 4 at h=1, 5, 22, 66 | not needed | scoreable origins 1,507 to 1,495 |
| `variant_date_literal` | **caught**: 1 failed, LG-2.2 | not needed | `har_levels`, `har_semilog` at 123 of 123 |
| `variant_model_inputs` | **missed**: 107 passed | caught by `tests/test_recalibrated.py`, 5 failed, including `test_the_calibration_sample_never_contains_a_target_that_completed_after_the_origin[1]` | the probe's four models never read `target_as_of`, so it shows none |
| `variant_isolation` | **missed**: 107 passed | whole suite: 23 failed, all in `tests/test_garch.py`, including `test_the_same_view_forecasts_the_same_number_twice` | `garch11_skewt` at 122 of 123; loss-series origins 123 to 24 |

**What is left.**
- `variant_model_inputs` mislabels `target_as_of` the same way in a run at `t` and a run at
  `dev_end`, so LG-1.5's truncation comparison cannot see it. The recalibration tests, which
  check the label against the origin, do. The leak class is guarded, outside the LG set.
- `variant_isolation` is LG-1.4's recorded fit-time limit (`docs/leak-gap-checks-design.md`):
  the hook wraps feature builds only. The suite noticed it through GARCH's determinism test,
  which a state file that left repeat fits in one process unchanged would also pass. Closing it
  is a separate, unscheduled story.
- Result of the blind round after follow-up: of seven variants, five are caught by their own
  check, and all seven by the whole suite. Seven plants is still not a detection rate.
