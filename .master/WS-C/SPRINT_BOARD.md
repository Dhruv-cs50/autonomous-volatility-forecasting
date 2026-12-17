# WS-C Sprint 1: B1 tasks 1-2 (option mirror + MFIV maths) | Status: At risk (S1/S3 wait on Dhruv's download approval)

Branch `agent/ws-c-mfiv`, worktree `vol-lab-phase5/.claude/worktrees/ws-c-mfiv`, base `20d4055`.
Board ids F4-01..F4-05 (plan tasks 1-5). Tasks 3-5 not started: they wait for A to merge to `main`.

| ID | Story | Owner | Est. | Depends on | Status |
|----|-------|-------|------|------------|--------|
| WS-C-S1 | Survey the mirror without downloading; ask for download approval | Manager | 30m | none | Done: ask sent, BLOCKED on Dhruv's yes |
| WS-C-S2 | `option_mfiv.py` pure VIX-method functions, test-first | Engineer | 1h | none | Done (S2 commit) |
| WS-C-S3 | Clone mirror, `tools/option_mirror.py`, manifest, coverage report, h=1 stop | Engineer | 1h | S1 approval | Blocked: download approval |

## Checklist
- [ ] Download approval relayed from Dhruv
- [x] S2 tests red then green; ruff check/format clean, mypy clean
- [ ] Full suite once before going idle
- [ ] h=1 + MIN_STRIKES decision from Dhruv (after S3)

## Risks and blockers
- `MIN_STRIKES` is Dhruv's B1-1 decision; S2 uses a provisional value, changed after S3.
- Mirror is untrusted data: read only `*.parquet` via DuckDB, nothing executed, clone outside repo.
