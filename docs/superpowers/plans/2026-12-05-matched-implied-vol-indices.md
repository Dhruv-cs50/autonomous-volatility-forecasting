# Matched implied-volatility indices (VXN, RVX, VIX3M) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add VXN, RVX and VIX3M as exogenous series, four new feature columns built from them, and one exploratory contestant `har_rv_iv_own`, without changing any registered forecast or the holdout reveal's reads.

**Architecture:** The three series reuse the Cboe path (`fetch_vix`, `curate_vix`, dataset `vix_family`) under a **new** tuple `MATCHED_IV_SERIES`, so the reveal's `VIX_SERIES` and `EXOGENOUS_READS` stay unchanged. `build_features` appends four columns at the end of `FEATURE_COLUMNS`; the agent vocabulary excludes them. The contestant reuses `HarRvIv`'s fit through a shared helper.

**Tech Stack:** Python, pandas, DuckDB store, pytest. Run everything with `.venv/bin/python`.

**Spec:** `docs/superpowers/specs/2026-12-05-matched-implied-vol-indices-design.md` (approved; option (ii) chosen 2026-12-05).

## Global Constraints

- **Start only after the leak-gaps sprint (LG-1 to LG-3) closes**, and after the CI out-of-memory fix has landed, because Task 4 needs green CI. Work on a new branch from `main` in its own worktree, not on `agent/leak-gap-checks`.
- Seal: never set `allow_holdout`, never read `VOLAB_HOLDOUT_UNLOCK`, never add `@pytest.mark.holdout`. Every read stops at or before `dev_end` (2025-12-31). Raw writes past `dev_end` are allowed.
- Do not extend the holdout ratchet's `ALLOWED`.
- Leave `VIX_SERIES`, `EXOGENOUS_READS` and `IV_SERIES` unchanged, along with the reveal's `plan`, `canary_keys` and `derive_curated`. `expected_looks(settings)` stays 38.
- Leave `SHOOTOUT`, `MULTISTEP` and `PHASE3_IV` unchanged (`tests/test_preregistration_fence.py` must pass untouched).
- Existing feature columns keep their names, order, dtypes and values. New columns are appended **after** `has_distribution`.
- **No evaluation run** (`python -m volab.compare run`, walk-forward CLI, agent sprint) without Dhruv's explicit OK. Each run adds counted trials.
- One implementer at a time. Commit each task with explicit pathspecs (`git add -N` for new files), message ending `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`, and push after each task.
- 8 GB machine: run only the test files a task names, not the full suite, until Task 4.
- Per-commit time: the leak sprint left the budget at or over 180 s. New test files use synthetic data only. Measure each task's added time and record it on the board.

## Review Focus

1. **A reveal that silently reads the new series.** `plan(settings)` must name none of VXN, RVX or VIX3M, and `expected_looks` must be 38. The existing test checks only a formula over `len(VIX_SERIES)`, so add an explicit pin (Task 1).
2. **A subject with no matched index** (any symbol outside SPY, QQQ and IWM, such as a synthetic `TEST`). `iv_own_h22` and `iv_var_own_h22` come out null, never an error and never VIX (Task 2).
3. **A session where VXN or VIX3M has no row** (Cboe gaps). That session's value is null, with no forward-fill. The contestant raises `ModelSkip` at a null origin (Tasks 2 and 3).
4. **Existing columns moved by the change.** The same panel, with and without the three new series, gives identical existing columns, compared with `assert_frame_equal(check_exact=True)` including dtypes (Task 2). The real-data byte check is in Task 4.
5. **A proposal naming a new column.** The agent vocabulary is unchanged, so `iv_own_h22` is out of vocabulary and refused (Task 2).

---

### Task 1: The three series through ingest, curate and load

