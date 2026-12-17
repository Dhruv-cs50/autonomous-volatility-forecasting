# WS-D Sprint 1: store reads mixed-schema scopes (union_by_name)  |  Status: On track

Base `4351a0a`, branch `agent/store-union-by-name`. Owned: `src/volab/store.py` (`_scan`),
`tests/test_store_guard.py`, `docs/superpowers/phase5-decisions.md` (R241), `.master/WS-D/`.

| ID | Story | Owner | Est. | Depends on | Status |
|----|-------|-------|------|------------|--------|
| WS-D-S1 | Red tests (both file orders, narrow `columns`, mixed-scope missing `as_of`), then `union_by_name := true` in `_scan` | Manager (one-line change) | 45m | none | Done |
| WS-D-S2 | Real-data identity: dev-window clone of phase5 store, every persisted table read before/after, 0 diffs | Manager | 45m | S1 | Done |
| WS-D-S3 | Whole suite, ruff, mypy, R241, PR to main (not merged) | Manager | 1h | S2 | In progress |

## Checklist
- [x] Root cause confirmed in this tree
- [x] Tests red before fix, green after
- [x] Real-data identity 0 differences (47 frames; raw cboe_vix cross-series read now succeeds)
- [ ] Full suite, ruff, mypy green
- [ ] R241 written, PR open

## Risks
- Union-by-name reads a missing mandatory column as null. `as_of` is refused by step 8 (tested);
  missing `ts`/`symbol`/`ingested_at` in one file of a mixed scope would pass as nulls. Writers
  refuse such files. Outside owned paths; flagged, not fixed.
