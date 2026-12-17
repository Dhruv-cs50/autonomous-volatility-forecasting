# B1: model-free implied variance from option chains, as exogenous series

**Status:** approved by Dhruv on 2026-12-15, after the builder check. Building starts after A (F2). Decisions marked **(Dhruv)** were made by Dhruv in conversation. The
rest are proposals awaiting his review.

## Why

Dhruv has two goals for the option-chain study (B):
1. better volatility forecasts;
2. a test of whether those forecasts are worth money.

B1 is the first goal. B2, the delta-hedged straddle test, comes after it with its own design.

The implied-volatility inputs today are Cboe indices: VIX1D, VIX9D and VIX, plus VXN, RVX and VIX3M
once A lands. They are built on index options, not on SPY, QQQ or IWM themselves. B1 computes each
ETF's own implied variance, at each forecast horizon, directly from that ETF's option chain.

## Decided

- **Exploratory, on 2016–2025 only (Dhruv).**
  - The 2026 holdout is spent, and the chain data ends in December 2025.
  - So B makes no confirmatory claim; every result is labelled exploratory.
- **Data: the `anahatsingh-ui/options-dataset-hist` mirror, kept out of git (Dhruv).**
  - It mirrors Philipp Dubach's MIT-licensed dataset: end-of-day chains for SPY (2008–2025),
    QQQ (2011–2025) and IWM (2008–2025) as yearly Parquet files.
  - Columns include bid/ask, sizes, volume, open interest, IV and Greeks, from a 4:00 pm ET snapshot.
  - The original went offline in 2026, and the reason is unknown. The MIT licence covers the
    compilation, not the exchange quotes underneath it.
- **B1 before B2 (Dhruv).**
- **Approach 2 (Dhruv):** derive small daily series from the chains, and send them through A's
  exogenous path. The full chains never enter the store.
- **After B1-1's numbers (Dhruv, 2026-12-17; R270).** The numbers are in
  `.master/WS-C/option-mirror-coverage.tsv`, printed by `tools/option_mirror.py look`.
  - **h=1 is dropped.** B1 covers h = 5, 22 and 66 only, so `B1_HORIZONS = (5, 22, 66)`: 9 series,
    not 12. Before 2023 only 21–68% of days have a pair of expiries bracketing one session ahead;
    h = 5, 22 and 66 are bracketed on every day of every symbol-year.
  - **`MIN_STRIKES = 10`.** At that threshold at least 96% of bracketed days are usable at every
    h and symbol-year, except SPY 2017 at h=22 (82%).
    - SPY 2017's 46 short days all have one leg on a Wednesday weekly that was listed about five weeks
      out with only 10–11 strikes. After 1–3 zero bids, 8–9 are usable. The h=22 target, about 31
      calendar days, lands on exactly those new listings.
    - This is a listing pattern, not bad data. Those days stay null under the rule against
      substituting a later expiry.
  - **The mirror is read only by `tools/option_mirror.py`**, the one probe that
    `tests/test_import_discipline.py` lets import `duckdb`.
    - Task 3's `derive` moves there and writes its CSV payloads to the gitignored folder.
    - `src/volab` never imports DuckDB, and the source ratchet's `ALLOWED` is unchanged. This
      replaces Goal 1's `volab.ingest.option_chains` reader.
  - **The chains end before `dev_end`:** SPY on 2025-12-12, QQQ and IWM on 2025-12-15, not
    2025-12-31. So the last 11–13 sessions of every MFIV series are null, and they are never
    filled. 2025 holds 238 (SPY) and 239 (QQQ, IWM) chain days.

## Goals

1. **A derivation step,** `volab.ingest.option_chains` (name is my call). It reads the mirror's
   Parquet with DuckDB, one year at a time, and writes one daily value per
   `(symbol, horizon)` for h = 1, 5, 22, 66. Each value is the **model-free implied variance**
   (MFIV) over the next `h` sessions.
