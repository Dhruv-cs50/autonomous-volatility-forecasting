# WS-A reports (append-only)

## REPORT WS-A | PROGRESS | sprint 1 | WS-A-S0 done (2026-12-17)

Done: WS-A-S0. `git merge --no-ff origin/main` (22e2b67) into agent/matched-iv, merge commit 1504eeb. No conflicts (`git merge-tree` clean beforehand).
Evidence: whole suite at 1504eeb in a clean detached worktree with a dev-window store: `.venv/bin/python -m pytest -q` -> `3187 passed in 958.35s (0:15:58)`. `data/holdout_access.jsonl` unchanged (`git diff --quiet`).
Files changed: merge only, plus `.master/WS-A/{SPRINT_BOARD,REPORTS}.md`.
Interface changes: none.
Assumptions made:
- The worktree had no `.venv` and an empty store (`data/raw`, `curated`, `features` hold only `.gitkeep`). Created `.venv` with `uv sync --locked`. A first suite run on the empty store gave 78 failures, every one `DatasetNotFound` / "curated holds no ..." in the real-data tests (they fail, not skip, by design).
- Store: APFS-cloned (`cp -c`, no extra disk) the master checkout's store (`vol-lab-phase5/data/{raw,curated,features}`) into this worktree's gitignored `data/`, **only partitions with `date=` <= dev_end 2025-12-31**: 78,716 files kept, 7,598 post-dev_end files not copied, so no sealed holdout file exists in this worktree. This is also the store Task 4 will ingest into, isolated from every other session.
- Count 3187 vs the brief's ~3,196: the brief's figure was approximate; nothing skipped or failed.
- Process note: my first suite run shared the working tree I was editing; killed and rerun in a clean detached worktree at 1504eeb (scratchpad), so the result above is the merge commit alone.
Plan vs main: plan assumptions re-checked after the merge and still hold: `VIX_SERIES`, `EXOGENOUS_READS`, `expected_looks` (plan formula), `memoized_reads` keyed on series, `_PINNED_VOCABULARY`. One addition the plan missed: `tests/test_config.py::test_repo_default_exogenous` pins the exogenous list and needs the three names (done in S1).
Blockers or decisions needed from master: none now. Task 4's Cboe fetch will need Dhruv's yes (will ask in chat when S3 is done).
Next: WS-A-S1 (plan task 1).

## REPORT WS-A | PROGRESS | sprint 1 | WS-A-S1 done (2026-12-17)

Done: WS-A-S1 = plan task 1, commit 2d5758f.
Evidence:
- RED: `tests/test_matched_iv_series.py` at 1504eeb -> `ImportError: cannot import name 'MATCHED_IV_SERIES'`.
- GREEN: `pytest tests/test_matched_iv_series.py tests/test_truncation_equivalence.py tests/test_features_build.py tests/test_reveal.py tests/test_preregistration_fence.py tests/test_config.py tests/test_ingest_cli.py` -> `343 passed in 55.71s`.
- Wider loader users (agent_discipline, conftest_policy, curate, daily_forecast, evaluators, evaluators_cli, import_discipline, point_in_time, real_panel, reveal_cli) -> `889 passed`.
- Real-data `test_curate_truncation.py` + `test_load_truncation.py` -> 8 failed, 5 skipped, every one "curated/raw holds no VXN/RVX/VIX3M" (expected until Task 4; no mapping error).
- `ruff check`, `ruff format --check`, `mypy src` clean on S1 files.
Tests (new): test_parse_vix_reads_a_five_column_vxn_body, test_every_matched_series_is_configured_and_has_a_cboe_source, test_the_registered_reads_are_unchanged (VIX_SERIES pin, plan/canary disjoint, expected_looks == 38), test_a_store_without_the_matched_series_loads_with_them_null, test_load_curated_panel_reads_the_matched_series.
Added time: new file 0.2 s of calls plus 17 s for the carved-store template, which is built once per process and already paid by test_reveal in the suite.
Files changed: config/base.yaml, src/volab/{features/build.py, ingest/__main__.py, panel.py}, tests/{carved.py, conftest.py, test_config.py, test_ingest_cli.py, test_curate_truncation.py, test_load_truncation.py, test_truncation_equivalence.py, test_matched_iv_series.py}.
Interface changes: new `OWN_IV_SERIES`, `IV_H66_SERIES`, `MATCHED_IV_SERIES` (features.build); `EXOGENOUS_SERIES` gains them; new `MATCHED_IV_READS` (panel); `load_curated_panel` also reads it. Config exogenous gains VXN, RVX, VIX3M.
Assumptions made: plan's file list missed `tests/test_config.py` and `tests/test_ingest_cli.py` (both pin the exogenous list / fetch plan by design); updated them. `memoized_reads` is keyed on `(dataset, tuple(series), column, end)`, so the second vix_family read is distinct.
Risk: the whole suite is red on the real-data leak tests from this commit until Task 4 ingests the series (plan-accepted).
Next: WS-A-S2.

