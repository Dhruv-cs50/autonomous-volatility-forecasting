# WS-C reports (append-only)

## 2026-12-17 REPORT WS-C | BLOCKED | sprint 1

Done: WS-C-S1. Surveyed the option mirror through the GitHub API only (repo metadata, git tree, and the README/LICENSE/DECOMPRESSION text files). No data file downloaded or cloned.
Evidence: `gh api repos/anahatsingh-ui/options-dataset-hist` -> MIT licence, repo size 1,395,762 KB, HEAD 37f6c456fe1a4775c875673fb8ef907d5cd2fd66, pushed 2026-07-16. `git/trees/<HEAD>?recursive=1` (not truncated) -> 61 blobs, 1,682,786,404 bytes. README: "Files are plain git blobs (no LFS)", so clone size = blob size.
Files changed: .master/WS-C/SPRINT_BOARD.md, .master/WS-C/REPORTS.md
Interface changes: none
Assumptions made: clone destination outside every repo and not under iCloud Desktop: `/Users/dhruvshah/dev/vendor-mirrors/options-dataset-hist` (new, empty). Own worktree created at `vol-lab-phase5/.claude/worktrees/ws-c-mfiv` on new branch `agent/ws-c-mfiv` from 20d4055 (the session opened in the master checkout); added `.claude/worktrees/` to the shared `.git/info/exclude` so it does not show as untracked in vol-lab-phase5.
Blockers or decisions needed from master: Dhruv's explicit yes to download.
- Source: https://github.com/anahatsingh-ui/options-dataset-hist (preservation mirror of philippdubach/options-dataset-hist; MIT (c) 2025 Philipp D. Dubach, covering the compilation; README says the exchange quotes are for research/education, as-is, takedown on request; the repo's own .gitignore comment says "Vendor/exchange files - research use only, never publish").
- Option A (plan as written): `git clone --depth 1` of everything: 61 files, 1,682,786,404 bytes (~1.57 GiB). 54 parquet = 1,681,389,588 bytes.
- Option B (smaller): sparse/partial clone of only spy|qqq|iwm/options_2016..2025.parquet: 30 files, 1,397,917,584 bytes (~1.30 GiB). Covers B1's whole window (derivation starts 2016-07-01). Manifest would hash those 30.
- Disk: 128 GiB free.
- Per-file sizes:
- spy/ (options_YYYY.parquet, bytes): 2008 7,562,100; 2009 7,401,929; 2010 10,334,068; 2011 13,014,173; 2012 14,826,465; 2013 15,784,673; 2014 19,077,869; 2015 22,475,862; 2016 25,815,517; 2017 28,570,034; 2018 36,266,339; 2019 41,731,396; 2020 59,100,008; 2021 64,071,426; 2022 57,070,606; 2023 47,343,699; 2024 56,948,550; 2025 58,216,546; underlying_prices 252,066
- qqq/ (options_YYYY.parquet, bytes): 2011 7,271,151; 2012 10,197,428; 2013 12,257,488; 2014 18,615,540; 2015 17,841,650; 2016 17,307,631; 2017 22,352,523; 2018 29,215,815; 2019 30,998,008; 2020 59,412,637; 2021 74,224,966; 2022 69,941,736; 2023 71,647,343; 2024 82,434,832; 2025 85,765,453; underlying_prices 332,454
- iwm/ (options_YYYY.parquet, bytes): 2008 6,477,284; 2009 7,239,446; 2010 8,142,533; 2011 12,188,862; 2012 13,379,318; 2013 15,638,294; 2014 19,352,990; 2015 23,550,654; 2016 31,289,602; 2017 29,281,991; 2018 26,186,310; 2019 26,755,837; 2020 38,278,654; 2021 47,748,887; 2022 47,465,438; 2023 42,289,198; 2024 46,366,769; 2025 43,819,833; underlying_prices 257,707
- top level: .gitignore 72; DECOMPRESSION.md 1,871; LICENSE 1,074; ORIGINAL_README.md 3,421; README.md 2,119; dataset_description.pdf 1,364,963; dataset_description.tex 23,296
Next: WS-C-S2 (option_mfiv.py, test-first) now. S3 (clone, tool, manifest, coverage, h=1 stop) only after approval.

