# Holdout results: the one-time read

**Scored once, on 2026-12-14, against `docs/holdout-preregistration.md`.** The read is reveal attempt
2 of 2. The record is `data/holdout_access.jsonl`, `data/trials.jsonl` and `data/comparisons.jsonl`,
committed unedited at `fed9bca`. One correction to that record is erratum R237, at `50bee14`.

## Headline

**Champion under the registered rule: `gjr11_skewt`**, with QLIKE **-8.6349** on SPY at h=1 over
207 origins, with 564 trial lines on the ledger (414 registered and at read, plus this run's 150).
That is the lowest QLIKE among the five members of the 10% model confidence set:
`har_levels`, `har_semilog`, `gjr11_skewt`, `egarch11_skewt` and `har_levels_mz`.

**The machine named a different champion, and it was wrong.** The committed `reveal_complete` line
says `egarch11_skewt`. Its ranking looked up each member's QLIKE from the wrong configuration:
IWM h=1 for EGARCH, IWM h=66 for the other four. The record stays as written; R237
(`docs/superpowers/holdout-reveal-decisions.md`) is its correction. The fix and its tests are at
`50bee14`. No data was read again to make it.

**The lead is a ranking, not a significance claim.** Diebold-Mariano tests on SPY h=1 QLIKE
(207 origins; "headline" is the Harvey-corrected t, "Bartlett" the long-run-variance z):

| `gjr11_skewt` against | verdict at 5% | headline p | Bartlett p |
|---|---|---|---|
| `garch11_skewt` | `gjr11_skewt` significantly better | 0.0167 | 0.0097 |
| `random_walk` | `gjr11_skewt` significantly better | 0.0092 | 0.0048 |
| `har_levels` | no significant difference | 0.1668 | 0.1375 |
| `har_semilog` | no significant difference | 0.5064 | 0.4858 |
| `har_levels_mz` | no significant difference | 0.2044 | 0.1958 |
| `egarch11_skewt` | **withheld**: EGARCH's Monte Carlo error was never measured (R115) | — | — |

So `gjr11_skewt` cannot be told apart from the three HAR variants on this window. The
pre-registration (§3) counts that as a successful run: success was never defined as beating HAR.

**The two failed-run conditions this run can show did not occur:**

- every trial reached a ledger line: 150 lines, all on a clean tree;
- every figure here comes from a command (see "Reproducing").

§3's third condition, a leakage test that could not be shown failing, is about the plant rounds in
the phase decisions logs, not about this read.

## What was read, and how often

- **2 reveal attempts, 39 logged looks; the 2nd attempt completed.**
  - **Attempt 1** (reveal_id `2feb2438…`, code `98aaddd`) made one sealed look, at the raw SPY
    bars, then crashed on a vendor volume value of `'N/A'` dated 2026-04-20.
    - That string is the only holdout value it saw: no price, return or figure.
    - Nothing was scored and nothing past `dev_end` was written.
    - R236 records it and the fix, which makes columns no measure reads curate unparseable values
      to NaN.
  - **Attempt 2** (reveal_id `dac14714…`, code `82e0190`, clean tree) made 38 looks, all closed.
- **The pre-registration was verified at read time:** SHA-256 `c0a095ab…`, registering commit
  `65617ee`.
- **Trial ledger:** 414 lines registered and 414 at read (delta 0); 564 now, the 150 from this run
  added.
- **All trial ledgers together:** 462 at read and 612 now. The extra lines are the agent's 48 trials,
  which R139 keeps in their own files.
- **Comparisons:** 52 registered and 52 at read; 76 now.
- **Truncation equivalence** found every origin identical in all 12 symbol × horizon
  configurations (208, 204, 187 and 143 origins).

## Origins: six configurations are one short, in QLIKE only

The registered prediction was 208 / 204 / 187 / 143 usable origins at h = 1 / 5 / 22 / 66.

- **MSE matched the prediction everywhere.**
- **QLIKE came in one origin short in six configurations:**
  - SPY at every horizon (207 / 203 / 186 / 142);
  - QQQ at h=1 and h=5 (207 / 203).

**Why an origin drops.** QLIKE is undefined for a forecast ≤ 0. Where any contestant forecasts
that, the origin is dropped for every contestant, so the comparison stays paired
(`volab.walkforward.LOSS_DOMAIN` and `Evaluation.comparable`). Each affected trial line records
`dropped: 1`.

**Which contestant and which date caused it is not traced.** The code names two contestants that can
do this:
- `random_walk` forecasts zero after a session whose close did not move;
- `har_levels` can fit a negative variance.

This is not a sign of a leak: truncation equivalence held at every origin.

## Refusals, as registered

Each one prints in the leaderboard output; none is omitted below.

- **h=22:** the 10% set is refused (n_eff 8.5 < 20) and DM significance is withheld. The 25% set is
  claimed.
- **h=66:** both set sizes are refused (n_eff 2.2) and DM significance is withheld. The rows are
  reported anyway.
- **`egarch11_skewt`** runs at h=1 only (R114). Its Monte Carlo error was never measured on the
  evaluated series, so every DM verdict that involves it is withheld (R115).
- **SPA is not computed** (`benchmarks=()`). It was not on §2's claimed list.

## Losses

**Cell format:** `value (rank)`.
- The rank is within its column, lower is better.
- **★** marks a member of the 10% model confidence set; **☆** a member of the 25% set only, where
  the 10% set was refused.
- QLIKE is on the variance scale, `log f + r/f`. MSE is squared error in variance.
- Each value is a mean over the origins shown.

**`random_walk`'s large positive QLIKE comes from origins where its forecast sits far below the
realized variance**, which is what makes `r/f` explode. Where it still sits in a confidence set
(QQQ and IWM at h=1, for example), its loss differences are too noisy for the set to eliminate it.
That is not a sign that it forecasts well.

**Do not compare these figures with the development run.** The dev run used stride 5 and a different
window, so its columns do not line up with these (reveal design, "the registered table").

#### h=1, QLIKE

564 trial lines on the ledger (414 registered and at read, 150 from this run).

| model | SPY | QQQ | IWM |
|---|---|---|---|
| `har_levels` | -8.5867 (4) ★ | -7.6308 (4) ★ | -7.9557 (6) ★ |
| `har_semilog` | -8.5918 (3) ★ | -7.6824 (1) ★ | -7.9581 (5) ★ |
| `har_levels_mz` | -8.5590 (6) ★ | -7.5979 (6) ★ | -7.9658 (4) ★ |
| `random_walk` | 144.8997 (7) | 359.2060 (7) ★ | 843.4743 (7) ★ |
| `garch11_skewt` | -8.5658 (5) | -7.6378 (2) ★ | -7.9771 (3) ★ |
| `gjr11_skewt` | -8.6349 (1) ★ | -7.6289 (5) ★ | -7.9971 (1) ★ |
| `egarch11_skewt` | -8.6208 (2) ★ | -7.6367 (3) ★ | -7.9923 (2) ★ |
| origins | 207 | 207 | 208 |
| MCS 10% / 25% | 5/5 | 7/5 | 7/6 |

#### h=1, MSE

564 trial lines on the ledger (414 registered and at read, 150 from this run).

| model | SPY | QQQ | IWM |
|---|---|---|---|
| `har_levels` | 1.381e-08 (6) ★ | 8.484e-08 (5) ★ | 4.236e-08 (6) ★ |
| `har_semilog` | 1.305e-08 (3) ★ | 8.001e-08 (3) ★ | 4.069e-08 (4) ★ |
| `har_levels_mz` | 1.331e-08 (4) ★ | 8.583e-08 (6) ★ | 4.067e-08 (3) ★ |
| `random_walk` | 2.605e-08 (7) | 1.608e-07 (7) | 7.766e-08 (7) |
| `garch11_skewt` | 1.356e-08 (5) ★ | 8.212e-08 (4) ★ | 4.119e-08 (5) ★ |
| `gjr11_skewt` | 1.234e-08 (1) ★ | 7.933e-08 (1) ★ | 3.944e-08 (2) ★ |
| `egarch11_skewt` | 1.238e-08 (2) ★ | 7.981e-08 (2) ★ | 3.900e-08 (1) ★ |
| origins | 208 | 208 | 208 |
| MCS 10% / 25% | 6/6 | 6/4 | 6/5 |

#### h=5, QLIKE

564 trial lines on the ledger (414 registered and at read, 150 from this run).

| model | SPY | QQQ | IWM |
|---|---|---|---|
| `har_levels` | -6.9752 (2) ★ | -6.0839 (2) ★ | -6.3447 (4) |
| `har_semilog` | -6.9751 (3) ★ | -6.0972 (1) ★ | -6.3445 (5) ★ |
| `har_levels_mz` | -6.9335 (5) ★ | -6.0141 (5) | -6.3618 (3) ★ |
| `random_walk` | 99.5765 (6) | 2063.6717 (6) ★ | 522.8861 (6) ★ |
| `garch11_skewt` | -6.9626 (4) | -6.0502 (3) | -6.3691 (2) ★ |
| `gjr11_skewt` | -7.0152 (1) ★ | -6.0423 (4) ★ | -6.3785 (1) ★ |
| origins | 203 | 203 | 204 |
| MCS 10% / 25% | 4/4 | 4/4 | 5/5 |

#### h=5, MSE

564 trial lines on the ledger (414 registered and at read, 150 from this run).

| model | SPY | QQQ | IWM |
|---|---|---|---|
| `har_levels` | 9.116e-08 (5) ★ | 4.445e-07 (3) ★ | 2.736e-07 (5) |
| `har_semilog` | 7.956e-08 (2) ★ | 4.317e-07 (1) ★ | 2.371e-07 (4) ★ |
| `har_levels_mz` | 8.141e-08 (3) ★ | 5.655e-07 (5) ★ | 2.334e-07 (3) ★ |
| `random_walk` | 3.489e-07 (6) | 2.076e-06 (6) | 1.146e-06 (6) |
| `garch11_skewt` | 8.794e-08 (4) ★ | 4.941e-07 (4) ★ | 2.332e-07 (2) ★ |
| `gjr11_skewt` | 6.907e-08 (1) ★ | 4.421e-07 (2) ★ | 2.096e-07 (1) ★ |
| origins | 204 | 204 | 204 |
| MCS 10% / 25% | 5/4 | 5/4 | 4/4 |

#### h=22, QLIKE

564 trial lines on the ledger (414 registered and at read, 150 from this run).

| model | SPY | QQQ | IWM |
|---|---|---|---|
| `har_levels` | -5.3890 (4) | -4.5682 (2) | -4.8100 (4) ☆ |
| `har_semilog` | -5.4067 (3) ☆ | -4.5771 (1) ☆ | -4.8079 (5) ☆ |
| `har_levels_mz` | -5.4167 (1) ☆ | -4.4501 (5) | -4.8334 (3) ☆ |
| `random_walk` | 132.1530 (6) | 4164.0765 (6) | 737.7105 (6) ☆ |
| `garch11_skewt` | -5.4084 (2) ☆ | -4.5231 (3) | -4.8521 (1) ☆ |
| `gjr11_skewt` | -5.3773 (5) ☆ | -4.4757 (4) | -4.8412 (2) ☆ |
| origins | 186 | 187 | 187 |
| MCS 10% / 25% | refused/4 | refused/1 | refused/6 |

#### h=22, MSE

564 trial lines on the ledger (414 registered and at read, 150 from this run).

| model | SPY | QQQ | IWM |
|---|---|---|---|
| `har_levels` | 1.580e-06 (3) | 3.954e-06 (2) | 3.089e-06 (5) ☆ |
| `har_semilog` | 1.216e-06 (2) ☆ | 3.478e-06 (1) ☆ | 2.831e-06 (4) ☆ |
| `har_levels_mz` | 7.636e-07 (1) ☆ | 7.177e-06 (3) | 2.247e-06 (1) ☆ |
| `random_walk` | 7.004e-06 (6) | 3.887e-05 (6) | 2.134e-05 (6) |
| `garch11_skewt` | 1.712e-06 (4) | 7.705e-06 (4) | 2.410e-06 (2) ☆ |
| `gjr11_skewt` | 2.595e-06 (5) | 1.136e-05 (5) | 2.571e-06 (3) ☆ |
| origins | 187 | 187 | 187 |
| MCS 10% / 25% | refused/2 | refused/1 | refused/5 |

#### h=66, QLIKE

564 trial lines on the ledger (414 registered and at read, 150 from this run).

| model | SPY | QQQ | IWM |
|---|---|---|---|
| `har_levels` | -4.1978 (3) | -3.3689 (2) | -3.6438 (4) |
| `har_semilog` | -4.2072 (2) | -3.3694 (1) | -3.6457 (3) |
| `har_levels_mz` | -4.2550 (1) | -3.2136 (4) | -3.6892 (1) |
| `random_walk` | 195.6964 (6) | 5285.8745 (6) | 930.2589 (6) |
| `garch11_skewt` | -4.1445 (4) | -3.2851 (3) | -3.6560 (2) |
| `gjr11_skewt` | -3.8271 (5) | -3.1014 (5) | -3.6224 (5) |
| origins | 142 | 143 | 143 |
| MCS 10% / 25% | refused/refused | refused/refused | refused/refused |

#### h=66, MSE

564 trial lines on the ledger (414 registered and at read, 150 from this run).

| model | SPY | QQQ | IWM |
|---|---|---|---|
| `har_levels` | 1.444e-05 (3) | 1.221e-05 (2) | 3.149e-05 (4) |
| `har_semilog` | 1.296e-05 (2) | 1.193e-05 (1) | 3.017e-05 (2) |
| `har_levels_mz` | 3.911e-06 (1) | 3.595e-05 (3) | 1.578e-05 (1) |
| `random_walk` | 7.184e-05 (5) | 3.757e-04 (5) | 2.343e-04 (6) |
| `garch11_skewt` | 2.974e-05 (4) | 1.001e-04 (4) | 3.143e-05 (3) |
| `gjr11_skewt` | 1.592e-04 (6) | 4.380e-04 (6) | 4.814e-05 (5) |
| origins | 143 | 143 | 143 |
| MCS 10% / 25% | refused/refused | refused/refused | refused/refused |

## Reproducing

Every figure above comes from the committed ledgers, and everything below is read-only:

- **`python -m volab.leaderboard`** prints every contestant, every confidence set and every DM pair.
  This run is the section headed `run 2026-12-14T22:31:36.544078+00:00 sha 82e0190f`. The loss
  tables above come from the same trial lines; it prints them rounded.
- **The loss tables are generated by the script below**, run from the repository root as
  `python3 tables.py .`. It asserts that it found this run's 150 trials and 24 comparisons:

```python
"""Emit the Phase 6 results tables from the committed ledgers (read-only)."""
import json, sys
root = sys.argv[1]  # the repository root
AT = "2026-12-14T22:31:36.544078+00:00"
ALL = [json.loads(line) for line in open(f"{root}/data/trials.jsonl")]
T = [t for t in ALL if t["at"] == AT]
C = {(c["symbol"], c["horizon"], c["loss"]): c for c in map(json.loads, open(f"{root}/data/comparisons.jsonl")) if c["at"] == AT}
assert len(T) == 150 and len(C) == 24
MODELS = ["har_levels", "har_semilog", "har_levels_mz", "random_walk", "garch11_skewt", "gjr11_skewt", "egarch11_skewt"]
SYMS = ["SPY", "QQQ", "IWM"]
def fmt(loss, v):
    return f"{v:.4f}" if loss == "qlike" else f"{v:.3e}"
for h in (1, 5, 22, 66):
    for loss in ("qlike", "mse"):
        print(f"\n#### h={h}, {loss.upper()}\n")
        print(f"{len(ALL)} trial lines on the ledger (414 registered and at read, {len(T)} from this run).\n")
        print("| model | " + " | ".join(SYMS) + " |")
        print("|---|" + "---|" * len(SYMS))
        cells = {}
        for s in SYMS:
            rows = sorted((t for t in T if (t["symbol"], t["horizon"], t["loss"]) == (s, h, loss)), key=lambda t: t["value"])
            m10, m25 = (C[(s, h, loss)]["mcs"]["sizes"][a] for a in ("0.1", "0.25"))
            for rank, t in enumerate(rows, 1):
                star = " ★" if t["model"] in m10.get("members", ()) else " ☆" if t["model"] in m25.get("members", ()) else ""
                cells[(t["model"], s)] = f"{fmt(loss, t['value'])} ({rank}){star}"
        for m in MODELS:
            if any((m, s) in cells for s in SYMS):
                print(f"| `{m}` | " + " | ".join(cells.get((m, s), "—") for s in SYMS) + " |")
        print("| origins | " + " | ".join(str(C[(s, h, loss)]["origins"]) for s in SYMS) + " |")
        print("| MCS 10% / 25% | " + " | ".join(
            "/".join("refused" if "refused" in C[(s, h, loss)]["mcs"]["sizes"][a] else str(len(C[(s, h, loss)]["mcs"]["sizes"][a]["members"])) for a in ("0.1", "0.25"))
            for s in SYMS) + " |")
```

- **`git show fed9bca:data/holdout_access.jsonl`** gives the audit log.
  - The look counts are its `look_open` lines, per reveal_id.
  - The `reveal_complete` line carries the trial and comparison counts, and the champion block
    that R237 corrects.

## What this does not show

- **No significance at 1 or 3 months.** h=22 and h=66 refuse it by rule, so the rankings there are
  orderings and nothing more.
- **No claim about `egarch11_skewt`** beyond its losses.
- **One window:** 209 sessions of 2026. Nothing here says how the ranking holds in another period. The live forward record is a
  separate instrument with its own log.
- **Phase 3's contestants are not in this window.** A later contestant gets a later, separately
  registered read.