**Files:**
- Modify: `config/base.yaml`. `exogenous` becomes `[VIX, VIX9D, VIX1D, VVIX, VXN, RVX, VIX3M, BAA10Y, DGS10, T10Y2Y]`.
- Modify: `src/volab/features/build.py`. Add constants after `VVIX_SERIES`, and add `MATCHED_IV_SERIES` to `EXOGENOUS_SERIES`. `_subject` treats any symbol outside `EXOGENOUS_SERIES` as a second subject and raises, so this cannot wait for Task 2.
- Modify: `src/volab/ingest/__main__.py:32-40`, `EXOGENOUS_SOURCE`.
- Modify: `src/volab/panel.py:64-71` and `load_curated_panel` (around line 192).
- Modify: `tests/test_curate_truncation.py:70`, `tests/test_load_truncation.py:79` and `tests/test_truncation_equivalence.py:104`.
- Modify: `tests/conftest.py:134` and `tests/carved.py:51`. Both pin the exogenous list as a literal; add the three series. The store refuses a symbol outside `settings.exogenous`.
- Test: `tests/test_matched_iv_series.py` (new).

**Interfaces:**
- Produces, in `volab.features.build`:
  - `OWN_IV_SERIES: dict[str, str] = {"SPY": "VIX", "QQQ": "VXN", "IWM": "RVX"}`
  - `IV_H66_SERIES = "VIX3M"`
  - `MATCHED_IV_SERIES: tuple[str, ...] = ("VXN", "RVX", "VIX3M")`
  - `EXOGENOUS_SERIES` gains `MATCHED_IV_SERIES`.
- Produces, in `volab.panel`:
  - `MATCHED_IV_READS: tuple[tuple[str, tuple[str, ...], str], ...] = ((VIX_DATASET, MATCHED_IV_SERIES, CLOSE_COLUMN),)`
  - `load_curated_panel` reads `(*EXOGENOUS_READS, *MATCHED_IV_READS)`. The reveal keeps reading `EXOGENOUS_READS` alone.

- [ ] **Step 1: Write the failing tests** in `tests/test_matched_iv_series.py`:
  - `test_parse_vix_reads_a_five_column_vxn_body`: a two-row `DATE,OPEN,HIGH,LOW,CLOSE` body with CRLF, parsed with `symbol="VXN"`. It gives 2 rows with `open`, `high`, `low` and `close`, and `as_of` equal to the DATE.
  - `test_every_matched_series_is_configured_and_has_a_cboe_source`: each name in `MATCHED_IV_SERIES` is in `settings.exogenous`, and `EXOGENOUS_SOURCE[name] == "cboe_vix"`.
  - `test_the_registered_reads_are_unchanged`:
    - `VIX_SERIES == ("VIX1D", "VIX9D", "VIX", "VVIX")`;
    - no name in `MATCHED_IV_SERIES` appears in any `Read.symbols` of `reveal.plan(settings)`;
    - no name in `MATCHED_IV_SERIES` appears in `reveal.canary_keys(settings)`;
    - `reveal.expected_looks(settings) == 38`.
  - `test_a_store_without_the_matched_series_loads_with_them_null`: on a `carved.py`-style store whose `vix_family` holds only the four existing series, `load_exogenous` for `MATCHED_IV_READS` returns `None`, with no exception. This is the real store's state until Task 4. If `load_panel` raises something other than `DatasetNotFound` for an absent symbol, stop and report it; do not widen the `except`.
  - `test_load_curated_panel_reads_the_matched_series`: monkeypatch `volab.panel.load_panel` with a recorder, the way `tests/test_load_truncation.py`'s `_Served` does. Call `load_curated_panel(settings, "QQQ", end=dev_end)`, and assert that a read for `vix_family` named `MATCHED_IV_SERIES` was made with `end == dev_end`.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_matched_iv_series.py -q`. Expected: FAIL with ImportError on `MATCHED_IV_SERIES`.
