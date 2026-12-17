# WS-C Sprint 1: B1 tasks 1-2 (option mirror + MFIV maths) | Status: Blocked (h=1, MIN_STRIKES and the import-ratchet conflict need Dhruv)

Branch `agent/ws-c-mfiv`, worktree `vol-lab-phase5/.claude/worktrees/ws-c-mfiv`, base `20d4055`.
Board ids F4-01..F4-05 (plan tasks 1-5). Tasks 3-5 not started: they wait for A to merge to `main`.

| ID | Story | Owner | Est. | Depends on | Status |
|----|-------|-------|------|------------|--------|
| WS-C-S1 | Survey the mirror without downloading; ask for download approval | Manager | 30m | none | Done (340c1ae); Dhruv approved option B |
| WS-C-S2 | `option_mfiv.py` pure VIX-method functions, test-first | Engineer | 1h | none | Done (0f81eb9; helpers 63b25db) |
| WS-C-S3 | Clone mirror, `tools/option_mirror.py`, manifest, coverage report, h=1 stop | Engineer | 1h | S1 approval | Partly done: clone, manifest, coverage committed; tool NOT committed (fails import ratchet), kept as `.master/WS-C/option-mirror-tool.patch`. Blocked on Dhruv: h=1, MIN_STRIKES, ratchet |

## Checklist
- [x] Download approval relayed from Dhruv ("B: 2016-2025 only")
- [x] S2 tests red then green; ruff check/format clean, mypy clean
- [x] Full suite run twice: run 2 = 3118 passed, 82 env failures (no data/ in worktree), 1 ratchet failure from the uncommitted tool
- [ ] h=1 + MIN_STRIKES decision from Dhruv (after S3)

## Risks and blockers
- `MIN_STRIKES` is Dhruv's B1-1 decision; S2 uses a provisional value, changed after S3.
- Mirror is untrusted data: read only `*.parquet` via DuckDB, nothing executed, clone outside repo.
- `tests/test_import_discipline.py` bans duckdb/pyarrow/read_parquet in `src/volab/**` (except store.py) and in `tools/*.py`. The plan's DuckDB tool (task 1) and DuckDB `derive` in `src/volab/ingest/option_mfiv.py` (task 3) cannot pass it. Needs Dhruv's decision; no workaround attempted.
- Chains end 2025-12-12 (SPY) / 2025-12-15 (QQQ, IWM), not `dev_end` 2025-12-31: the last ~11-13 sessions of every MFIV series will be null.
- Mirror clone: `/Users/dhruvshah/dev/vendor-mirrors/options-dataset-hist`, sparse, 30 files, outside every repo.