## REPORT WS-A | PROGRESS | sprint 1 | WS-A-S2 done (2026-12-17)

Done: WS-A-S2 = plan task 2, commit 8b6a967.
Evidence:
- RED: `pytest tests/test_matched_iv_features.py` -> `ImportError: cannot import name 'MATCHED_IV_COLUMNS'`.
- GREEN: plan step-4 set (`test_matched_iv_features, test_features_build, test_features_cli, test_agent_vocabulary, test_truncation_equivalence, test_reveal`) -> 272 passed, 1 failed: `test_the_span_fix_did_not_move_the_persisted_feature_table` (KeyError: persisted har_daily lacks the four new columns; Task 4 rebuild fixes it).
- Wider feature consumers (agent_rehearsal, curate, evaluators_cli, harx, point_in_time, store_guard, store_write, walkforward, daily_forecast, model_input_truncation, recalibrated, compare, iv_model) -> 785 passed, 2 failed: `test_walkforward::test_the_per_origin_rows_are_byte_identical_to_the_persisted_table` (same KeyError, Task 4), and `test_iv_model::test_a_view_without_the_matched_column_is_a_value_error_not_a_data_problem` -> fixed, see below; `test_iv_model.py` + new file -> 30 passed, test_iv_model.py unchanged.
- ruff check, ruff format --check, mypy src clean. New file: 13 tests, 2.8 s.
Tests (new): test_own_iv_follows_the_subject[QQQ-VXN, IWM-RVX, SPY-VIX], test_a_subject_without_a_matched_index_gets_nulls, test_iv_h66_is_vix3m_scaled_to_66_sessions, test_a_gap_in_vxn_stays_null, test_existing_columns_do_not_move[SPY, QQQ, IWM, TEST], test_a_reveal_style_panel_builds_with_null_matched_columns, test_registered_forecasts_do_not_move (PHASE3_IV, h=22, NaN-safe frame compare, check_exact), test_the_new_columns_are_last_and_out_of_vocabulary.
Files changed: src/volab/features/{build.py, __main__.py}, src/volab/agent/vocabulary.py, src/volab/models/iv.py, tests/{test_agent_vocabulary.py, test_features_build.py (SPEC_COLUMNS +4), test_matched_iv_features.py}.
Interface changes: `MATCHED_IV_COLUMNS`; `FEATURE_COLUMNS`/`COLUMNS` gain 4 trailing columns; `VOCABULARY` value unchanged.
Finding (not in plan): the plan's name `iv_var_h66` matches `HarRvIv`'s `f"iv_var_h{h}"` convention, so its h=66 wiring guard stopped firing (it would have read VIX3M if ever asked at h=66). No forecast moved (its domain refuses 66), but the guard is restored: `HarRvIv.fit` now also checks the horizon against its declared DOMAIN, with the same message.
Assumptions made: `evaluate` appends nothing to the trial ledger (only `append_trials` writes; not called), so the in-process PHASE3_IV test adds no counted trial.
Next: WS-A-S3.

