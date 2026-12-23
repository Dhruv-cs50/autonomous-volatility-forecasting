# B1: Option-Implied Variance Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Compute each ETF's own model-free implied variance (MFIV) at h = 1, 5, 22 and 66 from
the option-chain mirror. Store the results as exogenous series that stay out of git. Expose them as
feature columns, and add one exploratory contestant, `har_rv_mfiv`.

**Architecture:**
- A pure derivation module computes one MFIV per `(symbol, date, horizon)` from that date's
  chain.
- A CLI step reads the mirror's yearly Parquet files with DuckDB and archives one CSV payload per
  series under a **gitignored** `data/vendor_payloads/option_mfiv/`.
- From there the series follow A's Cboe-style path: `build_raw`, then curate, then
  `load_curated_panel`, then `build_features`.

**Tech Stack:** Python, pandas, DuckDB, the existing volab store, pytest. Run everything with
`.venv/bin/python`.

**Spec:** `docs/superpowers/specs/2026-12-15-option-implied-variance-b1-design.md` (approved
2026-12-15).
Builds on A: `docs/superpowers/plans/2026-12-05-matched-implied-vol-indices.md`, on branch
`agent/matched-iv`. Names below that come from A (`MATCHED_IV_SERIES`, `MATCHED_IV_READS`,
`MATCHED_IV_COLUMNS`, `OWN_DOMAIN`, the `matched-iv` cohorts) refer to A **as it lands**. Read A's
merged code first and follow it where it differs from A's plan.

## Changes after B1-1 (Dhruv, 2026-12-17; R270)

These supersede the tasks below wherever they differ.
- `B1_HORIZONS = (5, 22, 66)`: h=1 is dropped.
- `MIN_STRIKES = 10`.
- **The DuckDB read lives in `tools/option_mirror.py`, not in `src/volab/ingest/option_mfiv.py`.**
  - Task 3's `derive` becomes a `derive` subcommand there. It writes the CSV payloads to
    `data/vendor_payloads/option_mfiv/` through `archive_payload`.
  - `option_mfiv.py` stays pure, and keeps `parse_mfiv`.
  - `tests/test_import_discipline.py` exempts that one probe, for `imports duckdb` only.
- **The chains end on 2025-12-12 (SPY) and 2025-12-15 (QQQ, IWM).** Every series is null after its
  chain's last date.

## Global Constraints

- **Start only after A (F2) is merged to `main`.** Work on a new branch from `main`.
- **Seal rules:** never set `allow_holdout`, never read `VOLAB_HOLDOUT_UNLOCK`, never add
  `@pytest.mark.holdout`, and do not extend the ratchet's `ALLOWED`. Every read stops at or before
  `dev_end` (2025-12-31). The chains end on that date.
- **Exploratory only.** Every result is labelled exploratory. B makes no confirmatory claim.
- **Nothing derived from the mirror is committed:** no chain file, no derived CSV, no Parquet. The
  only committed artefact about the mirror is its manifest.
- **The mirror is untrusted data:**
  - clone it into its own new directory outside the repository;
  - read only `*.parquet`, and only through DuckDB;
  - execute nothing from it, and never run an interpreter with the mirror as its working
    directory.
- **Leave unchanged:** every registered column, model, cohort and setting; `VIX_SERIES`,
  `EXOGENOUS_READS` and `IV_SERIES`; A's columns and cohorts. `python -m volab.reveal check` keeps
  passing, and `expected_looks(settings)` stays 38.
- **No evaluation run** (`python -m volab.compare run`, walk-forward CLI, agent sprint) without
  Dhruv's explicit OK.
