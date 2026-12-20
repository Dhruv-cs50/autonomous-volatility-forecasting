# WS-D Sprint 1: store reads mixed-schema scopes (union_by_name)  |  Status: Done (PR open, not merged)

Base `4351a0a`, branch `agent/store-union-by-name`. Owned: `src/volab/store.py` (`_scan`; plus the null-key check by `load_panel` step 8, granted by master),
`tests/test_store_guard.py`, `docs/superpowers/phase5-decisions.md` (R241), `.master/WS-D/`.

| ID | Story | Owner | Est. | Depends on | Status |
|----|-------|-------|------|------------|--------|
| WS-D-S1 | Red tests (both file orders, narrow `columns`, mixed-scope missing `as_of`), then `union_by_name := true` in `_scan` | Manager (one-line change) | 45m | none | Done |
| WS-D-S2 | Real-data identity: dev-window clone of phase5 store, every persisted table read before/after, 0 diffs | Manager | 45m | S1 | Done |
| WS-D-S1b | Master ruling: refuse a null in any mandatory column after step 8, test-first; R241 updated; S2 rerun 47/47 | Manager | 30m | S1 | Done |
| WS-D-S3 | Whole suite, ruff, mypy, R241, PR to main (not merged) | Manager | 1h | S2, S1b | Done |

## Checklist
- [x] Root cause confirmed in this tree
- [x] Tests red before fix, green after
- [x] Real-data identity 0 differences (47 frames; raw cboe_vix cross-series read now succeeds)
- [x] Full suite 3206 passed (11:53), ruff, format, mypy green
- [x] R241 written, PR open

## Risks
- Closed per master: missing `ts`/`symbol`/`ingested_at` in a mixed scope is refused (S1b).
- Sealed `har_daily` partitions in the main store not read (needs unlock); covered synthetically.