## REPORT WS-A | BLOCKED | sprint 1 | WS-A-S3 done; S4 waits on Dhruv's yes to the fetch (2026-12-17)

Done: WS-A-S3 = plan task 3, commit 19e0a1b.
Evidence:
- RED: `pytest tests/test_iv_own_model.py` -> `ImportError: cannot import name 'MATCHED_IV'`.
- GREEN: `test_iv_own_model, test_iv_model (unchanged), test_preregistration_fence (unchanged), test_agent_vocabulary, test_candidate_cli, test_evaluators_cli, test_model_interface, test_reveal, test_reveal_cli, test_matched_iv_features, test_leaderboard` -> `517 passed`; `test_compare.py` -> `209 passed`. ruff check/format, mypy src clean. New file: 9 tests, ~5 s (conformance 3 s).
Tests (new): test_it_declares_the_own_column_at_each_horizon_and_answers_h66, test_it_is_named_and_fits_the_target_side, test_it_skips_an_origin_whose_own_column_is_null, test_it_skips_when_too_few_training_rows_carry_the_own_column, test_the_full_conformance_suite_passes (h=1, 5, 22, 66), test_the_cohorts_are_exploratory_and_leave_the_registered_ones_alone, test_for_spy_it_forecasts_exactly_what_har_rv_iv_does[1, 5, 22].
Files changed: src/volab/models/iv.py, src/volab/compare/cohorts.py, tests/test_iv_own_model.py, tests/test_compare.py.
Interface changes: `_fit_matched` (private helper), `OWN_DOMAIN`, `HarRvIvOwn`, `har_rv_iv_own()`; `MATCHED_IV` ("matched-iv"), `MATCHED_IV_H66` ("matched-iv-h66") registered in `COHORTS`; `answering(h)` now also names them.
Assumptions made:
- The shared conformance toy (seven months) scores no origin at h=66, so the h=66 probe stretches the same synthetic panel to seventeen months via `mock.patch.object(test_truncation_equivalence, "SYNTHETIC_FIRST", ...)`, the precedent `test_daily_forecast` set.
- `tests/test_compare.py` pins the exact `COHORTS` dict and `answering()` tuples (plan did not list it): updated. Its `_contenders` helper named at most seven contestants (`zip("abcdefg", strict=False)`); now eight letters. Later letters draw after earlier ones, so existing callers' columns are unchanged (test_compare 209 green).
Blockers or decisions needed: WS-A-S4 needs Dhruv's explicit yes to the Cboe fetch (asked in my chat). What would run: `python -m volab.ingest fetch --source cboe_vix` from cdn.cboe.com, which downloads only VXN, RVX, VIX3M full-history CSVs (VIX/VIX9D/VIX1D/VVIX already hold a December-2026 monthly slot in the committed archive, so they are skipped before any download), roughly 0.2 MB each. Then build-raw and curate with --source cboe_vix, features build, all in this worktree's own store.
Next: S4 Step 1 snapshot (no network) now; the rest on Dhruv's yes.

## REPORT WS-A | PROGRESS | sprint 1 | WS-A-S4 done (2026-12-17)

