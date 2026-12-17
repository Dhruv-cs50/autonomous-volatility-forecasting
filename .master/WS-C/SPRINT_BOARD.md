# WS-C Sprint 1: B1 tasks 1-2 (option mirror + MFIV maths) | Status: Sprint 1 done; tasks 3-5 wait for A to merge

Branch `agent/ws-c-mfiv`, worktree `vol-lab-phase5/.claude/worktrees/ws-c-mfiv`, base `20d4055`.
Board ids F4-01..F4-05 (plan tasks 1-5). Tasks 3-5 not started: they wait for A to merge to `main`.

| ID | Story | Owner | Est. | Depends on | Status |
|----|-------|-------|------|------------|--------|
| WS-C-S1 | Survey the mirror without downloading; ask for download approval | Manager | 30m | none | Done (340c1ae); Dhruv approved option B |
| WS-C-S2 | `option_mfiv.py` pure VIX-method functions, test-first | Engineer | 1h | none | Done (0f81eb9; helpers 63b25db) |
| WS-C-S3 | Clone mirror, `tools/option_mirror.py`, manifest, coverage report, h=1 stop | Engineer | 1h | S1 approval | Done (b270c46 manifest+coverage, 73ae8df tool, docs commit); Dhruv decided h=1 dropped, MIN_STRIKES=10, tool-only exemption (R270) |
| WS-C-S4 | Explain SPY 2017 h=22 dip at m=10 | Manager | 30m | S3 | Done: Wednesday weeklies newly listed with 10-11 strikes; recorded in R270 |

## Checklist
- [x] Download approval relayed from Dhruv ("B: 2016-2025 only")
- [x] S2 tests red then green; ruff check/format clean, mypy clean
- [x] Full suite run twice: run 2 = 3118 passed, 82 env failures (no data/ in worktree), 1 ratchet failure from the uncommitted tool
- [x] h=1 + MIN_STRIKES + ratchet decisions from Dhruv, recorded in design, plan, R270

## Risks and blockers
- Mirror is untrusted data: read only `*.parquet` via DuckDB, nothing executed, clone outside repo.
- `tests/test_import_discipline.py` bans duckdb/pyarrow/read_parquet in `src/volab/**` (except store.py) and in `tools/*.py`. Resolved by R270: one exemption for `tools/option_mirror.py` (`imports duckdb` only); task 3's `derive` moves into that tool.
- Chains end 2025-12-12 (SPY) / 2025-12-15 (QQQ, IWM), not `dev_end` 2025-12-31: the last ~11-13 sessions of every MFIV series will be null.
- Mirror clone: `/Users/dhruvshah/dev/vendor-mirrors/options-dataset-hist`, sparse, 30 files, outside every repo.

## Next
- Tasks 3-5 (plan F4-03..05) after the master says A merged: merge `origin/main` first, then derive in `tools/option_mirror.py`, `parse_mfiv`, ingest, features, `har_rv_mfiv` for h = 5, 22, 66.
