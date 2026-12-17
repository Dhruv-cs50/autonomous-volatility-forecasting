# WS-A Sprint 1: matched implied-vol indices (build A)  |  Status: On track

Plan: `docs/superpowers/plans/2026-12-05-matched-implied-vol-indices.md`.
Master board ids F2-01..F2-04 map to WS-A-S1..S4.

| ID | Story | Owner | Depends on | Status |
|----|-------|-------|------------|--------|
| WS-A-S0 | Merge origin/main (22e2b67) by merge commit, suite green | Manager | none | done (1504eeb) |
| WS-A-S1 | Plan task 1: VXN, RVX, VIX3M through ingest, curate, load | Implementer | S0 | done (2d5758f) |
| WS-A-S2 | Plan task 2: four feature columns, out of agent vocabulary | Implementer | S1 | done (8b6a967) |
| WS-A-S3 | Plan task 3: contestant `har_rv_iv_own`, cohorts | Implementer | S2 | done (19e0a1b) |
| WS-A-S4 | Plan task 4: real data, byte identity, records | Manager | S3, Dhruv's download OK | blocked (Dhruv's yes to the Cboe fetch) |
| WS-A-PR | Whole suite once, PR to main (not merged) | Manager | S4 | todo |

Stories are serial: each consumes the previous one's constants.

## Checklist
- [x] origin/main merged, suite green (3187 passed, 958 s)
- [ ] Every plan task test-first, tests named in REPORTS.md
- [ ] ruff check + format clean
- [ ] Byte identity on real data
- [ ] Whole suite green before PR
- [ ] PR open, not merged

## Risks and blockers
- Worktree has no real data store (data/raw, curated, features empty). Task 4 needs one; see REPORTS.md.
- Vendor fetch (Cboe) needs Dhruv's explicit yes before it runs.
