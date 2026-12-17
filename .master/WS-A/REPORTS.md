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

