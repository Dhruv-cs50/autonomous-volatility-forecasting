---
name: break-the-harness
description: Use before a held-out look, or when asked to stress-test, challenge or find leaks in a change to the harness, a feature or a contestant. Findings count only when a run proves them.
---

# Break the harness

Report findings; do not fix them in the same pass.

## Frame

Scope: what the user names, else the branch diff from `main`. Restate the intent in two sentences.

## Attack

Start a fresh subagent with only the scope, the intent and this brief:

> Break this change. Prove each finding with a run against the real code: a failing test or a short script, and its
> output. Never read past `dev_end` or touch sealed data; use fixtures and development data. Look for:
> - a feature, target or contestant input that reaches past its origin (truncation equivalence must stay byte-exact);
> - a read path around `store.py`, or an import the discipline tests miss;
> - ledger lines not appended for a configuration, or appended twice;
> - a comparison or evaluator scoring contestants on different sets of origins;
> - a gap between the pre-registration and what the code will do.
> Report a title, the exact command, its output, and the output the intent requires. Leave out anything you didn't
> run. "No findings" is a valid result.

## Verify

Rerun each command yourself. Keep a finding when the output shows the failure and it would change a result or a claim.
Merge findings with one cause.

## Output

A doc under `docs/` with the intent, the verified findings (command, output, why it matters) or "no verified
findings", the count dropped and why, and the limit: the reviewer is the same model family as the author. That limit is
why `docs/leak-plant-round.md` also used a separately briefed agent.

Adapted from pstack's `interrogate` (MIT, see `THIRD_PARTY_NOTICES.md`).
