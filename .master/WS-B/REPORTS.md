## REPORT WS-B | PROGRESS | sprint 1 (after WS-B-S1)

- Done: WS-B-S1 (F3-02). `docs/paper.md` drafted from the committed record. Every number cites a committed file. Citations are pinned to `20d4055`. A PLACEHOLDER block in §5.4 is left for the F1-05d reruns.
- Evidence: `python3 docs/paper/ledger_counts.py .` prints and asserts the ledger counts the paper quotes (564 trials, 108 dirty, 150 holdout run, 48 agent trials in 12 cohorts over 4 sprints, 76+24 comparisons, 81 audit lines / 39 looks). It printed "all stated figures hold". There are no figures (images); the holdout tables are referenced, not duplicated.
- Files changed: `docs/paper.md`, `docs/paper/ledger_counts.py`, `.master/WS-B/SPRINT_BOARD.md`, `.master/WS-B/REPORTS.md`.
- Interface changes: none.
- Assumptions made:
  - (1) The brief said I would start in my own worktree; I started in `vol-lab-phase5` itself, which is on `agent/finish` with your uncommitted `docs/leak-gap-checks-design.md`. I ran `git worktree add -b agent/ws-b-drafts ../vol-lab-ws-b 20d4055` from there. That adds a branch and a worktree entry and touches nothing else in your tree. It is outside `.claude/worktrees/` because that path is not gitignored here.
  - (2) Dev results are mentioned only as "all seven in the 10% h=1 QLIKE MCS", with the holdout-results warning that dev and holdout are not comparable.
  - (3) No VaR/ES or Phase 3 results are reported (none were run, R139).
- Blockers or decisions needed from master: none. Heads-up for S4: `origin/main..20d4055` is 25 commits, so a PR from this branch to `main` carries all of `agent/finish`. I will open it to `main` as briefed and say in its body that it stacks on `agent/finish`.
- Next: WS-B-S2, a fresh reviewer number check.

## REPORT WS-B | PROGRESS | sprint 1 (after WS-B-S2)

- Done: WS-B-S2. A fresh `code-reviewer` subagent, given only the paper path, the repo and the pin sha, checked about 150 claims. It recomputed the ledger counts itself.
  - It found no wrong numbers.
  - It raised 13 citation, overclaim or stale-status findings. All are fixed, except #5 (the F1-05d placeholder), which is intended.
  - The fixes are: the abstract now says 8 of 9 witness runs; the blind-variant caveats are added (own check only, `variant_targets` liveness unknown); A's status is corrected to designed/planned with F2-01..04 todo at `20d4055`; "superseded" is made consistent; the dev MCS figure is labelled dev-only; the E1/E2 Phase-2-era caveat is added; the R135/R136 citation is fixed; the data-terms readings are marked as from search excerpts; the §9 script claim is narrowed; the sprint-2 tie now cites `data/agent_comparisons.jsonl`, with a note that the configurations repeated; R102 is noted beside R115.
  - Lines were also added so that the LinkedIn posts are backed: the 1-2% HAR figure (README), the Phase 4 lock and log and that no scheduler is installed (README), and the agent roles, canary, critic and synthetic first live test (R224, R226, R189).
- Evidence: `python3 docs/paper/ledger_counts.py .` reports "all stated figures hold".
- Files changed: `docs/paper.md`, `.master/WS-B/*`.
- Interface changes: none.
- Assumptions made: none new.
- Blockers or decisions needed from master: push is still blocked by auto mode (see the S1 report).
- Next: WS-B-S3 is drafted. A second fresh check of the posts against the paper, and of the newly added paper lines, is running.
