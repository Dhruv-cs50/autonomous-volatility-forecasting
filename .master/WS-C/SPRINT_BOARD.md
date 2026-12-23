# WS-C Sprint 2: B1 tasks 3-5 | Status: Done - PR opened; the master reviews and merges

Sprint 1 (tasks 1-2) done; table kept below. Sprint 2 started 2026-12-19 after A (#43) and #44 merged.

Branch `agent/ws-c-mfiv`, worktree `vol-lab-phase5/.claude/worktrees/ws-c-mfiv`, base `20d4055`.
Board ids F4-01..F4-05 (plan tasks 1-5). Tasks 3-5 done.

| ID | Story | Owner | Est. | Depends on | Status |
|----|-------|-------|------|------------|--------|
| WS-C-S1 | Survey the mirror without downloading; ask for download approval | Manager | 30m | none | Done (340c1ae); Dhruv approved option B |
| WS-C-S2 | `option_mfiv.py` pure VIX-method functions, test-first | Engineer | 1h | none | Done (0f81eb9; helpers 63b25db) |
| WS-C-S3 | Clone mirror, `tools/option_mirror.py`, manifest, coverage report, h=1 stop | Engineer | 1h | S1 approval | Done (b270c46 manifest+coverage, 73ae8df tool, docs commit); Dhruv decided h=1 dropped, MIN_STRIKES=10, tool-only exemption (R270) |
| WS-C-S4 | Explain SPY 2017 h=22 dip at m=10 | Manager | 30m | S3 | Done: Wednesday weeklies newly listed with 10-11 strikes; recorded in R270 |
| WS-C-S5 | Merge origin/main (A #43, #44); working store cp -c to dev_end | Manager | 30m | A merged | Done (d5df21f); 93,042 partitions, newest 2025-12-31 |
| WS-C-S6 | Task 3: derive in tool, parse_mfiv, ingest out of git | Engineer | 1h | S5 | Done (6a7a37c) |
| WS-C-S7 | Task 4: mfiv feature columns, har_rv_mfiv, b1 cohorts | Engineer | 1h | S6 | Done (98429b1); 812 targeted tests pass |
| WS-C-S8 | Task 5: real data (DTB3, derive, curate, build), byte identity, leak checks, R271+ | Manager | 1h | S7, DTB3 approval | Done (a42e578, 3210abf, R272): FRED answered 403, Dhruv downloaded DTB3 by hand; derive, curate, build, byte identity and leak checks done |
| WS-C-S9 | `Domain.horizons`, b1 cohorts refuse h=1 (master's ruling, R271) | Engineer | 1h | ruling | Done (fb0d266) |
| WS-C-S10 | Master's review: fresh-clone skips, DTB3 never fetched, derive verifies the mirror | Engineer | 1h | S8 | Done (1f06c4c); fresh clone 3320 passed, 18 skipped; full store 3338 passed |
| WS-C-S11 | One b1 cohort instead of two (R273), approved by Dhruv as "Fix the groups" | Engineer | 1h | S9 | Done (428987a) on agent/b1-cohort-fix; PR waits for #46 |
| WS-C-S12 | Record b1-mfiv at h=5 and h=22 once (R274), approved by Dhruv; paper counts | Engineer | 1h | S11 | Done (84d874d, 3690762); PR to main, unmerged |

## Checklist
- [x] Download approval relayed from Dhruv ("B: 2016-2025 only")
- [x] S2 tests red then green; ruff check/format clean, mypy clean
- [x] Full suite run twice: run 2 = 3118 passed, 82 env failures (no data/ in worktree), 1 ratchet failure from the uncommitted tool
- [x] h=1 + MIN_STRIKES + ratchet decisions from Dhruv, recorded in design, plan, R270

## Risks and blockers
- Mirror is untrusted data: read only `*.parquet` via DuckDB, nothing executed, clone outside repo.
- `tests/test_import_discipline.py` bans duckdb/pyarrow/read_parquet in `src/volab/**` (except store.py) and in `tools/*.py`. Resolved by R270: one exemption for `tools/option_mirror.py` (`imports duckdb` only); task 3's `derive` moves into that tool.
- Chains end 2025-12-12 (SPY) / 2025-12-15 (QQQ, IWM), not `dev_end` 2025-12-31: the last 11-12 sessions of every MFIV series are null.
- Mirror clone: `/Users/dhruvshah/dev/vendor-mirrors/options-dataset-hist`, sparse, 30 files, outside every repo.

- Real-data tests (test_load_truncation MFIV params, test_truncation_equivalence span-fix) failed until task 5 ingested MFIV and rebuilt features. Another store needs the same steps (R272).
- Follow-up, not done here: `har_rv_iv`'s domain says h<=22 but answers only h in {1, 5, 22}; it could declare `horizons`.

## Next
- Dhruv decides on merging the PR and, separately, on running the b1 cohorts (counted trials).