Done: WS-A-S4 = plan task 4. Commits 7e43a44 (archived payloads), cc2788f (R250 + docs/matched-iv-sprint-board.md).
Evidence:
- Fetch, approved by Dhruv in chat 2026-12-17: `python -m volab.ingest fetch --source cboe_vix` -> VIX/VIX9D/VIX1D/VVIX "nothing new"; VXN, RVX, VIX3M archived (~50 KB gz each; from 2009-09-14/16/18). `build-raw --source cboe_vix`, `curate --source cboe_vix` (VXN 2389, RVX 2384, VIX3M 2389 partitions to 2025-12-31), `python -m volab.features build` (57 s).
- Byte identity: snapshot at dev_end before the fetch, compare after the rebuild, `assert_frame_equal(check_exact=True)`: 19 tables (existing har_daily columns x3, targets h1/h5/h22/h66 x3, curated VIX/VIX9D/VIX1D/VVIX) -> 0 differences; har_daily's extra columns are exactly MATCHED_IV_COLUMNS.
- Coverage from 2016: SPY and QQQ 2312/2312 on all four; IWM iv_own_h22 2307/2312 (5 RVX gap sessions, null), iv_h66 2312/2312. SPY iv_own_h22 == iv_h22 on every row.
- Real-data leak checks: test_curate_truncation, test_load_truncation, test_vintage_rules, test_model_input_truncation, plus the two persisted-table byte tests (span fix, walkforward per-origin rows) -> 44 passed, 191 s; the new-series parametrizations add ~7.5 s.
- `python -m volab.reveal check`: rc 9, "a completed reveal record is already committed at HEAD ... seal: LIFTED", byte-identical to the same command at the pre-change merge commit 1504eeb.
- Whole suite at cc2788f: `3227 passed in 780.10s (0:13:00)`. Tree clean, data/holdout_access.jsonl unchanged.
Files changed: data/vendor_payloads/cboe_vix/{VXN,RVX,VIX3M}/ (6 new files), docs/superpowers/phase5-decisions.md (R250), docs/matched-iv-sprint-board.md (new).
Interface changes: none beyond S1-S3.
Assumptions made / adaptations:
- Plan step 6 expected `reveal check` to print "38 sealed looks"; written before PR #39's reveal. After it, check stops at gate 9. Same output before and after this work; 38 is pinned by test. Recorded in R250.
- R250 unused on every ref before commit (`git grep` over `git for-each-ref`).
- Plan step 7 "wait for CI on the pushed head": CI is the PR's; not polled.
Next: PR to main.

## REPORT WS-A | DONE | sprint 1 (2026-12-17)

Done: build A complete. PR https://github.com/Dhruv-cs50/autonomous-volatility-forecasting/pull/43 (agent/matched-iv -> main), open, NOT merged. Head 8c51161 at PR creation, plus this report commit.
Evidence: whole suite at cc2788f `3227 passed in 780.10s`; real-data byte identity 19 tables, 0 differences; real-data leak checks 44 passed; reveal check output unchanged; ruff/mypy clean. CI on #43 pending at creation (Auto-fix is on; not polled).
Files changed (whole build): config/base.yaml; src/volab/{features/build.py, features/__main__.py, ingest/__main__.py, panel.py, agent/vocabulary.py, models/iv.py, compare/cohorts.py}; tests/{carved, conftest, test_config, test_ingest_cli, test_curate_truncation, test_load_truncation, test_truncation_equivalence, test_features_build, test_agent_vocabulary, test_compare}.py; new tests/{test_matched_iv_series, test_matched_iv_features, test_iv_own_model}.py; data/vendor_payloads/cboe_vix/{VXN,RVX,VIX3M}/ (6 new files); docs/superpowers/phase5-decisions.md (R250); docs/matched-iv-sprint-board.md; .master/WS-A/.
Interface changes: see S1-S3 reports.
Blockers or decisions needed from master:
1. MERGE HAZARD (needs a decision before merge). `store._scan` has no `union_by_name` and `load_panel` does not prune on `end`. A store whose har_daily holds the old schema past dev_end (the master store: 209 reveal-written partitions per symbol) will raise `schema mismatch in glob` on every har_daily read once `features build` rewrites its dev partitions. Reproduced in a scratch store (dev dates only). CI is unaffected. Fix is outside my owned paths: `union_by_name` in store._scan, or rebuild holdout partitions. Write-up + repro in the shared notes folder: ws-a-har-daily-schema-hazard.md, ws-a-mixed-schema-repro.py. I did not touch store.py.
2. PR #43 conflicts with agent/finish (PR #41) only in docs/superpowers/phase5-decisions.md: both append at the end of the file, so keep both entries. I did not resolve it.
3. The champion's definition hash changes on merge (it hashes features/, models/, panel, config, cohorts), but no forecast moves.
4. For Dhruv: merge #43? Separately, run the matched-iv cohorts? (counted trials)
Next: idle until master/Dhruv answers. Scratch worktree removed; no background job running.