- **One implementer at a time.**
  - Commit each task with explicit pathspecs (`git add -N` for new files first).
  - Messages end `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
  - Push after each task.
- **8 GB machine:**
  - DuckDB reads one symbol-year at a time and selects only the columns used.
  - Run only the test files a task names, until Task 5.
  - New test files use synthetic data only.

## Review Focus

1. **Crossed, zero or missing quotes** (`bid > ask`, `ask == 0`, null bid). The strike is skipped,
   σ² is never negative, and a non-positive result is null (Task 2).
2. **A date with no bracketing pair of expiries, or too few strikes.** The value is null. It is
   never filled forward and never replaced by a later expiry (Tasks 2 and 3).
3. **Derived payloads reaching git.** The ignore rule holds, and a guard test fails if any path
   under `data/vendor_payloads/option_mfiv/` is tracked (Task 3).
4. **Leaking across dates.** Changing date `d+1`'s chain leaves date `d`'s value unchanged. The
   rate used for `d` has `as_of ≤ d` (Task 3).
5. **A horizon dropped after B1-1.** `har_rv_mfiv` refuses that horizon rather than falling back to
   a Cboe index. The registered and A columns are byte-identical with or without the new series
   (Tasks 4 and 5).

---

### Task 1: Clone the mirror, write the manifest, measure the data (B1-1, a hard stop)

**Files:**
- Create: `tools/option_mirror.py`. Two subcommands:
  - `manifest --mirror PATH` writes `docs/option-mirror-manifest.json`;
  - `look --mirror PATH` prints the coverage report.
- Create: `docs/option-mirror-manifest.json`, committed.
- Test: `tests/test_option_mirror_tool.py`, on a synthetic two-file mirror in `tmp_path`.

**Interfaces:**
- Produces:
  - `MIRROR_URL = "https://github.com/anahatsingh-ui/options-dataset-hist"`.
  - `manifest(mirror: Path) -> dict`, with keys `url`, `commit`, `fetched_at` and
    `files: {relpath: sha256}`. It covers `*.parquet` files only.
  - `coverage(mirror: Path, symbol: str, year: int, horizons: tuple[int, ...]) -> dict`. Its keys:
    - `days`;
    - `median_expiries`;
    - `median_usable_strikes` (OTM strikes with nonzero bid, near expiry);
    - `bracketed_share` per horizon (the share of days with an expiry ≤ T and another > T,
      both at least 1 calendar day out).

- [ ] **Step 1: Tell Dhruv** the clone's size (about 1.4 GB) and destination, then clone:
  `git clone --depth 1 <MIRROR_URL> <dir>`, where `<dir>` is new, empty and outside the repo.
  Record the commit with `git -C <dir> rev-parse HEAD`.
- [ ] **Step 2: Write the failing tests:**
  - `test_manifest_hashes_every_parquet_file_and_nothing_else`;
  - `test_coverage_counts_a_bracketed_day`: a synthetic chain with expiries at 3 and 10 calendar
    days. h=5 is bracketed and h=1 is not.
- [ ] **Step 3: Run them.** Expected: FAIL (module missing).
- [ ] **Step 4: Implement** `tools/option_mirror.py`. `tests/test_import_discipline.py` and
  `tests/test_daily_trigger.py` scan `tools/*.py`, so run both.
- [ ] **Step 5: Run** the new tests plus those two files. Expected: PASS.
- [ ] **Step 6: Generate the manifest** from the real clone, and run `look` for SPY, QQQ and IWM
  over 2016–2025. Save the printed table to the scratchpad.
- [ ] **Step 7: Commit** the tool, its test and the manifest. Push.
- [ ] **Step 8: STOP.** Report the coverage table to Dhruv. He decides:
  - h=1: keep it, keep it for some symbols, or drop it;
  - the minimum usable-strike count.
  Record both decisions in the design doc's "Decided" list before Task 2.
  `B1_HORIZONS: tuple[int, ...]` below is whatever he keeps.

### Task 2: The MFIV calculation, tested on synthetic chains

**Files:**
- Create: `src/volab/ingest/option_mfiv.py` (pure functions; no I/O).
- Test: `tests/test_option_mfiv.py`.

**Interfaces:**
- Consumes: a chain frame with columns `expiration: date`, `strike: float`, `type: {"call","put"}`,
  `bid: float` and `ask: float`, for one symbol and one date.
- Produces:
  - `MIN_STRIKES: int`, set to Dhruv's Task 1 decision.
  - `year_fraction(start: datetime, end: datetime) -> float`. Calendar minutes divided by 525,600,
    as in the VIX method. Both arguments are 16:00 America/New_York.
  - `forward_and_k0(calls: DataFrame, puts: DataFrame, tau: float, rate: float) -> tuple[float, float]`.
  - `expiry_variance(chain_one_expiry: DataFrame, tau: float, rate: float) -> float | None`.
    It returns the annualised σ², or `None` if fewer than `MIN_STRIKES` usable strikes, or if
    σ² ≤ 0.
  - `mfiv(chain: DataFrame, asof: datetime, target: datetime, rate: float) -> float | None`.
    It is the annualised σ² at `target`, interpolated in total variance between the bracketing
    expiries, or `None` if no pair brackets.
  - `to_vix_points(sigma2: float) -> float`, equal to `100 * sqrt(sigma2)`. Series are stored in VIX
    units, so A's `(x/100)**2 * h/SESSIONS_PER_YEAR` scaling applies unchanged.

**The algorithm,** which the signatures do not determine:
- mid = (bid + ask) / 2;
- `F = K* + e^{rτ}(C(K*) − P(K*))`, at the strike `K*` minimising |C − P|;
- `K0` is the largest strike ≤ F;
- OTM puts below `K0` and OTM calls above `K0` are walked outward. Skip a strike whose bid is 0;
  stop after two consecutive zero bids. At `K0`, Q is the average of the put mid and the call mid;
- σ² = (2/τ) Σ (ΔK/K²) e^{rτ} Q(K) − (1/τ)(F/K0 − 1)², where ΔK is half the distance between
  the neighbouring strikes, or the one-sided distance at the ends;
- interpolation: w = (τ₂ − τ)/(τ₂ − τ₁), and σ²(τ) = [w·τ₁σ₁² + (1 − w)·τ₂σ₂²] / τ.

- [ ] **Step 1: Write the failing tests:**
  - `test_flat_vol_chain_recovers_sigma_squared`: Black-Scholes call and put prices at σ = 0.20,
    r = 0.03, F = 100, strikes 50 to 200 step 1, τ = 30/365, with bid = ask = the model price.
    `expiry_variance` equals 0.04 to within a relative 2%.
  - `test_forward_comes_from_put_call_parity`: on the same chain, `forward_and_k0` returns
    F = 100 ± 0.01 and K0 = 100.
  - `test_two_consecutive_zero_bids_stop_the_walk`: zero the bids at strikes 60 and 59. Strikes
    below 59 do not contribute: σ² equals the value computed with strikes below 61 deleted.
  - `test_crossed_or_zero_ask_quotes_are_skipped`: a strike with bid > ask is excluded, and the
    result is unchanged versus deleting it.
  - `test_too_few_strikes_gives_none`.
  - `test_no_bracketing_pair_gives_none`: only expiries beyond the target.
  - `test_interpolation_hits_the_known_total_variance`: two expiries with flat σ = 0.20 and
    σ = 0.30 give the formula's value at rel 1e-9.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_option_mfiv.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** the module.
- [ ] **Step 4: Run** the tests, plus `ruff check .`, `ruff format --check .` and `mypy src`.
  Expected: PASS.
- [ ] **Step 5: Commit and push.**

### Task 3: Derive the series, keep them out of git, and send them through ingest

**Files:**
- Modify: `.gitignore`. Add `data/vendor_payloads/option_mfiv/` **after** the
  `!data/vendor_payloads/**` line, with a comment naming the design. A later rule wins.
- Modify: `src/volab/ingest/option_mfiv.py`.
  - `derive(mirror: Path, symbol: str, horizons: tuple[int, ...], rates: pd.Series, sessions: Sequence[date]) -> dict[int, pd.Series]`
    is DuckDB-backed, one year at a time. `sessions` are XNYS sessions from 2016-07-01, the
    exogenous warm-up date, to `dev_end`. Earlier chain years are never read.
  - `parse_mfiv(body: bytes, *, symbol: str) -> pd.DataFrame` returns raw rows in the same schema
    `parse_vix` produces, with `close` = the value and `as_of` = the date. If the raw schema
    rejects null `open`/`high`/`low`, write the value in all four and say so in the docstring.
- Modify: `src/volab/ingest/__init__.py` (`SOURCES`, `_parse` dispatch) and
  `src/volab/ingest/__main__.py` (`EXOGENOUS_SOURCE`, plus a `derive-mfiv --mirror PATH`
  subcommand that archives through `archive_payload(source="option_mfiv", ...)`).
  `fetch_source` refuses `option_mfiv`: it has no URL.
- Modify: `config/base.yaml`. `exogenous` gains `DTB3` and the MFIV series names, e.g.
  `MFIV_SPY_5`, as `validate_segment` allows; confirm its pattern.
  `EXOGENOUS_SOURCE["DTB3"] = "fred"`.
- Modify: `src/volab/features/build.py`. Add `MFIV_SERIES: dict[tuple[str, int], str]` keyed by
  `(subject, horizon)` for `B1_HORIZONS`, and add its values to `EXOGENOUS_SERIES`.
- Modify: `src/volab/panel.py`. Add `MFIV_READS` and `RATE_READS`, read by `load_curated_panel`
  only, never by the reveal.
- Modify: the exogenous literals that A's Task 1 lists (`tests/conftest.py`, `tests/carved.py`) and
  the three leak tests' series maps. Follow A's diff.
- Test: `tests/test_option_mfiv_ingest.py`.

**Interfaces:**
- Consumes: Task 2's functions, and A's `MATCHED_IV_READS` pattern.
- Produces: `MFIV_SERIES`, `MFIV_READS` and `RATE_READS`, plus the curated `vix_family` (or a sibling
  dataset, if A's curate cannot take it) rows per MFIV series.

- [ ] **Step 1: Write the failing tests:**
  - `test_derived_payloads_are_ignored_and_untracked`:
    - `git check-ignore -q data/vendor_payloads/option_mfiv/X/y.csv.gz` exits 0;
    - `git ls-files data/vendor_payloads/option_mfiv` is empty.
  - `test_date_d_is_unchanged_when_date_d_plus_1_changes`: a synthetic mirror of two dates. Changing
    every quote on `d+1` leaves `derive(...)[h][d]` equal.
  - `test_the_rate_for_d_has_as_of_at_or_before_d`: a `DTB3` series whose value on `d` has
    `as_of = d+1` is not used for `d`; the previous value is.
  - `test_a_missing_or_unbracketed_day_is_null_not_filled`.
  - `test_parse_mfiv_round_trips_the_archived_csv`.
  - `test_the_registered_reads_are_unchanged`: A's pin is extended. No MFIV or `DTB3` name appears
    in `reveal.plan(settings)` or in `canary_keys`, and `expected_looks == 38`.
  - `test_fetch_refuses_the_derived_source`.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement** the files above.
- [ ] **Step 4: Run** the new file, plus `tests/test_truncation_equivalence.py`,
  `tests/test_features_build.py`, `tests/test_reveal.py`, `tests/test_preregistration_fence.py`,
  `tests/test_ingest*.py` and the gates. Expected: PASS.
- [ ] **Step 5: Commit and push.** Check `git status` first: no file under
  `data/vendor_payloads/option_mfiv/` may appear.

### Task 4: Feature columns and the contestant

**Files:**
- Modify: `src/volab/features/build.py`. Add `MFIV_COLUMNS`: for each h in `B1_HORIZONS`, a
  `mfiv_own_h{h}` in VIX points, and a `mfiv_var_own_h{h} = (x/100)**2 * h/SESSIONS_PER_YEAR`.
  Append them after A's columns, through `_exogenous_column`, so gaps stay null.
- Modify: `src/volab/features/__main__.py`, so `_VIX_SERIES` includes the MFIV series.
- Modify: `src/volab/agent/vocabulary.py` and `tests/test_agent_vocabulary.py`, to exclude
  `MFIV_COLUMNS`. `_PINNED_VOCABULARY` stays unchanged.
- Modify: `src/volab/models/iv.py`. Add `MFIV_DOMAIN`, `HarRvMfiv` and `har_rv_mfiv()`, reusing A's
  `_fit_matched`.
- Modify: `src/volab/compare/cohorts.py`. Add `B1_MFIV = Cohort("b1-mfiv", (*multistep_members(SHOOTOUT.models), har_rv_iv_own(), har_rv_mfiv()))`,
  commented as exploratory. (Changed by R273: this was two cohorts, one of them with `har_rv_iv()`,
  which duplicates `har_rv_iv_own()` at h=5 and, for SPY, at h=22.)
- Test: `tests/test_mfiv_features_and_model.py`.

**Interfaces:**
- Produces:
  - `MFIV_DOMAIN = Domain(max_horizon=max(B1_HORIZONS), per_horizon=tuple((h, f"mfiv_var_own_h{h}") for h in B1_HORIZONS))`.
  - `HarRvMfiv.name == "har_rv_mfiv"`.

- [ ] **Step 1: Write the failing tests:**
  - `test_mfiv_columns_follow_the_subject_and_scale`;
  - `test_a_gap_stays_null`;
  - `test_existing_and_A_columns_do_not_move`: with versus without the MFIV series,
    `assert_frame_equal(check_exact=True)` on every pre-existing column;
  - `test_the_new_columns_are_last_and_out_of_vocabulary`;
  - `test_har_rv_mfiv_refuses_a_horizon_it_has_no_column_for`: for an h not in `B1_HORIZONS`, the
    domain or cohort refuses, and no Cboe column is ever read. Confirm how `Domain` treats an h
    absent from `per_horizon`. If it falls back, set `max_horizon`/membership so it refuses instead;
  - `ModelSkip` at a null origin, and on too few training rows;
  - `conformance_suite` at each h in `B1_HORIZONS`;
  - `test_the_b1_cohort_is_exploratory_and_leaves_the_others_alone`: the `SHOOTOUT`, `MULTISTEP`,
    `PHASE3_IV` and A cohort objects are unchanged.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the new file, plus `tests/test_iv_model.py`, A's `tests/test_iv_own_model.py`,
  `tests/test_agent_vocabulary.py`, `tests/test_preregistration_fence.py` and the gates. Expected:
  PASS, with `test_iv_model.py` and A's test file untouched.
- [ ] **Step 5: Commit and push.**

### Task 5: Real data, byte identity, records, stop

**Files:**
- Modify: the decisions log A's Task 4 used. Add one entry at the next free R number.
- Modify: `docs/finish-sprint-board.md` (F4 rows).
- Scratch only, not committed: the snapshot and compare script.

- [ ] **Step 1: Snapshot before,** as in A's Task 4 Step 1. Include A's curated series and columns.
- [ ] **Step 2: Ingest `DTB3`** (`fetch --source fred`, then build-raw and curate). Then run
  `derive-mfiv --mirror <clone>`, build-raw and curate for `option_mfiv`. Check that
  `git status` shows no derived file.
- [ ] **Step 3: Rebuild features:** `python -m volab.features build`.
- [ ] **Step 4: Compare** with the snapshot, using `check_exact=True`. **On any difference, stop and
  ask Dhruv.**
- [ ] **Step 5: Run** the real-data leak checks (curate, load, vintage and model-input truncation)
  with the new series covered, and `python -m volab.reveal check`, which should still plan 38
  looks.
- [ ] **Step 6: Run the whole suite once** in the background, then CI.
- [ ] **Step 7: Write the decisions entry.** It covers:
  - the method;
  - the h=1 decision with B1-1's numbers;
  - the null-over-fallback rule;
  - the 2x weekend-scaling limitation at h=1;
  - the American-exercise bias;
  - the mirror's provenance;
  - that no evaluation was run.
  Update the board, commit and push.
- [ ] **Step 8: Stop.** Open a PR. Ask Dhruv whether to merge and, separately, whether to run the
  `b1-mfiv` cohort.
