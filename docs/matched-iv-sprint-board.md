# Matched implied-vol indices (build A): sprint board

Plan: `docs/superpowers/plans/2026-12-05-matched-implied-vol-indices.md`. Decisions: R250, R251.
Built by workstream WS-A on `agent/matched-iv`; the per-story log is `.master/WS-A/REPORTS.md`.

| ID | Story | Depends on | Acceptance check | State |
|----|-------|------------|------------------|-------|
| A-0 | Merge `origin/main` (22e2b67) by merge commit | none | whole suite green: 3187 passed, 958 s | done (1504eeb) |
| A-1 | VXN, RVX, VIX3M through ingest, curate, load (task 1) | A-0 | `tests/test_matched_iv_series.py`; reveal reads unchanged, 38 looks | done (2d5758f) |
| A-2 | Four feature columns, out of the agent vocabulary (task 2) | A-1 | `tests/test_matched_iv_features.py`; existing columns and PHASE3_IV forecasts unchanged | done (8b6a967) |
| A-3 | `har_rv_iv_own` and the `matched-iv` cohorts (task 3) | A-2 | `tests/test_iv_own_model.py`; `test_iv_model.py` and the fence unchanged | done (19e0a1b) |
| A-4 | Real data, byte identity, records (task 4) | A-3, Dhruv's fetch approval | 19 tables byte-identical; real-data leak checks pass; R250 | done (PR #43, merged 6937ea9) |
| A-5 | Record the `matched-iv` cohorts at h=22 and h=66 | A-4 merged, Dhruv's go | ledgers at 654 trials and 88 comparisons, existing lines unchanged; R251 | done (see PR) |

## Added test time

| Story | Added |
|-------|-------|
| A-1 | 0.2 s of calls; 17 s carved-store template, already built once per process by `test_reveal` |
| A-2 | 13 tests, 2.8 s |
| A-3 | 9 tests, about 5 s (conformance at four horizons, 3 s) |
| A-4 | real-data leak checks: the VXN, RVX and VIX3M parametrizations add about 7.5 s |
