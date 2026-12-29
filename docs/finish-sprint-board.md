# After Phase 6: the leftover work

Phases 0–6 are complete; the holdout was scored once on 2026-12-14 (`docs/holdout-results.md`). This
board covers what the user chose to finish afterwards, on 2026-12-15.

**Run serially, one subagent at a time** (the user's choice: this is an 8 GB machine). Branch
`agent/finish`, cut from `main` at `5011cb3`. The serial rule was waived on 2026-12-17 (see Workstreams).

**Standing constraints for every story:** never set `allow_holdout`, never read
`VOLAB_HOLDOUT_UNLOCK`, never add `@pytest.mark.holdout`, do not extend the ratchet's `ALLOWED`. No
evaluation run, walk-forward CLI run or agent sprint: each adds counted trials, so running one is the
user's decision. Commit with explicit pathspecs.

## Sprint F1: close the leak-gap sprint, plus two small fixes

The LG stories' own rows stay on `docs/leak-gaps-sprint-board.md`; this board tracks order.

| id | story | role | depends on | acceptance | state |
|---|---|---|---|---|---|
| F1-01 | LG-2.2: AST ban on date literals in model, walk-forward and scoring code, with its own allow-list | implementer | — | clean passes; fails with `author5`; documented as a lint, not a leak test | done `8c83411` (verified: passes clean, fails with `author5`; 0.4 s) |
| F1-02 | `agent/sprintlog.py`'s `_append_event` writes through `volab.jsonl.append_text` (R235), keeping its fsync and serialise-first behaviour | implementer | — | a torn final line is followed by a parseable record; existing sprintlog tests pass | done `1a0b14e` (torn-tail test fails before, passes after) |
| F1-03 | Replace the guard at `tests/test_truncation_equivalence.py:615` (no duplicate `(symbol, ts)` in curated bars), which cannot fail because curation already deduplicates, with a check that can | implementer | — | the new check fails on a planted second vintage | done `ea28a60` (reuses `vintage_violations`; fired on a planted later `as_of`) |
| F1-04 | LG-3.1: exhaustive tiers in `tools/sweep_truncation.py --stage`; README corrections; decisions | implementer | F1-01 | each tier prints a count | done `6cc3cfa`, R238: all four stages identical; `views` at stride 100 and `load`'s exogenous series at stride 2 (full runs exceed the 10-minute cap), the rest exhaustive |
| F1-05a | LG-3.2 part 1: whole suite on a clean tree, timed | manager | F1-04 | passes | done: 3,191 passed in 12m17s at `658cfae` (8 GB machine) |
| F1-05b | LG-3.2 part 2: each check fails with its witness plant, in a throwaway clone with sealed data removed (`tools/score_leak_plants.py`) | delivery-auditor | F1-05a | every check fails with its witness; recorded as confirmation, not a detection rate | done (`1593290`, tool `1671152`): 8 of 9 witness×check runs fail their check as expected. `blind1` (LG-1.1) would not apply: R236 changed `curate.py` after it was written; F1-05c's fresh curate variant stands in for it. Build reported 5,222 partitions differing from the real store = exactly its 2,087 curated + 3,135 feature partitions dated after `dev_end` (reveal writes), pruned in the clone by design |
| F1-05c | LG-3.2 part 3: one plant variant per check, written by an author who has not read the checks, then scored | fresh author, then delivery-auditor | F1-05b | each check fails with at least one variant | done with findings (`46dde6a`, `c7756f8`): 3 caught (curate, load, targets), 3 missed (isolation, scoring, date lint), 1 void (model inputs: probe crash). Follow-up: F1-05d (Dhruv chose the recommended set 2026-12-17) |
| F1-05d | F1-05c follow-up: close the date-lint and scoring gaps, fix the probe, rescore `variant_model_inputs`, rerun the misses on all seven checks, record LG-1.4's fit-time limit | manager | F1-05c | lint and LG-2.1 each fail with their variant; model_inputs scored; reruns recorded | done (`19f4139`, `8ada6ed`, `0bd958d`, `1404d6d`, R240): scoring and date-literal now caught by their own checks; model_inputs caught by `test_recalibrated.py` and isolation by `test_garch.py`, outside LG; LG-1.4 fit-time gap recorded, not closed. Clone baseline 3,196 passed at `0bd958d` |

## Sprint F2: build A (matched implied-vol indices)

Design and plan: `docs/superpowers/specs/2026-12-05-matched-implied-vol-indices-design.md` and
`docs/superpowers/plans/2026-12-05-matched-implied-vol-indices.md` (branch `agent/matched-iv`,
`6c96381`). **Build only.** Running the new cohorts is the user's decision.

| id | story | role | depends on | state |
|---|---|---|---|---|
| F2-01 | Plan task 1: VXN, RVX and VIX3M through ingest, curate and load | implementer | F1 closed | done (`2d5758f`) |
| F2-02 | Plan task 2: four feature columns, kept out of the agent vocabulary | implementer | F2-01 | done (`8b6a967`) |
| F2-03 | Plan task 3: the contestant `har_rv_iv_own` and its cohorts | implementer | F2-02 | done (`19e0a1b`) |
| F2-04 | Plan task 4: real data, byte identity, records | implementer | F2-03 | done (`7e43a44`, `cc2788f`, R250); merged in #43 |
| F2-05 | Run and record the cohorts at h=22 and h=66, on Dhruv's approval | WS-A | F2-04 merged | done (`aae0966`, `345a4ea`, R251): 90 trials, 12 comparisons, no measurable difference from VIX; merged in #45 |

## Sprint F4: build B1 (option-implied variance)

Design: `docs/superpowers/specs/2026-12-15-option-implied-variance-b1-design.md`, **approved 2026-12-15**. Builds after F2.

| id | story | role | depends on | state |
|---|---|---|---|---|
| F4-00 | Write B1's implementation plan | manager | design approved | done: `docs/superpowers/plans/2026-12-15-option-implied-variance-b1.md`; approved by Dhruv 2026-12-17 ("Plan looks right") |
| F4-01 | Plan task 1 (B1-1): clone the mirror, manifest, coverage report. **Hard stop for Dhruv's h=1 decision** | implementer | F2 merged | done (b270c46, 73ae8df); Dhruv dropped h=1 (R270) |
| F4-02 | Plan task 2: the MFIV calculation on synthetic chains | implementer | F4-01 decided | done (0f81eb9) |
| F4-03 | Plan task 3: derive, keep out of git, ingest (with `DTB3`) | implementer | F4-02 | done (6a7a37c) |
| F4-04 | Plan task 4: feature columns and `har_rv_mfiv` | implementer | F4-03 | done (98429b1, fb0d266) |
| F4-05 | Plan task 5: real data, byte identity, records, stop | implementer | F4-04 | done, stopped before any counted run (R272); merged in #46 |
| F4-06 | Replace the two b1 cohorts with one that has no duplicate contestants (R273), in its own PR | WS-C | #46 merged | done; merged in #47 (`d08621c`) |
| F4-07 | Score `b1-mfiv` once at h=5 and h=22: 96 trials, 12 comparisons. Approved by Dhruv 2026-12-21 | WS-C | F4-06 merged | done; merged in #48 (`bbf603f`). R274: the pre-registered rule (MFIV beats own-index IV for QQQ and IWM at h=5 under both losses) is not met; 9 of 12 cells as expected; SPY a direction only |

## Sprint F5: audit fixes 1–4 (whole-repo audit of `bbf603f`, 2026-12-23)

Branch `agent/audit-fixes`, worktree `vol-lab-phase5/.claude/worktrees/audit-fixes`. Approved by Dhruv 2026-12-23 ("Fix 1-4 first"). File sets are disjoint; each implementer commits with a pathspec.

| id | story | role | depends on | acceptance | state |
|---|---|---|---|---|---|
| F5-01 | Lift the post-reveal seal pins in curate, features and the daily forecast so live forecasts run; research pins stay at `dev_end`. Dhruv chose "lift the caps" 2026-12-23 | architect, then implementer | design | sealed-world tests unchanged; a revealed-world test forecasts a live date | built (`347ad70`, `1a2b14d`, `ccf305f`, `45b591f`, `c6a2848`; R242); merged in #49 (`fb17b21`). Daily still fails ~5 of 12 until VIX/FRED cadence, MFIV live source and champion choice are decided |
| F5-02 | One shared JSONL reader: a torn ledger line is skipped and counted, never fatal, in counts and the leaderboard | implementer | none | torn-line tests for trials and comparisons; leaderboard shows the skip count | built (`6a8b798`); merged in #49 (`fb17b21`) |
| F5-03 | Refuse empty or non-finite vendor responses before they are archived | implementer | none | refusal tests; zero false refusals over every committed payload | built (`d84e9d1`), 39/39 payloads pass; merged in #49 (`fb17b21`) |
| F5-04 | MFIV K0 from strikes with both quotes; test the K0 correction term | implementer | none | one-sided-K0 and off-strike-forward tests; mutant check | built (`138c712`, `f58d36b`: parity fill); merged in #49 (`fb17b21`). Stored MFIV not re-derived |

## Sprint F6: daily-run decisions (2026-12-28)

Branch `agent/daily-decisions`; F6-01 in worktree `.claude/worktrees/daily-cache` (branch `agent/daily-cache`), F6-02 in `.claude/worktrees/daily-champion` (branch `agent/daily-champion`). Dhruv chose all three recommended options 2026-12-28. File sets are disjoint: F6-01 owns `src/volab/ingest/__init__.py`, `.gitignore`, `tests/test_ingest_archive.py`; F6-02 owns `src/volab/daily/champion.py`, `src/volab/leaderboard/__init__.py`, `tests/test_daily_forecast.py` (champion tests). Decision log entry (R243) and this board are the master's.

| id | story | role | depends on | acceptance | state |
|---|---|---|---|---|---|
| F6-01 | VIX/FRED daily cache, not in git: when the month's committed slot is taken, fetch anyway and keep the body in gitignored `data/live_payloads/`; `build_raw` replays both trees oldest-first, so committed vintages still own every session they carry | implementer | none | taken-month fetch lands in the cache, not the archive; identical body skipped; replay with and without cache gives identical rows for every session the committed archive carries; `git check-ignore` holds for the cache | built (`52614a2`; CLI says "cached": `ac86f71`), merged into the branch (`583e753`) |
| F6-02 | Pseudo-champion from dev-window runs only (`last_origin <= dev_end`, audit 5) and never a contestant with no live input (`har_rv_mfiv`) | implementer | none | holdout-scored run ignored; MFIV winner passed over for next rank; ties and empty cases still raise | built (`14738f5`; forecast heading `abda373`), merged into the branch (`491bc02`). Five of 12 picks change: h1 ×3 to `egarch11_skewt`, SPY/IWM h5 to `har_rv_iv_own` |
| F6-03 | Integrate, R243, full local CI, PR | master | F6-01, F6-02 | CI green; ledgers' md5 unchanged | local CI green 2026-12-28: 3389 passed, 0 skipped; ledgers' md5 unchanged. R243 (`e11b3f0`, `43dadfa`). PR open |

## Sprint F3: drafts for the user

| id | story | role | state |
|---|---|---|---|
| F3-01 | Research the Nasdaq, Cboe and FRED terms on republishing raw data; the user decides | researcher | done: `docs/data-provider-terms.md`. 2026-12-15: the user leans private, but held the switch after hearing the cost (Actions minutes and branch protection on GitHub Free); the repo stays public for now |
| F3-02 | Draft the paper from the committed record | writer | done (`6dbc8a3`, `6e6bbd0`); merged in #42 |
| F3-03 | Draft the softened LinkedIn post; the user publishes | writer | draft done, kept outside git; its claims are backed in the paper (`5cdd1d5`) |

## B: option-chain study

A design conversation with the user, not an agent story. **Decided 2026-12-15: exploratory, on 2016–2025 only.** The 2026 holdout is spent and the candidate data ends in Dec 2025, so B makes no confirmatory claim. **Data, decided 2026-12-15:** the `anahatsingh-ui/options-dataset-hist` mirror of Philipp Dubach's MIT dataset (EOD chains for SPY, QQQ and IWM with bid/ask, volume and OI, 4:00 pm ET snapshot; the original went offline in 2026). Kept out of git; cloned at `37f6c45` after the design was approved (R270).

## Workstreams (master session, 2026-12-17)

Dhruv asked for the remaining items to run at once, as app side sessions each running dev-team in
workstream mode and reporting to this (master) session. He waived the 8 GB serial rule for this push.
This board stays the master board; each workstream keeps `.master/<WS>/SPRINT_BOARD.md` and
`REPORTS.md` on its own branch. Decision-log numbers are split to avoid collisions: master
R240-R249, WS-A R250-R259, WS-B R260-R269, WS-C R270-R279.

| WS | Goal | Where | Owned paths | Depends on | Status |
|----|------|-------|-------------|------------|--------|
| master | F1-05d, then the `agent/finish` PR | `vol-lab-phase5`, `agent/finish` | this board, `tests/test_no_date_literals.py`, `tests/test_scoring_accounting.py`, `tools/score_leak_plants.py`, `docs/leak-*.md`, `docs/superpowers/phase5-decisions.md` (R240-R249) | none | done; #41 merged (`4351a0a`) |
| WS-A | F2: build A (matched IV), merge `origin/main` first, PR not merged | `vol-lab-matched-iv`, `agent/matched-iv` | the A plan's files | none | done; #43 merged (`6937ea9`), then #45 (`1066407`) |
| WS-B | F3-02 paper draft and F3-03 softened LinkedIn draft | new worktree from `agent/finish` | `docs/paper.md`, `docs/paper/`, `../linkedin-posts-softened.md` (outside git) | none | done; #42 merged (`b077e6e`) |
| WS-C | F4: B1-1 up to its stops, B1-2 meanwhile; B1-3 onward only after A merges | `vol-lab-phase5/.claude/worktrees/ws-c-mfiv`, `agent/ws-c-mfiv` | the B1 plan's files | F2 merged, for B1-3 onward | done; #46 (`2fbec38`), #47 (`d08621c`), #48 (`bbf603f`) merged |
| WS-D | Read mixed-schema scopes by name in the store; refuse nulls in required columns (R241) | `vol-lab-store-fix`, `agent/store-union-by-name` | `src/volab/store.py` and its tests | none | done; #44 merged (`ff33ca1`) |
