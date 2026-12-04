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