- [ ] **Step 3: Implement** the constants, the `EXOGENOUS_SERIES` change, the config list and the two test literals, the three `EXOGENOUS_SOURCE` entries, `MATCHED_IV_READS` and the `load_curated_panel` change.
- [ ] **Step 4: Update the three existing leak tests:**
  - In `test_curate_truncation._plan`, route `name in VIX_SERIES or name in MATCHED_IV_SERIES` to `curate_vix`.
  - In `test_load_truncation`, iterate `(*EXOGENOUS_READS, *MATCHED_IV_READS)`.
  - In `test_truncation_equivalence`, make `VIX_FAMILY` become `("VIX", "VIX9D", "VIX1D", "VVIX", "VXN", "RVX", "VIX3M")`, and update its symbol-set assertion at line 299 to match.
- [ ] **Step 5: Run** `.venv/bin/python -m pytest tests/test_matched_iv_series.py tests/test_truncation_equivalence.py tests/test_features_build.py tests/test_reveal.py tests/test_preregistration_fence.py -q`. Expected: PASS.
  - Also confirm the LG-1.5 child's read cache in `tests/isolated_views.py` (`memoized_reads`) is keyed on the series as well as `end`, so the second `vix_family` read does not get the first read's frame back.
  - The curate and load truncation files read real data that will not hold VXN until Task 4. Run them now only to confirm they fail or skip on the missing raw data, not on a mapping error. Task 4 runs them for real.
- [ ] **Step 6: Commit** the files listed above with pathspecs, then push.

### Task 2: Four feature columns, kept out of the agent vocabulary

**Files:**
- Modify: `src/volab/features/build.py`: `FEATURE_COLUMNS` and `build_features` (after the FRED loop, around line 413).
- Modify: `src/volab/features/__main__.py:61`. `_VIX_SERIES` becomes `(*IV_SERIES.values(), VVIX_SERIES, *MATCHED_IV_SERIES)`.
- Modify: `src/volab/agent/vocabulary.py:108`.
- Modify: `tests/test_agent_vocabulary.py:188`. Its `excluded` set gains `MATCHED_IV_COLUMNS`.
- Test: `tests/test_matched_iv_features.py` (new).

**Interfaces:**
- Consumes: the Task 1 constants.
- Produces, in `volab.features.build`:
  - `MATCHED_IV_COLUMNS: tuple[str, ...] = ("iv_own_h22", "iv_var_own_h22", "iv_h66", "iv_var_h66")`, appended at the end of `FEATURE_COLUMNS`.
- Values:
  - `iv_own_h22` is the close of `OWN_IV_SERIES.get(subject)`, or all-null when the subject is not a key;
  - `iv_var_own_h22 = (iv_own_h22 / 100) ** 2 * (22 / SESSIONS_PER_YEAR)`;
  - `iv_h66` is VIX3M's close;
  - `iv_var_h66 = (iv_h66 / 100) ** 2 * (66 / SESSIONS_PER_YEAR)`.
  - All four go through `_exogenous_column`, so gaps stay null.
- Produces, in `volab.agent.vocabulary`: `VOCABULARY` additionally excludes `MATCHED_IV_COLUMNS`, so its value is unchanged and `_PINNED_VOCABULARY` stays untouched.

