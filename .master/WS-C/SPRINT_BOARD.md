# WS-C Sprint 2: B1 tasks 3-5 | Status: At risk - Task 5 blocked on DTB3 download approval and Domain h=1 ruling

Sprint 1 (tasks 1-2) done; table kept below. Sprint 2 started 2026-12-19 after A (#43) and #44 merged.

Branch `agent/ws-c-mfiv`, worktree `vol-lab-phase5/.claude/worktrees/ws-c-mfiv`, base `20d4055`.
Board ids F4-01..F4-05 (plan tasks 1-5). Tasks 3-5 not started: they wait for A to merge to `main`.

| ID | Story | Owner | Est. | Depends on | Status |
|----|-------|-------|------|------------|--------|
| WS-C-S1 | Survey the mirror without downloading; ask for download approval | Manager | 30m | none | Done (340c1ae); Dhruv approved option B |
| WS-C-S2 | `option_mfiv.py` pure VIX-method functions, test-first | Engineer | 1h | none | Done (0f81eb9; helpers 63b25db) |
| WS-C-S3 | Clone mirror, `tools/option_mirror.py`, manifest, coverage report, h=1 stop | Engineer | 1h | S1 approval | Done (b270c46 manifest+coverage, 73ae8df tool, docs commit); Dhruv decided h=1 dropped, MIN_STRIKES=10, tool-only exemption (R270) |
| WS-C-S4 | Explain SPY 2017 h=22 dip at m=10 | Manager | 30m | S3 | Done: Wednesday weeklies newly listed with 10-11 strikes; recorded in R270 |
| WS-C-S5 | Merge origin/main (A #43, #44); working store cp -c to dev_end | Manager | 30m | A merged | Done (d5df21f); 93,042 partitions, newest 2025-12-31 |
| WS-C-S6 | Task 3: derive in tool, parse_mfiv, ingest out of git | Engineer | 1h | S5 | Done (6a7a37c) |
| WS-C-S7 | Task 4: mfiv feature columns, har_rv_mfiv, b1 cohorts | Engineer | 1h | S6 | Done (this commit); 812 targeted tests pass |
| WS-C-S8 | Task 5: real data (DTB3, derive, curate, build), byte identity, leak checks, R271+ | Manager | 1h | S7, DTB3 approval | Blocked: DTB3 download approval; Domain h=1 ruling |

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

- Real-data tests (test_load_truncation MFIV params, test_truncation_equivalence span-fix) fail in the worktree until Task 5 ingests MFIV and rebuilds features: data state, not code.
- `Domain` is prefix-only, so b1 cohorts also claim h=1; ruling pending (a: additive `Domain.horizons`; b: ModelSkip at h=1).

## Next
- Task 5 once the master relays Dhruv's yes on DTB3 (fred.stlouisfed.org fredgraph.csv?id=DTB3, ~0.4 MB).
