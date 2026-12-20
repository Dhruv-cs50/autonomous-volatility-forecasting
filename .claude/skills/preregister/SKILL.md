---
name: preregister
description: Use when writing a pre-registration for anything that will be scored on held-out data, or for a new planted-leak round. Adds a decisions table, decoys and a freeze hash to the format of docs/holdout-preregistration.md.
---

# Pre-register

Match the layout of `docs/holdout-preregistration.md`: contestants, losses and the ledger's line count are fixed before
the window is scored, and the registration binds from its commit. Add these three sections.

## 1. Decisions

One line per way the result can come out, each with a different action, for example:

```
- if the candidate is in the MCS and HAR is not: offer it to breakout-desk's risk layer behind a paper forward test
- if both are in the MCS: keep HAR (simpler); record the candidate as "no measurable difference"
- if the candidate is excluded: close it; note the shared premise for the attack-the-premise check
```

If two outcomes lead to the same action, the look can't change anything. Say why it is still worth spending.

## 2. Decoys

Run on development data only, before the real look:

- a **planted leak**, in the style of `docs/leak-plant-round.md`: the harness must refuse it or the truncation tests
  must fail;
- a **noise contestant** (HAR plus a random feature, for example): it must not beat HAR beyond the MCS noise. If it
  does, the comparison has a gap.

Record each decoy's command and result, and say whether decoy runs add ledger lines.

## 3. Freeze

```bash
git add docs/<file> && git commit -m "Pre-register <slug>"
sha256sum docs/<file>
```

Record the commit and the hash wherever the look is logged. Any change after the look starts is a new registration and
a new, counted look.

Ideas adapted from gstack's `eval-plan` (MIT, see `THIRD_PARTY_NOTICES.md`).
