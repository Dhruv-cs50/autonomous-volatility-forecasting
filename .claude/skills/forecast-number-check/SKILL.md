---
name: forecast-number-check
description: Use before reporting, comparing or acting on any forecast result (a loss, a DM statistic, MCS membership, SPA p-value, VaR/ES score, or a percentage gain over HAR). Rules out the common ways a number measures something other than the forecaster.
---

# Forecast number check

A loss difference here is often 1-2%, inside the sampling error. Answer each question with evidence from the run (a
ledger line, a count, command output), not from reading the code.

## Before the run

- Write the sentence you expect to report, e.g. "HAR semi-log is in the 90% MCS for SPY h=5 under QLIKE, N trials".
- Write the result that would change a decision, and the noise floor (the DM/MCS spread across symbols and horizons).

## The questions

1. **Did it forecast?** Origins requested, scored, dropped and skipped (the ledger line has them). A large drop or
   skip count means the score is about a subset. Is the ledger line's dirty flag false?
2. **Why not double?** What limits the gain: one symbol, one horizon, one regime (March 2020), one loss? Show the split
   by symbol x horizon x loss and by year.
3. **What else could it be measuring?**
   - a leak (a feature or target reaching past the origin; run the truncation tests on any new feature);
   - calibration rather than information (does the Mincer-Zarnowitz-recalibrated HAR close the gap?);
   - a `_proxy` input, or the unadjusted-close distribution artefact (`has_distribution` dates);
   - a loss that favours one bias (MSE and QLIKE disagreeing is a sign).
4. **Is it bigger than the noise?** Report the confidence set, not a single winner. Two contestants both inside the MCS
   is no measurable difference.
5. **Does it reproduce?** Same tree (git sha in the ledger), same result; holds across neighbouring settings.
6. **How many tries does it carry?** The ledger's trial count goes with the number.

## Report

- Lead with the verdict: better, worse, no measurable difference, or inconclusive.
- One primary number with loss, symbol, horizon, period and trial count. Details go in a doc under `docs/`.
- Call it inconclusive when you couldn't check questions 1 or 3, and say which gap remains.

Adapted from pstack's `principle-explain-the-number` and `benchmark-checklist` (MIT, see `THIRD_PARTY_NOTICES.md`).