## 2026-12-17 REPORT WS-C | BLOCKED | sprint 1

Done: WS-C-S2 (MFIV maths). WS-C-S3 partly: approved sparse clone, manifest, coverage table. Tool not committed (import ratchet, below).
Evidence:
- S2: `tests/test_option_mfiv.py` red (module missing) then 17 passed; ruff check/format clean; mypy src clean. Flat sigma 0.20 Black-Scholes chain recovers sigma^2 = 0.0402 (0.5% off). Commits 0f81eb9, 63b25db (adds `usable_strikes`, `bracketing_expiries`, so the coverage report counts with the same code MIN_STRIKES gates).
- Clone (Dhruv: "B: 2016-2025 only"): `/Users/dhruvshah/dev/vendor-mirrors/options-dataset-hist`, `--depth 1 --filter=blob:none` + `--no-cone` sparse checkout of the 30 approved paths, hooks disabled. HEAD 37f6c456fe1a4775c875673fb8ef907d5cd2fd66; 30 files, 1,397,917,584 bytes; pack holds 35 objects (1 commit + 4 trees + 30 blobs), so nothing else fetched. Outside every repo; nothing from it in git (`git status` shows only my own files).
- Schema checked before the run: `type` is call/put; `date`, `expiration` ISO VARCHAR (CAST to DATE); SPY 2016 has no null or crossed bids, 497 zero asks (skipped by design).
- Manifest `docs/option-mirror-manifest.json`: url, commit, fetched_at, sha256 of the 30 parquet files.
- Coverage: `.master/WS-C/option-mirror-coverage.tsv`, printed by the uncommitted tool (sha256 06647100…0821d; patch `.master/WS-C/option-mirror-tool.patch`), 7.5 s per symbol-year, one month in memory at a time.
- Full suite (run 2, after S3): 3118 passed, 83 failed = 82 `DatasetNotFound`/"store holds no ..." because a fresh worktree has no gitignored `data/curated|features`, plus 1 `test_import_discipline` failure from the uncommitted tool. Run 1 also failed `test_daily_runner` on the relative `../../../.venv` path; it passes with the absolute path.
Files changed: src/volab/ingest/option_mfiv.py, tests/test_option_mfiv.py, docs/option-mirror-manifest.json, .master/WS-C/{SPRINT_BOARD.md,REPORTS.md,option-mirror-coverage.tsv,option-mirror-tool.patch}
Interface changes: option_mfiv adds `usable_strikes(chain, tau, rate) -> int` and `bracketing_expiries(expirations, asof, target) -> ((near, tau1), (next, tau2)) | None` beyond the plan's list. `MIN_STRIKES = 10` provisional.
Assumptions made: null bid treated as an invalid quote (dropped), not as a zero bid for the two-in-a-row stop. "Usable strikes near expiry" = strikes `expiry_variance` would sum over, on the nearest expiry at least 1 day out, rate 0. Coverage report kept under `.master/WS-C/` (the plan names only the scratchpad).
Blockers or decisions needed from master (Dhruv):
1. h=1. Share of days with a bracketing pair, 2016..2025:
   SPY .28 .41 .60 .62 .63 .62 .68 1.00 1.00 1.00
   QQQ .21 .21 .21 .22 .22 .49 .68 1.00 1.00 1.00
   IWM .21 .21 .21 .21 .22 .32 .63 .62 .89 1.00
   h=5, h=22, h=66: 1.00 every symbol-year. So h=1 is null on 32-79% of days before 2023 (IWM before 2025). Options: drop h=1; keep h=1 only from 2023 (SPY, QQQ); keep all (column mostly null early, likely trips the walk-forward coverage refusal).
2. MIN_STRIKES. Share of days with both legs at or above m (m = 5/10/15/20/30):
   - h=5: m=10 >= 0.96 everywhere; m=15 dips to 0.82 (QQQ 2016), 0.87 (QQQ 2017), 0.91 (IWM 2016-17); m=20 to 0.63 (QQQ 2016).
   - h=22: m=10 >= 0.82 (SPY 2017; else >= 0.98); m=15 dips to 0.36 (SPY 2017), 0.80 (SPY 2018).
   - h=66: m=10 = 1.00 everywhere; m=15 >= 0.92.
   Lean: 10 (keeps >= 0.96 except SPY 2017 h22 at 0.82). SPY 2017 h22 looks odd and deserves a look before Task 3.
