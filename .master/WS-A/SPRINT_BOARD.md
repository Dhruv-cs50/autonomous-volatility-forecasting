# WS-A Sprint 1: matched implied-vol indices (build A)  |  Status: On track

Plan: `docs/superpowers/plans/2026-12-05-matched-implied-vol-indices.md`.
Master board ids F2-01..F2-04 map to WS-A-S1..S4.

| ID | Story | Owner | Depends on | Status |
|----|-------|-------|------------|--------|
| WS-A-S0 | Merge origin/main (22e2b67) by merge commit, suite green | Manager | none | done (1504eeb) |
| WS-A-S1 | Plan task 1: VXN, RVX, VIX3M through ingest, curate, load | Implementer | S0 | done (2d5758f) |
| WS-A-S2 | Plan task 2: four feature columns, out of agent vocabulary | Implementer | S1 | done (8b6a967) |
| WS-A-S3 | Plan task 3: contestant `har_rv_iv_own`, cohorts | Implementer | S2 | done (19e0a1b) |
| WS-A-S4 | Plan task 4: real data, byte identity, records | Manager | S3, Dhruv's download OK | done (7e43a44, cc2788f) |
| WS-A-PR | Whole suite once, PR to main (not merged) | Manager | S4 | done: PR #43 merged (6937ea9) |
| WS-A-S5 | Record matched-iv (h=22) and matched-iv-h66 (h=66), R251 | Manager | #43 merged, Dhruv's go | done; PR open, not merged |

Stories are serial: each consumes the previous one's constants.

## Checklist
- [x] origin/main merged, suite green (3187 passed, 958 s)
- [x] Every plan task test-first, tests named in REPORTS.md
- [x] ruff check + format clean
- [x] Byte identity on real data
- [x] Whole suite green before PR (3227 passed, 780 s, cc2788f)
- [x] PR open, not merged (#43)

## Risks and blockers
- Store: own dev-window clone of the master store, plus the three new series (see REPORTS.md).
- Cboe fetch approved by Dhruv 2026-12-17 and done.
- Merge hazard: mixed-schema har_daily in stores with old-schema holdout partitions (R250, PR #43 finding 1). Fixed by PR #44 before #43 merged.
