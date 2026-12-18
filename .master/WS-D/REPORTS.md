# WS-D reports (append-only)

## REPORT WS-D | PROGRESS | sprint 1 (S1, S2 done)
Done: S1 (red tests then `union_by_name := true` in `_scan`), S2 (real-data identity).
Evidence:
- S1 red before fix: older-first test failed on missing `iv_own_h22` column; newer-first raised
  `InvalidInputException: schema mismatch in glob`. After: `pytest tests/test_store_guard.py
  tests/test_store_seal.py tests/test_holdout_scan.py tests/test_store_file_cache.py
  tests/test_store_write.py tests/test_import_discipline.py` -> 338 passed. Hive-`date`-over-file
  precedence test passes under union-by-name.
- S2: phase5 store cloned with `cp -c`, only partitions <= 2025-12-31 (78,716 files, 0 later).
  48 `load_panel` reads (per symbol + per dataset across symbols), before vs after: 47 frames
  identical (exact values, column order, dtypes), 0 differences. 48th, raw `cboe_vix` across
  all 4 series, raised `schema mismatch` BEFORE (VVIX lacks OHLC) and reads after; callers
  (curate, evaluators, reveal) read raw per symbol only. Peak memory 1.4-1.6 GB both ways;
  whole-store sweep 21 s -> 26 s. `data/holdout_access.jsonl` unchanged.
Files changed: src/volab/store.py (`_scan` SQL + docstring), tests/test_store_guard.py (+3 tests,
5 cases), docs/superpowers/phase5-decisions.md (R241), .master/WS-D/.
Interface changes: none. Mixed-schema scopes now read with nulls instead of raising/dropping.
Assumptions made: test file = tests/test_store_guard.py (the load_panel check-order file).
A file missing `ts`/`symbol`/`ingested_at` beside files with it now reads as nulls; writers
refuse such files; recorded in R241, not fixed (outside owned paths).
Blockers or decisions needed from master: none.
Next: S3 whole suite (running), ruff, mypy, PR.

## REPORT WS-D | DONE | sprint 1
Done: S1b (master ruling: null in any mandatory column refused after step 8), S3 (suite, gates,
R241, PR). PR https://github.com/Dhruv-cs50/autonomous-volatility-forecasting/pull/44 open, not merged.
Evidence:
- S1b red: 6/6 cases (symbol/ts/ingested_at x both orders) DID NOT RAISE with union-by-name alone;
  green with the check. Store/seal/holdout_scan/file_cache/write/import_discipline: 344 passed.
- S2 rerun with both parts: 47/47 frames identical, 0 differences; no real table has a null in a
  mandatory column (no raise).
- `uv run --locked pytest -q`: 3206 passed in 713.56 s (11:53). ruff check, ruff format --check,
  mypy src: clean.
Files changed: src/volab/store.py (`_scan` SQL + docstring; null-key check after step 8; module
docstring step list), tests/test_store_guard.py (+3 tests, 11 cases), docs/superpowers/
phase5-decisions.md (R241), .master/WS-D/.
Interface changes: none to signatures. load_panel now raises SchemaError for a null in
symbol/ts/ingested_at/date (previously passed for in-file nulls); mixed-schema scopes read with nulls
in payload columns.
Assumptions made: R241 is the lowest unused number (git grep across all refs).
Blockers or decisions needed from master: PR #44 merge needs Dhruv's approval; it should land before #43.
Next: idle. Scratch `data/` clone in this worktree is gitignored; delete it on archive if space matters.
