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

