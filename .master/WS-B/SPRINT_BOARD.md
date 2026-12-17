# WS-B Sprint 1: paper and LinkedIn drafts  |  Status: At risk (push blocked)

Base: `agent/finish` at `20d4055`. Branch `agent/ws-b-drafts`, worktree `../vol-lab-ws-b`.
Owned: `docs/paper.md`, `docs/paper/`, `.master/WS-B/`, and `linkedin-posts-softened.md` on the Desktop (outside git).

| ID | Story | Owner | Depends on | Acceptance | Status |
|----|-------|-------|------------|------------|--------|
| WS-B-S1 (F3-02) | Draft `docs/paper.md` from the committed record, every number cited; F1-05d placeholder | manager (writer) | none | complete draft; every number names a committed file; `docs/paper/ledger_counts.py` reproduces the ledger counts | done (commit "WS-B-S1") |
| WS-B-S2 | Number check by a fresh reviewer; fix findings | reviewer subagent, then manager | S1 | every finding fixed or answered | done (commit "WS-B-S2") |
| WS-B-S3 (F3-03) | Softened LinkedIn posts, each claim backed by the paper | manager (writer) | S2 | file written outside git; claims matched to paper | done (commit "WS-B-S3"; Desktop file outside git) |
| WS-B-S4 | PR from `agent/ws-b-drafts` to `main`, not merged | manager | S2 | PR open, link in DONE report | blocked: `git push` denied by auto mode; needs Dhruv's approval |

## Risks and blockers
- `docs/leak-plant-round.md` changes when F1-05d lands: the paper pins its citations to `20d4055` and leaves a placeholder.
- A PR to `main` from this branch carries all of `agent/finish`'s unmerged commits: say so in the PR body.
