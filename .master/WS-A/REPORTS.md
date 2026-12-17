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