2. **Those series enter the store** as an exogenous dataset, through the same ingest → curate → load
   path A adds for VXN, RVX and VIX3M, with the same `as_of` rule as the other Cboe series.
3. **New feature columns** `mfiv_own_h1`, `mfiv_own_h5`, `mfiv_own_h22` and `mfiv_own_h66`.
   - Each is scaled to variance over the horizon, the same way `iv_h22` is.
   - They are kept out of the agent's vocabulary, as A's columns are.
4. **One new contestant,** `har_rv_mfiv` (name is my call).
   - It is HAR plus the MFIV column for its own horizon, in new **exploratory** cohorts.
   - This makes it directly comparable with `har_rv_iv` and A's `har_rv_iv_own`.
   - **It declines any horizon where its column does not exist.** It never falls back to a Cboe
     index. *(My call: a fallback to VIX1D at h=1 would make its forecast identical to
     `har_rv_iv`'s, a duplicate contestant that adds a counted trial with no new information.)*

## Non-goals

- B2: the straddle test, hedging and transaction costs.
- Storing raw chains in the store, or committing any chain file to git.
- Any change to an existing column, model, cohort, registered setting or the reveal.

## Anti-goals (a failure even if it works)

- A chain file, or a derived file containing quotes, is committed to git.
- Any byte of an existing feature column, target or persisted table changes.
- Any registered contestant's forecast changes.
- `python -m volab.reveal check` stops passing.
- An evaluation run, walk-forward CLI run or agent sprint happens without Dhruv's OK. Each one
  adds counted trials.

## Constraints

- **The seal rules stand:**
  - never set `allow_holdout`;
  - never read `VOLAB_HOLDOUT_UNLOCK`;
  - never add `@pytest.mark.holdout`;
  - do not extend the ratchet's `ALLOWED`.
  - The chains end at 2025-12-31, which equals `dev_end`, so the derived series never cross it.
- **8 GB machine:** DuckDB reads one year at a time, with only the columns needed, and never loads
  a whole year into pandas. The mirror is about 1.6 GB on disk.
- **The mirror is untrusted downloaded data:**
  - it is cloned into its own new directory outside the repository; the location is configured
    in settings;
  - it is read only as Parquet by DuckDB, and nothing in it is executed;
  - a manifest records the source URL, the commit of the mirror that was cloned, the fetch time
    and each file's SHA-256. The manifest is committed; the files are not.
- **The derived MFIV series stay out of git too (Dhruv, after the builder check).**
  - A's path archives every source under `data/vendor_payloads/`, which git tracks. B1's derived
    series are archived instead to a gitignored folder.
  - A guard test fails if any derived file is staged or tracked.
  - So a clean clone cannot rebuild them without the mirror. The committed manifest says how.
  - `DTB3` is a U.S. Treasury series and is archived like the other FRED series.

## Approaches considered

1. **Ingest the full chains** (53M rows) as a raw → curated dataset, and compute MFIV in the
   feature build.
   - Rejected: heavy on 8 GB, and most of it is never read.
2. **Derive daily MFIV series, and reuse A's exogenous path.** Chosen (Dhruv).
3. **Use the dataset's own Black-Scholes IV** for the at-the-money contracts.
   - Rejected: it is a European model applied to American options, its method is unknown, and
     stale quotes go unchecked.

## How MFIV is computed (proposal)

This follows the Cboe VIX white paper's method, applied to each ETF's chain on each date `d`.

1. **Target maturity.** `T` is the calendar time to the session `h` sessions after `d`, on the
   XNYS calendar, measured from the 4:00 pm snapshot.
2. **Expiries.** Pick the two expiries that bracket `T`: the near one with time-to-expiry `≤ T`,
   the next one `> T`. Exclude expiries less than one calendar day out.
3. **Per expiry:**
   - mid = (bid + ask) / 2;
   - the forward `F` comes from put-call parity at the strike where |call mid − put mid| is
     smallest, which avoids needing a dividend input;
   - `K0` is the first strike at or below `F`;
   - use out-of-the-money options with a nonzero bid, and stop after two consecutive zero bids;
   - σ² = (2/τ) Σ (ΔK/K²) e^{rτ} Q(K) − (1/τ)(F/K0 − 1)².
4. **Rate `r`.** The 3-month Treasury bill rate, FRED `DTB3`, added as an exogenous series with
   FRED's existing lag rule. It is a U.S. Treasury series.
5. **Interpolate** the two variances, in total-variance terms, to `T`.
6. **Convert** to variance over the `h` sessions on the scale the targets use. Follow how
   `iv_h22` converts VIX.
7. **Missing data.**
   - If no pair of expiries brackets `T`, **the value is null**. A variance to a later expiry is
     not a variance to `T`, so it is never used as one. *(My call, after the builder check: it keeps
     the column's meaning fixed and lets A's Cboe parser carry the series unchanged.)* How often
     this happens is counted in B1-1's report rather than stored as a `method` column.
   - If a day has too few usable strikes (threshold set after the data look), its value is null.
     Never fill it forward, matching the project's rule against forward-filling.

**h=1 is the uncertain one.** SPY did not have options expiring every day until around 2022, and
QQQ and IWM later or never. So h=1 often has no expiry inside `T`, and step 7 applies. The first
story measures how often, per symbol and year.

**B1-1 is a hard stop.** Its numbers go to Dhruv, who decides h=1 (keep it, keep it for some
symbols, or drop it) before B1-2 starts. A column that is null for most of 2016–2021 would trip the
walk-forward's coverage refusal, so this decision shapes the cohorts.

## Point-in-time rule

- A value for date `d` uses only `d`'s chain, taken at the 4:00 pm snapshot. That is the same
  moment as the bars' close.
- So `as_of = d`, which is the same rule as VIX's.
- A leak test checks two things:
  - the derivation reads rows of date `d` only;
  - a feature at origin `t` uses series values with `as_of ≤ t`.

## Stories

All run after A (F2), because B1 reuses A's exogenous path.

1. **B1-1: download and look.**
   - Clone the mirror and write the manifest.
   - Measure per symbol and year: expiries available, usable strikes near the money, and how
     often each horizon is bracketed.
   - Report before building; this decides h=1 and the strike threshold.
2. **B1-2: the MFIV derivation, tested on synthetic chains.**
   - Build a chain from Black-Scholes prices at a flat volatility σ. MFIV must recover σ² within a
     stated tolerance.
   - Test the forward, `K0` and the zero-bid cut-off separately.
3. **B1-3: the series into the store.** The 12 series (or 9, if h=1 is dropped) and `DTB3`, through
   A's ingest → curate → load path.
4. **B1-4: features and contestant.** The `mfiv_own_h*` columns, `har_rv_mfiv`, its cohorts, and
   the vocabulary exclusion.
5. **B1-5: real data and records.**
   - Build the features on real data.
   - Check byte identity of every existing column.
   - Record decisions, then stop.
   - Ask Dhruv whether to merge and, separately, whether to run the cohorts.

## Settled by the builder check

- **Variance scaling** follows `iv_var_h22`: σ² at `T`, multiplied by h/252. At h=1 this differs from
  the total variance to `T` over weekends and holidays (about 2x over a weekend). That difference is
  recorded as a limitation, not corrected.
- **`DTB3` timing:** it carries FRED's one-session lag, so the value for date `d` uses the latest
  `DTB3` with `as_of ≤ d`. It is ingested before the derivation runs, and the leak test's
  "date `d` only" rule exempts the rate.
- **Derivation window** starts on 2016-07-01, the exogenous warm-up date.
- **The bias from American-style options** (the formula assumes European exercise) is a recorded
  limitation.

## Left to the builder

- Module and test file names.
- The exact strike-count threshold, from B1-1's numbers.
- How the derived series are stored before ingest. A CSV like Cboe's is the simplest way to reuse
  A's parser.