- [ ] **Step 1: Write the failing tests** in `tests/test_matched_iv_features.py`, on a small synthetic panel built like `test_truncation_equivalence`'s, with a subject and the seven VIX-family series:
  - `test_own_iv_follows_the_subject`: QQQ reads VXN, IWM reads RVX and SPY reads VIX (equal to `iv_h22`). The variance column equals the formula at rel 1e-12.
  - `test_a_subject_without_a_matched_index_gets_nulls`: subject `TEST` gives `iv_own_h22` and `iv_var_own_h22` all null, with no exception.
  - `test_iv_h66_is_vix3m_scaled_to_66_sessions`.
  - `test_a_gap_in_vxn_stays_null`: drop one VXN row; that session's `iv_own_h22` is null and its neighbours are not.
  - `test_existing_columns_do_not_move`: build from the panel with the three new series, and from the same panel without them. Compare `table[list(FEATURE_COLUMNS[:-4])]` between the two builds with `assert_frame_equal(check_exact=True)`.
  - `test_a_reveal_style_panel_builds_with_null_matched_columns`: a panel holding only the `EXOGENOUS_READS` series, as the reveal assembles it, builds without an exception. For QQQ and IWM all four new columns are null. For SPY `iv_own_h22 == iv_h22`, and `iv_h66` is null.
  - `test_registered_forecasts_do_not_move`: run `evaluate` for `PHASE3_IV` at h=22 on a small synthetic panel with and without the three series, at a stride that keeps it under a few seconds. The `OriginResult` forecasts are identical. Before writing it, confirm that calling `evaluate` in-process appends nothing to the trial ledger; if it does, stop and ask Dhruv.
  - `test_the_new_columns_are_last_and_out_of_vocabulary`:
    - `FEATURE_COLUMNS[-4:] == MATCHED_IV_COLUMNS`;
    - no `MATCHED_IV_COLUMNS` entry is in `VOCABULARY`;
    - a proposal naming `iv_own_h22` raises `ProposalRefused`. Use the same entry point the vocabulary tests use for out-of-vocabulary names.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_matched_iv_features.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** the constants, the columns, the `_VIX_SERIES` change and the vocabulary exclusion.
- [ ] **Step 4: Run** `.venv/bin/python -m pytest tests/test_matched_iv_features.py tests/test_features_build.py tests/test_features_cli.py tests/test_agent_vocabulary.py tests/test_truncation_equivalence.py tests/test_reveal.py -q`. Expected: PASS. If `test_features_build` or `test_features_cli` pin the column count, update the pin to the new count and say so in the commit message.
- [ ] **Step 5: Commit** with pathspecs, then push.

### Task 3: The contestant `har_rv_iv_own` and its cohorts

**Files:**
- Modify: `src/volab/models/iv.py`. Extract the body of `HarRvIv.fit` into `_fit_matched(view, column, name) -> Forecaster`; `HarRvIv.fit` calls it.
- Modify: `src/volab/compare/cohorts.py`. Two new cohorts, added after `PHASE3_IV` and registered in `COHORTS`.
- Test: `tests/test_iv_own_model.py` (new). `tests/test_iv_model.py` must pass **unchanged**.

**Interfaces:**
- Consumes: `MATCHED_IV_COLUMNS` (Task 2).
- Produces, in `volab.models.iv`:
  - `OWN_DOMAIN = Domain(max_horizon=66, per_horizon=((1, "iv_var_h1"), (5, "iv_var_h5"), (22, "iv_var_own_h22"), (66, "iv_var_h66")))`.
    This is my call: at h=1 and h=5 there is no matched short-dated index, so it reuses VIX1D and VIX9D. That way it answers all four horizons.
  - `HarRvIvOwn`, a frozen dataclass: `name == "har_rv_iv_own"`, `fit_depends_on_horizon is True`, `domain is OWN_DOMAIN`.
  - A factory `har_rv_iv_own() -> HarRvIvOwn`.
- Produces, in `volab.compare.cohorts`:
  - `MATCHED_IV = Cohort("matched-iv", (*multistep_members(SHOOTOUT.models), har_rv_iv(), har_rv_iv_own()))`. It answers h in {1, 5, 22} and compares directly with `har_rv_iv`.
  - `MATCHED_IV_H66 = Cohort("matched-iv-h66", (*multistep_members(SHOOTOUT.models), har_rv_iv_own()))`. It answers h=66 only if every multistep member does; the builder confirms this with `Cohort.refusal(66)`.
  - The comment above them says they are exploratory and not part of the R130 registration.

