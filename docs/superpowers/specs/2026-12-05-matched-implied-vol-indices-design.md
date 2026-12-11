# Matched implied-volatility indices (VXN, RVX, VIX3M): short design

**Status:** approved by Dhruv on 2026-12-05. Building starts after the leak-gaps sprint closes.

## Why

The implied-volatility features use S&P 500 indices for all three ETFs:
- VIX1D at one session;
- VIX9D at five sessions;
- VIX at 22 sessions.

That is a poor match for QQQ (the Nasdaq-100) and IWM (the Russell 2000), and there is no
implied-volatility input at 66 sessions at all. Dhruv wants better forecasts. This is the cheap
first step (A). The option-chain study (B) comes after it, with its own design.

## What was checked (2026-12-05)

- Cboe serves `VXN_History.csv`, `RVX_History.csv` and `VIX3M_History.csv` from the host
  `volab.ingest.vix` already uses:
  - they are free and need no key;
  - each has the same five columns as VIX: DATE, OPEN, HIGH, LOW and CLOSE;
  - each starts in September 2009, before the development window opens in 2016.
- `fetch_vix` and `parse_vix` should therefore handle all three unchanged. The builder confirms
  this with a test before relying on it.
- VXN and VIX3M are not about QQQ and IWM exactly:
  - VXN and RVX are 30-day indices for the Nasdaq-100 and the Russell 2000, a close but not exact
    match for QQQ and IWM;
  - VIX3M is a 3-month S&P 500 index, so for QQQ and IWM at 66 sessions it is the same
    cross-index proxy that VIX is today.

## Goals

- Add VXN, RVX and VIX3M as exogenous series, through ingest, curate and load, with the same
  `as_of` rule as the other Cboe series.
- Add **new** feature columns and leave every existing one unchanged:
  - `iv_own_h22`: VIX for SPY, VXN for QQQ, RVX for IWM, scaled to variance over the horizon as
    `iv_h22` is;
  - `iv_h66`: VIX3M, for every symbol.
- Add a contestant (my call: `har_rv_iv_own`) that reads `iv_own_h22` at 22 sessions and
  `iv_h66` at 66, so it can be compared with `har_rv_iv` and HAR.

## Non-goals

- No change to any existing column, model, cohort or registered setting.
- Nothing in the registered holdout reveal changes; the new contestant is exploratory.
- No option chains. That is B.

## Anti-goals (a failure even if it works)

- Any byte of an existing feature column, target or persisted table changes.
- Any registered contestant's forecast changes.
- `python -m volab.reveal check` stops passing.
- Evaluation runs happen that Dhruv did not ask for. They add counted trials, so running them is
  his decision.

## Approaches considered

1. **Replace `iv_h22` with the matched index for QQQ and IWM.** Simplest. Rejected, because it
   changes a registered contestant's inputs (`har_rv_iv`).
2. **New columns in the existing feature table** (chosen). Additive, so the registered models
   read exactly what they read today. The persisted feature table gains columns and is rebuilt
   once; existing columns must be byte-identical before and after, and a test checks this.
3. **A separate feature dataset.** Isolates the change completely. But `evaluate` builds one
   table per origin through `build_features`, so a contestant could not see a second dataset
   without new plumbing. More work for the same protection that approach 2 gets from its
   byte-identity test.

## Constraints

- **Leak checks.** The sprint's checks cover the new series automatically:
  - curate and load truncation cover every configured exogenous series;
  - LG-1.1's planner fails on a series it does not map, so the builder must add the mapping
    rather than skip it.
- **Seal.** Raw files are written through the existing writers, which may write past
  `dev_end`. Every read stays bounded at `dev_end`.
- **Reveal.** Run `reveal check` again after the change. The holdout must still be untouched.

## Found while planning (2026-12-05): Dhruv chose (ii), as approved

Consequences accepted with (ii): the new columns are excluded from the agent vocabulary, the
reveal's holdout feature rows carry them as nulls (its 38 sealed reads stay unchanged), and the
persisted `har_daily` table is rebuilt once with existing columns byte-identical.

Approach 2 assumed new columns in `build_features` are invisible to registered work. They keep
registered forecasts unchanged, but three registered surfaces read `FEATURE_COLUMNS` or the
exogenous lists:

- **The reveal.** `volab.reveal` runs `build_features` on the holdout rows and writes them to
  `har_daily`, and it reads `VIX_SERIES` and `EXOGENOUS_READS` for its 38 sealed looks. Adding
  the new series to those lists changes the sealed reads. Leaving them out makes the holdout
  feature rows carry the new columns as nulls.
- **The agent vocabulary (R214).** `tests/test_agent_vocabulary.py` derives the committed
  vocabulary from `FEATURE_COLUMNS`, so new columns change what agents can use, unless excluded.
- **The persisted `har_daily` table** and the features CLI schema.

Two ways forward:

- **(i) Opt-in columns, built beside `build_features` (recommended).** A new
  `volab/features/matched_iv.py` builds the four columns from the panel. Separate
  `MATCHED_IV_READS` are loaded only when a cohort asks for them, and `evaluate` joins them into
  the per-origin table only for such a cohort. `FEATURE_COLUMNS`, `VIX_SERIES`, `EXOGENOUS_READS`,
  the reveal, the vocabulary and the persisted table are all untouched. Cost: a small hook in
  `evaluate`, `load_for` and `Cohort`.
- **(ii) As approved: add to `FEATURE_COLUMNS`.** Exclude the columns from the agent vocabulary,
  accept null columns in the reveal's holdout feature rows, and rebuild the persisted table once.
  Less code, but it touches three registered surfaces.

## Left to the builder

- The exact scaling constant for VIX3M: its maturity is 3 months, against 63 sessions for h66.
  It follows `SESSIONS_PER_YEAR` as the existing columns do.
- The contestant's class layout, following `src/volab/models/iv.py`.
- Where coverage refusals apply. VXN, RVX and VIX3M start in 2009, so there are none in the
  development window, but the builder confirms this.