3. The import ratchet. `tests/test_import_discipline.py` bans duckdb/pyarrow/`read_parquet` in `src/volab/**` (ALLOWED = {"store.py"}) and in every `tools/*.py`. The plan's DuckDB tool (task 1, step 5 expects that file to pass) and its DuckDB `derive` in `src/volab/ingest/option_mfiv.py` (task 3) cannot both hold. No workaround tried, no test edited. Options, none recommended as settled:
   a. one-file exemption in the `tools/` scan only, with a decisions-log entry; source ALLOWED untouched;
   b. a + move task 3's `derive` into that tool, writing CSV payloads to the gitignored folder, so `src/` never imports DuckDB (a plan change);
   c. a mirror reader in `store.py` (already ALLOWED, but the store is the volab store, not vendor files).
4. Finding: chains end 2025-12-12 (SPY) and 2025-12-15 (QQQ, IWM), not `dev_end` 2025-12-31 as the design says. The last ~11-13 sessions of every MFIV series will be null; 2025 holds 238/239 days.
Next: on Dhruv's answers: set MIN_STRIKES and record both decisions in the design's "Decided" list; commit the tool in whatever form (3) allows. Tasks 3-5 still wait for A to merge to main.

## 2026-12-17 REPORT WS-C | DONE | sprint 1