## REPORT WS-A | PROGRESS | post-PR | main merged into #43 (2026-12-17)

Done: Auto-fix reported a merge conflict after PR #41 landed on main (4351a0a). Merged origin/main by merge commit 18ce7c7. Only conflict: docs/superpowers/phase5-decisions.md, where both sides appended. Resolved by keeping both: main's R238-R240, then R250. No line of main's removed.
Evidence: tests for every file touched on both sides (curate/load/targets/model-input truncation, truncation_equivalence, scoring_accounting, no_date_literals, agent_sprintlog, the three matched-iv files) -> 149 passed in 255 s; ruff check/format clean. Whole suite not rerun after this merge (last whole run: 3227 passed at cc2788f).
Next: idle; the open decisions from the DONE report stand.

## Note WS-A | decisions received from master (2026-12-17)

Master relayed Dhruv's choices: (1) hazard -> "union_by_name, own PR (Recommended)", made by WS-D; WS-A does not touch store.py. (2) #43 -> "Yes, after the store fix (Recommended)"; 18ce7c7 accepted as is. (3) matched-iv -> "Run after #43 merges"; not run yet. On master's word that #43 merged: merge origin/main, send the exact evaluation commands to master first, then run in the dev-only store, commit ledger lines, open a separate "Record ..." PR.
State: agent/matched-iv even with origin/main (4351a0a). Idle.

## REPORT WS-A | BLOCKED | record-matched-iv (sent to master by message; logged here late, 2026-12-20)

Done: the first matched-iv run, at the cohort's default horizons, exited 2 at SPY h=1 after 12 s. VIX1D starts 2022-05-13, so iv_var_h1 lacks 250 training sessions before 2023-05-16. Nothing was counted (ledgers still 564/76); the second run never started.
Decision: Dhruv chose "h=22 and h=66 only" in the WS-A chat; master relayed the same choice.

## REPORT WS-A | DONE | record-matched-iv (2026-12-20)

Done: both approved runs, once each, on 6937ea9. PR https://github.com/Dhruv-cs50/autonomous-volatility-forecasting/pull/45 open, NOT merged. Decision R251.
Verdict: no measurable difference between own-index IV (VXN, RVX) and VIX for QQQ and IWM at h=22. SPY h=22 is an exact duplicate, so its confidence set refuses. h=66 inconclusive (n_eff about 17).
Evidence: ledgers 654/88, append-only; truncation equivalence at every origin; 48 repeated non-GARCH lines exact, 24 GARCH within 6e-06; 328 targeted tests passed. Whole suite not run locally.
Files changed: data/trials.jsonl, data/comparisons.jsonl, docs/superpowers/phase5-decisions.md, docs/matched-iv-sprint-board.md, .master/WS-A/.
Interface changes: none.
Limits: h=66 lines carry git_dirty true (the first run had appended to the tracked ledgers); split by year not checked.
Next: idle. Merging #45 is Dhruv's decision.

## REPORT WS-A | DONE | paper counts for #45 (2026-12-20)

Done: docs/paper.md and docs/paper/ledger_counts.py updated (7a10fbe) under master's one-off grant. The script ends with "all stated figures hold": 654 trials (414 before the holdout run by time, 150 in it, 90 after), 150 dirty (108 + 42), 88 comparisons, 702 trials across all ledgers.
Beyond the listed edits: paper section 2.6 ("no Phase 3 results") and the section 8 lead ("None of the following has results") were made false by R251, so both were reworded.
Correction: earlier number-uniqueness and quoted-total searches used git grep -E with \b, which matches nothing on this machine. Redone with -w: R251 is used only on this branch.
Next: idle. Merging #45 is Dhruv's decision.