- [ ] **Step 1: Write the failing tests** in `tests/test_iv_own_model.py`, mirroring `test_iv_model.py`:
  - the domain declares the column per horizon, as above, and `max_horizon == 66`;
  - the name and the target side;
  - `ModelSkip` when the column is null at the origin;
  - `ModelSkip` when too few training rows carry the column;
  - `conformance_suite` from `model_conformance` at h in (1, 5, 22, 66);
  - `test_the_cohorts_are_exploratory_and_leave_the_registered_ones_alone`:
    - `"matched-iv"` and `"matched-iv-h66"` are in `COHORTS`;
    - `har_levels` comes first in both (R87);
    - `MATCHED_IV.refusal(66)` is not None;
    - the `COHORTS` entries for `SHOOTOUT`, `MULTISTEP` and `PHASE3_IV` are the same objects as before.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_iv_own_model.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** the helper extraction, the class, the factory and the cohorts. The docstring states the h=1 and h=5 reuse, and that VXN and RVX index the Nasdaq-100 and Russell 2000, not the ETFs.
- [ ] **Step 4: Run** `.venv/bin/python -m pytest tests/test_iv_own_model.py tests/test_iv_model.py tests/test_preregistration_fence.py tests/test_agent_vocabulary.py -q`. Expected: PASS, with `test_iv_model.py` untouched.
- [ ] **Step 5: Commit** with pathspecs, then push.

### Task 4: Real data, byte identity, records

**Files:**
- Modify: the decisions log (`docs/superpowers/phase5-decisions.md`, or whichever file the leak sprint last appended to). Add one entry at the next free R number.
- Modify: the sprint board for this work. Create `docs/matched-iv-sprint-board.md` with stories A-1 to A-4 = Tasks 1 to 4.
- Scratch only, not committed: a snapshot and compare script in the scratchpad.

- [ ] **Step 1: Snapshot before.** Read the persisted `har_daily` and every target dataset for SPY, QQQ and IWM, plus curated `vix_family` for VIX, VIX9D, VIX1D and VVIX, at `end=dev_end` through `load_panel`. Save them as pickles in the scratchpad. `--source cboe_vix` re-fetches and re-curates the existing four series too, and a Cboe revision there would move `har_rv_iv`.
- [ ] **Step 2: Ingest.** Run `python -m volab.ingest fetch --source cboe_vix`, then the raw-build and curate subcommands that the CLI's epilog names, with `--source cboe_vix`. Expected: the VXN, RVX and VIX3M partitions are written, and their first `as_of` is in 2009 or earlier, so there is no coverage gap in the development window.
- [ ] **Step 3: Rebuild features:** `python -m volab.features build`.
- [ ] **Step 4: Compare.** The existing four curated VIX-family series, and for each symbol the existing `har_daily` columns and every target table, equal the snapshot (`assert_frame_equal(check_exact=True)`). **On any difference, stop and ask Dhruv.** Do not record it and go on. The four new columns are non-null on at least 99% of sessions from 2016 on, except `iv_own_h22` for SPY, which equals `iv_h22` exactly. Record the counts.
- [ ] **Step 5: Run** the leak checks on real data: `tests/test_curate_truncation.py`, `tests/test_load_truncation.py`, `tests/test_vintage_rules.py` and `tests/test_model_input_truncation.py`. Expected: PASS with the new series covered. Record the added seconds on the board.
- [ ] **Step 6: Run** `python -m volab.reveal check`. Expected: the same gates pass as before, and it prints `this attempt plans 38 sealed looks`.
- [ ] **Step 7: Run the whole suite once**, in the background, then wait for CI on the pushed head. Expected: green.
- [ ] **Step 8: Write the decisions entry.** It covers:
  - option (ii) and its three consequences;
  - the h=1 and h=5 reuse in `har_rv_iv_own`;
  - VXN and RVX are index proxies, not ETF-exact;
  - no evaluation was run.
  Then update the board, commit with pathspecs and push.
- [ ] **Step 9: Stop.** Open a PR, and ask Dhruv whether to merge it and, separately, whether to run the `matched-iv` cohorts. Each run adds counted trials.