Done: Dhruv's B1-1 rulings applied ("Drop h=1", "10, check SPY 2017 first", "Tool-only exemption"). SPY 2017 dip explained. Tool committed. Decisions recorded as R270, in the design's "Decided" list and in the plan.
Evidence:
- SPY 2017 h=22: on 46 of 251 days one bracketing leg is below 10 usable strikes, so 0.82 of days pass. Every one of those 46 legs is a Wednesday weekly, listed about 5 weeks out with 10-11 strikes. After 1-3 zero bids, 8-9 are usable. The ~31-day target lands on exactly those new listings. This is a listing pattern, not bad data; those days stay null (no later expiry substituted). Probe: scratchpad `probe/spy2017.py`, not committed.
- Tool 73ae8df: `tools/option_mirror.py` and its test. `tests/test_import_discipline.py` gains `VENDOR_READERS = {"option_mirror.py": {"imports duckdb"}}`, applied in the tools/ scan only, plus a test that the exemption names an existing file. Source ALLOWED is unchanged.
- The committed tool's `look` reproduces `.master/WS-C/option-mirror-coverage.tsv` byte for byte (`cmp`).
- MIN_STRIKES = 10 is final; the shortcut comment is replaced by a pointer to R270.
- Targeted runs: test_import_discipline, test_option_mfiv, test_option_mirror_tool, test_daily_trigger, test_no_date_literals: 236 passed. ruff check, ruff format --check and mypy src are clean.
- Full suite, run 3: 3120 passed, 82 failed. Every failure is DatasetNotFound or "store holds no ...", because the worktree has no gitignored data/curated|features. The ratchet failure is gone.
- `git grep R27[0-9]` across every local and remote ref: unused before R270.
Files changed: tools/option_mirror.py, tests/test_option_mirror_tool.py, tests/test_import_discipline.py, src/volab/ingest/option_mfiv.py, docs/superpowers/phase5-decisions.md (R270), docs/superpowers/specs/2026-12-15-option-implied-variance-b1-design.md, docs/superpowers/plans/2026-12-15-option-implied-variance-b1.md, .master/WS-C/*. The held-back patch is deleted.
Interface changes: B1_HORIZONS = (5, 22, 66). Task 3's `derive` becomes a `derive` subcommand of tools/option_mirror.py, not part of src. `option_mfiv` keeps `parse_mfiv` and stays pure.
Assumptions made:
- test_import_discipline.py, the design, the plan and the decisions log were edited because the master's message relayed Dhruv's choice and asked for them to be recorded.
- R270 is the only number used.
Blockers or decisions needed from master: none.
Next: Tasks 3-5, once the master says A merged (merge origin/main first).

---
REPORT WS-C | PROGRESS | sprint 2
Done: S5 merge origin/main (d5df21f), working store to dev_end; S6 Task 3 (6a7a37c); S7 Task 4: MFIV_COLUMNS (mfiv_own_h{5,22,66}, mfiv_var_own_h*), panel MFIV_READS, har_rv_mfiv on MFIV_DOMAIN, cohorts b1-mfiv and b1-mfiv-h66, columns excluded from agent VOCABULARY.
Evidence: 812 passed (vocabulary, features_build, ingest_cli, matched_iv_features, mfiv_features_and_model, compare, features_cli, conftest_policy, config, import_discipline); ruff check/format clean; mypy clean.
Files changed: src/volab/{agent/vocabulary.py, compare/cohorts.py, features/__main__.py, features/build.py, models/iv.py, panel.py}; tests/{carved.py, conftest.py, test_agent_vocabulary.py, test_compare.py, test_features_build.py, test_ingest_cli.py, test_load_truncation.py, test_matched_iv_features.py, test_mfiv_features_and_model.py (new)}.
Interface changes: FEATURE_COLUMNS gains 6 columns at the end; COHORTS gains two entries; config exogenous gains DTB3 + 9 MFIV series.
Assumptions made: DTB3 is in settings.exogenous for the derive tool only; the panel does not read it (test_load_truncation counts panel series without it).
Blockers or decisions needed from master: (1) Dhruv's yes to download FRED DTB3 (https://fred.stlouisfed.org/graph/fredgraph.csv?id=DTB3, ~0.35-0.40 MB, into tracked data/vendor_payloads/fred/DTB3/), or rate 0 as a recorded limitation. (2) Domain h=1: (a) additive Domain.horizons in models/base.py (my lean) or (b) ModelSkip at h=1, no base.py change. test_compare currently pins answering(1) including b1 cohorts.
Next: Task 5 on (1); the h=1 fix on (2).

---
REPORT WS-C | BLOCKED | sprint 2 — FRED refused the DTB3 download with HTTP 403. The h=1 ruling is done and pushed (fb0d266).
Done: S9, Domain.horizons as you ruled, recorded in R271. MFIV_DOMAIN is the only domain that sets it. Domain.bound is the one shared wording, used by Domain.__post_init__, Cohort.refusal and daily/forecast.py.
Evidence:
- Seven tests failed before the change; the four affected files now pass (440 tests). ruff and mypy are clean.
- Whole suite: 3300 passed, 16 failed, 12 skipped. 14 of the failures are in test_load_truncation, which needs the missing MFIV series. The other two (test_truncation_equivalence span-fix, test_walkforward per-origin rows) read the stored feature table, which is not rebuilt yet. I expect Task 5 to clear all 16; that is not confirmed.
- DTB3: I ran `VOLAB_EXOGENOUS=DTB3 python -m volab.ingest fetch --source fred`. I first checked that this setting limits the plan to DTB3 alone. All 3 built-in attempts ended in 403 Forbidden. Nothing was archived, and I have not retried or tried another source.
Files changed: src/volab/models/{base.py, iv.py}, src/volab/daily/forecast.py, tests/{test_domain.py, test_mfiv_features_and_model.py, test_compare.py, test_daily_forecast.py}, docs/superpowers/phase5-decisions.md.
Interface changes: Domain gains `horizons` (default None) and the `bound` property. It also gains a __repr__ that shows `horizons` only when set, because the reveal's champion block records repr(model.domain). The repr of every other registered contestant matches the previous commit.
Assumptions made: "hash unchanged" means equal domains still hash equal; the raw hash number differs because there is one more field, and nothing stores it.
Correction to your ruling: b1-mfiv accepts h=5 and 22 but still refuses h=66, because har_rv_iv does. b1-mfiv-h66 accepts 5, 22 and 66.
Blockers or decisions needed from master: how to get the rate. Options for Dhruv:
(a) My pick: Dhruv opens https://fred.stlouisfed.org/graph/fredgraph.csv?id=DTB3 in their own browser, saves the file and gives me the path. I archive it through the normal archive function.
(b) I rerun the same command once, later. The same request code last archived the other three FRED series on 2026-12-11, so the block may be temporary.
(c) Use a rate of 0 and record it as a limitation. By arithmetic, at a 5% rate this understates variance by about 0.4% at h=22 and 1.3% at h=66.
I do not suggest changing the request headers to get past the 403.
Also for you: the daily ingest fetches BAA10Y, DGS10 and T10Y2Y from the same host with the same code, so it may be getting 403s too. I did not check, because the yes covered DTB3 only.
Next: once the rate is settled, the rest of Task 5: derive, curate, rebuild features, byte identity (the compare script is ready), leak checks, reveal check, whole suite, PR. No counted runs.

---
REPORT WS-C | DONE | sprint 2 (the PR link and final head SHA are in the message to the master: this file is committed before the PR exists)
Done: Task 5 (S8) and the three review fixes (S10, 1f06c4c). DTB3 archived from Dhruv's hand download (302,073 bytes, 68,080 compressed). Nine MFIV series derived and curated, features rebuilt, R272 written. origin/main (#45) merged in.
Evidence:
- Fresh clone at 1f06c4c, CI's exact steps: 3320 passed, 0 failed, 18 skipped. The skips are the nine MFIV series, once each in the curate sweep and the load sweep. GitHub CI on 1f06c4c: success.
- Full store at 1f06c4c: 3338 passed, 0 failed, 0 skipped. ruff and mypy clean.
- Byte identity: every existing curated and target file identical after a full rebuild with the B1 code; all 42 existing har_daily columns exactly equal over 6,936 rows; a one-ulp control failed as it should.
- The mirror matches the committed manifest; a second derive with the check on gave byte-identical payloads.
- expected_looks 38. trials.jsonl, comparisons.jsonl and holdout_access.jsonl are unchanged against main. No counted run.
Files changed: see the PR.
Interface changes: Domain.horizons and Domain.bound; 6 feature columns; cohorts b1-mfiv and b1-mfiv-h66; exogenous gains DTB3 and 9 MFIV series; fetch and backfill never request DTB3.
Assumptions made: none open.
Blockers or decisions needed from master: review and merge. Separately, Dhruv decides whether to run the b1 cohorts (counted trials).
Follow-ups, not done: har_rv_iv could declare `horizons`; the daily ingest's other three FRED series use the same request that got the 403 for DTB3, unchecked.
Next: idle.

---
REPORT WS-C | DONE | cohort fix (branch agent/b1-cohort-fix; PR not opened, #46 is still open)
Done: b1-mfiv is one cohort of eight contestants at h = 5, 22 and 66; b1-mfiv-h66 is removed (428987a, R273).
Evidence: neither b1 name nor har_rv_mfiv is on any ledger, on 72 refs and in every worktree. The new test failed first on the har_rv_iv / har_rv_iv_own pair for all three symbols, and finds the R251 pairs in matched-iv. 425 targeted tests passed; ruff and mypy clean. Whole suite not run.
Possible run: 96 trials, 12 comparisons, not approved and not run. Command, history check and expectation are in the notes folder, ws-c-b1-mfiv-pre-run-expectation.md.
Next: open the PR when the master says #46 has merged.

---
REPORT WS-C | DONE | record b1-mfiv (R274; the PR link is in the message to the master)
Done: the one approved run, once, on d08621c with a clean tree: 96 trials, 12 comparisons, exit 0. Ledgers 750 and 100, every new line git_dirty false.
Verdict: the decision rule written before the run is not met. QQQ and IWM: no measurable difference between har_rv_mfiv and har_rv_iv_own at h=5 or h=22. SPY differs both ways: MFIV better at h=5 under both losses (alone in the 90% set under QLIKE), the own index better at h=22 under QLIKE. One symbol is a direction, not a result.
Evidence: truncation equivalence at every origin; the 42 shared h=22 lines equal matched-iv exactly, GARCH included; 1034 ledger-reading tests passed; ruff and mypy clean; ledger_counts.py prints "all stated figures hold".
Limits: split by year not checked; SPA never rejects har_levels while the MCS does in SPY h=5 QLIKE, not explained; long bootstrap block at SPY h=5 QLIKE (21 against a Bartlett lag of 4).
Next: idle. Merging is the master's step; a pre-registered follow-up on SPY is Dhruv's decision.
