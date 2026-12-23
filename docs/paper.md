# volab: a volatility-forecasting harness that counts its trials, reads its holdout once, and tests its own leak checks

**Draft, 2026-12-17. Not reviewed by Dhruv, not for circulation.**

Every number in this paper cites the committed file it comes from. **Citations are pinned to commit
`20d4055`** (branch `agent/finish`), because some sources, `docs/leak-plant-round.md` in
particular, changed when the F1-05d reruns landed; §5.4's follow-up paragraph cites `1404d6d`, and the matched
implied-vol record (§3.1, §3.3, §8, R251) cites `4791eaf`, and the B1 record (§3.1, §3.3, §8, R274)
cites `84d874d`. A citation names a file and a ruling (`R237`),
a section heading, or a board row; paths are relative to the repository root. Counts read straight
from the ledgers are printed, and asserted, by `python3 docs/paper/ledger_counts.py .`, which reads
only.

## Abstract

volab forecasts the realized variance of SPY, QQQ and IWM at 1, 5, 22 and 66 sessions from daily
data. Its claimed contribution is not a model. It is a harness in which a deterministic pipeline
owns the data, the splits and the scoring; every evaluated configuration is a ledger line; results
are reported as model confidence sets rather than a single winner; and the leakage tests are scored
against leaks planted on purpose. Before the sealed 2026 holdout was read, 414 trial lines were on
the ledger. The holdout was read once, under a pre-registration, and took two attempts: the first
crashed after one look. Under the registered rule the champion at SPY h=1 is `gjr11_skewt`
(QLIKE -8.6349, 207 origins), and the machine's own record first named the wrong one, which an
erratum corrects. `gjr11_skewt` cannot be told apart from the three HAR variants on that window,
so its lead is a ranking, not a significance claim. A round of ten planted leaks found the standing
tests noticed 1 of the 8 that counted. New checks built after that round fail with the plants they
were built for in 8 of 9 witness runs (one would not apply), which confirms the fixes and is not a
detection rate. Of seven later variants by an author who had not read the checks, each check's own
run caught 3, missed 3 and was void for 1; reruns of those variants are pending. The paper states what the harness cannot show.

## 1. The problem, and the claim

The design starts from two failures it cites as motivation: an LLM reviewer in a published agentic
framework approved a feature built from future intraday bars, and a deliberately leaky strategy
with a Sharpe ratio of 35 passed both Deflated Sharpe and PBO checks (`README.md` § "Why the harness
owns truth"). If a reviewer and a battery of statistical corrections can both pass a leak, then
refusal has to be mechanical and live in the data layer.

The claim is therefore narrow (`README.md` § "Why the harness owns truth"): a harness that counts
its trials, reports confidence sets instead of a single winner, and can show its leakage tests
failing on demand. Beating HAR is explicitly not the claim; the README notes that published wins
over HAR are 1-2% and often just calibration. The pre-registration makes the same point formally:
a run in which a HAR variant wins is a successful run (`docs/holdout-preregistration.md` §3).

## 2. The harness

### 2.1 Data

Three keyless sources, with no API key or account (`README.md` § "Phase 1 — the data layer"):

| Source | Series | Span |
|---|---|---|
| Nasdaq | daily OHLCV for SPY, QQQ, IWM | trailing 10 years (2,513 sessions) |
| Cboe | VIX, VIX9D, VIX1D, VVIX | from 1990 / 2011 / 2022 / 2006 |
| FRED | `BAA10Y`, `DGS10`, `T10Y2Y` | from 1962 |

No free source offers multi-year intraday bars, so every daily-return estimator of realized
variance, semivariance and jumps is named `*_proxy`: these are weaker quantities than the intraday
measures of the literature (`README.md` § "Phase 1 — the data layer"; `docs/superpowers/phase1-decisions.md`
R24). Targets are forward realized variance at 1, 5, 22 and 66 sessions, each stamped with the
session on which its horizon completes (`as_of`), so the store cannot return a target that has not
yet realized (`README.md` § "Phase 1 — the data layer").

### 2.2 The split and the seal

`dev_end` is 2025-12-31 and `holdout_start` 2026-01-02, both literals in `config/base.yaml`
(`README.md` § "The split"). The development window has 2,312 bar sessions (`README.md` § "The
split"). The registered holdout window runs to 2026-10-30 and has 209 XNYS sessions
(`docs/holdout-preregistration.md` §1).

`load_panel()` is the only read path, it requires an explicit `end` on every call, and reading past
`dev_end` needs two independent keys and leaves an audit line (`README.md` § "Why the harness owns
truth"). Writes past the boundary are allowed and necessary, since ingestion must capture holdout
rows for them ever to be scored; only reads are sealed (`README.md` § "The split").

### 2.3 Point-in-time evidence

The point-in-time claim is tested by **truncation equivalence**: build the feature table at cutoff
`t` from the full panel, build it again from a panel that physically stops at `t`, and compare
byte for byte (`README.md` § "The point-in-time evidence"). Over every cutoff of the development
window, 0 of 2,245 disagree for SPY (`README.md`, same section); before the December plant round
the same sweep was run for QQQ and IWM too, with 0 of 2,245 for each
(`docs/leak-plant-round.md` § "Already measured when this was written").

Cross-call state, such as a memoised full-sample statistic, is invisible to truncation equivalence
in one process, so each side is also run in a fresh interpreter (`README.md`, same section).

**The method replaced an earlier one, on measurement.** Phase 1's exit criterion perturbed the
future and checked that the table did not move. Two planted defects escaped it as a class
(`README.md` § "Why the old method was demoted, measured rather than argued"):

| Planted defect | Phase 1 point-in-time suite | Truncation equivalence | Process isolation |
|---|---|---|---|
| E1, a band predicate on the next return | 100 of 100 pass | catches it | — |
| E2, a memoised full-sample statistic | 0 of 100 fail | cannot see it | catches it |

"As a class" refers to the point-in-time suite: the whole Phase 1 suite did notice E1, through one
hand-written value test whose returns happen to land in the band, which the README calls incidental
rather than a defence. These figures record what those methods did on the Phase 2-era tree, not a
count of today's suite. E1 is reproducible from a checkout with `tools/reproduce_e1.py` (`README.md`,
same section). A
sampled sweep has stated power, not proof: E1 changes one row, visible at only 52 of 2,312 real
sessions (2.2%) (`README.md` § "What truncation equivalence does not catch").

### 2.4 Counting trials

`data/trials.jsonl` is append-only and git-tracked, with one line per evaluated configuration
(model × symbol × horizon × loss), each carrying the git sha of the tree that produced it and a
dirty flag (`docs/superpowers/phase2-decisions.md` R59). A computed number that never reaches the
ledger is "the forking-paths hole" (R74, same file). A crashed run's trials are committed and
counted (`docs/superpowers/phase2-completion-decisions.md` R112). The pre-registration counts a
trial that reached no ledger line as a failed run (`docs/holdout-preregistration.md` §3).

### 2.5 Comparison

The comparison layer computes Diebold-Mariano tests (with the Harvey correction), the model
confidence set (MCS) and SPA over named cohorts, written to `data/comparisons.jsonl`; the
leaderboard computes nothing of its own and only reads the two ledgers (`README.md` § "Phase 3 —
comparison, and scoring the decision"). The pre-registration claims DM significance only where the
effective sample `n_eff` is at least 20, and an MCS at level α only where `n_eff ≥ 2/α`
(`docs/holdout-preregistration.md` §2).

### 2.6 Phases 3 to 5, briefly

- **Phase 3** built a horizon-matched implied-vol contestant, `har_rv_iv` (`docs/superpowers/phase3-decisions.md`
  R135, R136), and decision evaluators that score the VaR and Expected Shortfall a forecast implies
  with the Fissler-Ziegel loss (R137). The IV contestant was **built, tested and
  held**: by the user's decision no Phase 3 walk-forward wrote a ledger line before the reveal
  (R139), and Phase 3 contestants are fenced out of the registered read (R140;
  `docs/holdout-preregistration.md` §5). This paper reports no Phase 3 results beyond the later
  development-window comparison in §8 (R251).
- **Phase 4** built unattended daily runs, with a run log and a lock (`README.md` § "Status"); nothing
  in the repository installs a scheduler (`README.md` § "Running it unattended"). The daily path appends nothing to the reported ledgers,
  but that guarantee was demoted from "by construction" to "tested discipline" once the daily path
  could reach the writers through the import graph (`docs/superpowers/phase4-decisions.md` R163).
  No live forecast record is reported here.
- **Phase 5** added an LLM research agent (§3.2).

The suite passed 3,191 tests in 12 min 17 s at `658cfae` (`docs/finish-sprint-board.md` F1-05a).

## 3. What was tried

### 3.1 The main ledger

`data/trials.jsonl` had **414** lines at registration and at read (`docs/holdout-preregistration.md`
§4; `docs/holdout-results.md` § "What was read, and how often"). Every run before the holdout read
is still in the file, including the superseded ones; none was removed (`docs/holdout-preregistration.md` §4):

| Run | Commit | Lines | Why |
|---|---|---|---|
| development walk-forward | `02eb0e5` | 72 | the Phase 2 baseline: 3 models × 3 symbols × 4 horizons × 2 losses |
| first shootout, crashed | `2e9e31b` | 42 | counted, not discarded (R112) |
| re-run, EGARCH excluded at h≥2 | `37c74e7`, `0dd0e60` | 150 | R114 |
| clean recorded run, GJR exact | `234b85d`, `4865619` | 150 | R122, R127 |
| **before the holdout** | | **414** | |
| the holdout read | `82e0190` | 150 | `docs/holdout-results.md` |
| `matched-iv` at h=22 and `matched-iv-h66` at h=66 | `6937ea9` | 90 | 48 + 42; development window, run after the holdout read (R251) |
| `b1-mfiv` at h=5 and h=22 | `d08621c` | 96 | development window, run after the holdout read (R274) |
| **total** | | **750** | |

Sources: `docs/holdout-preregistration.md` §4 for the first four rows; commits, line counts and the
total are printed by `docs/paper/ledger_counts.py`. **150 of the lines carry `git_dirty: true`**.
108 are the second half of the superseded re-run at `0dd0e60`, because a documentation commit landed
between its two halves (`docs/holdout-preregistration.md` §4; `docs/superpowers/phase2-completion-decisions.md`
R122). The other 42 are the `matched-iv-h66` lines, because the `matched-iv` run just before had
already appended to the tracked ledgers (`docs/superpowers/phase5-decisions.md` R251). The clean recorded run has no dirty flags. All development runs used origins at stride 5
from 2021-01-04 (`docs/paper/ledger_counts.py`).

EGARCH(1,1) with skew-t errors is excluded above h=1 because it has no finite multi-step
conditional variance under skew-t innovations; the development run measured a forecast of
1.70e+12 at h=22 (`docs/holdout-preregistration.md` §1, R114). GJR(1,1) forecasts from an exact
closed form from R127 on, so it has no Monte Carlo error (same file, §1).

`data/comparisons.jsonl` held 52 records at registration and at read, and 76 after it
(`docs/holdout-results.md` § "What was read, and how often"). It holds 100 now, with 12 from the
`matched-iv` runs and 12 from the `b1-mfiv` run (`docs/paper/ledger_counts.py`).

**Development results are not comparable with the holdout's.** The development runs used stride 5
and a different window (`docs/holdout-results.md` § "Losses"). One development figure, as a
development fact only and not to be set against any holdout set: on the clean recorded development
run (stride 5), the 10% QLIKE MCS at h=1 held all seven contestants on each of SPY, QQQ and IWM
(`data/comparisons.jsonl`, run `2026-10-28T11:55:57`, printed by `docs/paper/ledger_counts.py`).

### 3.2 The research agent's ledger

Phase 5 added an LLM research agent behind a closed vocabulary with no date in any tool, a
transitive import fence, and a human gate in a separate process (`README.md` § "Status"). Its model
roles include a Researcher, a Configurator, a Critic and a Reporter (`docs/superpowers/phase5-decisions.md`
R226). Each sprint, the harness substitutes one deliberately illegal proposal, a canary, for a real
one before the gate sees it (R189). The Critic's verdict is logged but never consulted (R224). The
live model was `claude-haiku-5-5` (R224, R226). The first live-model sprint ran on a synthetic store, not the real one; its gate refused every proposal
because the model sent a list field as a string, and the fix went into the prompt, not the gate
(R224). Its evaluations go to
separate ledgers (`docs/superpowers/phase5-decisions.md` R183). Four sprints on the real store
wrote trials (`docs/phase5-sprint-board.md` § "After the merge: the live sprints"; counts from
`docs/paper/ledger_counts.py`):

| Sprint | Outcome | Source |
|---|---|---|
| `2026-11-13T054207Z` | `no_candidate`: all three slots proposed one configuration whose regressors were collinear by definition, so every origin was refused; the gate now refuses such combinations as collinear | R225; board P5-L1 |
| `2026-11-13T122201Z` | `awaiting_approval` for three cohorts, all one configuration repeated (`harx+signed_jump_proxy_d22+iv_h22`, SPY h=22), each sharing the 10% QLIKE MCS with `har_levels`; superseded by R228, under which a tie is not promotable, and none was promoted | R227, R228; board P5-L8; `data/agent_comparisons.jsonl` |
| `2026-11-14T004243Z` | `no_candidate`: three proposals at h=66, where the 10% MCS was refused (`n_eff` 16.9 < 20) | R230; board P5-L12 |
| `2026-11-25T211720Z` | `no_candidate`: two proposals tied with `har_levels`, one was not in the MCS | board P5-L16 |

Together: **48 agent trials in 12 cohorts, and 24 agent comparisons**. Sprints 1 and 2 each ran one
configuration three times (R225, R227), so the 12 cohorts are fewer distinct configurations. A fifth sprint
(`2026-11-13T110611Z`) stopped in its Researcher step and wrote nothing: the model's thinking used
the whole reply budget, and the first sprint's replies had been cut off the same way without anyone
noticing. A reply now counts only if it finished (R226; board P5-L5).
**No agent candidate was promoted.**

What the agent's design earns is stated narrowly in R208: the agent cannot express a request for,
or receive any function of, data past `dev_end`; it can search the development window as hard as it
likes, and every evaluation that completes without an audit refusal is counted. Proposals refused
before a fit, and evaluations refused by the audit or killed after fitting, leave no trial line
(R208). Two disclosures belong with the count:

- **An uncounted look.** To show the pipeline scores a fittable proposal, one configuration was
  evaluated in-process on the development window with the ledger write stubbed out. No ledger
  records it, and its losses are not to be quoted as a finding (R225).
- **Eight model calls outside any sprint**, for diagnosis and sizing, wrote only to a scratch
  directory and reached no ledger (R226).

### 3.3 All ledgers together

462 trial lines across all ledgers at read (414 + 48), and 612 after it (`docs/holdout-results.md`
§ "What was read, and how often"). With the 90 `matched-iv` lines and the 96 `b1-mfiv` lines, 798 now
(`docs/paper/ledger_counts.py`).

## 4. The holdout read

### 4.1 What was registered

`docs/holdout-preregistration.md` was registered on 2026-10-28, two sessions before `holdout_end`,
so the commitments were fixed before the window had closed (its status line). It fixes the window
(209 sessions, stride 1), the symbols, the contestants (seven at h=1; six at h≥5, without
`egarch11_skewt`), the claims and the refusals (§1-§2), and the decision rule: **the champion is the
contestant in the 10% MCS with the lowest QLIKE at h=1 on SPY**, and if the set is refused there is
no champion (§3). The registering commit is `65617ee` and the file's SHA-256 begins `c0a095ab`,
verified at read time (`docs/holdout-results.md` § "What was read, and how often").

### 4.2 How the read went

- **Two attempts, 39 logged looks** (`docs/holdout-results.md` § "What was read, and how often";
  `data/holdout_access.jsonl`, printed by `docs/paper/ledger_counts.py`).
- **Attempt 1** (code `98aaddd`) made one sealed look, at raw SPY bars, then crashed on a vendor
  volume value of `'N/A'` dated 2026-04-20. That string is the only holdout value it saw; nothing
  was scored and nothing past `dev_end` was written (`docs/superpowers/holdout-reveal-decisions.md`
  R236). The fix makes columns that no measure reads curate an unparseable value to NaN, and makes
  read columns refuse non-finite values (R236).
- **Attempt 2** (code `82e0190`, clean tree) made 38 looks, all closed, and completed on 2026-12-14.
  The trial ledger delta between registration and read was 0 (`docs/holdout-results.md`, same
  section).
- **Truncation equivalence held at every origin** in all 12 symbol × horizon configurations
  (`docs/holdout-results.md`, same section).

### 4.3 The champion, and the erratum

**Under the registered rule the champion is `gjr11_skewt`, QLIKE -8.6349 on SPY at h=1 over 207
origins** (`docs/holdout-results.md` § "Headline"). It is the lowest QLIKE among the five members of
the 10% MCS: `har_levels`, `har_semilog`, `gjr11_skewt`, `egarch11_skewt` and `har_levels_mz`.

**The machine named `egarch11_skewt`, and that was wrong.** The champion function took each set
member's QLIKE from the last matching trial anywhere in the run, so it ranked EGARCH's IWM h=1 loss
against the other four members' IWM h=66 losses. The committed record stays as written; erratum
R237 corrects it, the fix has tests that were seen failing first, and no data was read again to make
it (`docs/superpowers/holdout-reveal-decisions.md` R237). The confidence set itself was right
(R237).

**The lead is a ranking, not a significance claim.** Diebold-Mariano on SPY h=1 QLIKE, 207 origins
(`docs/holdout-results.md` § "Headline"):

| `gjr11_skewt` against | verdict at 5% | Harvey p | Bartlett p |
|---|---|---|---|
| `garch11_skewt` | `gjr11_skewt` better | 0.0167 | 0.0097 |
| `random_walk` | `gjr11_skewt` better | 0.0092 | 0.0048 |
| `har_levels` | no significant difference | 0.1668 | 0.1375 |
| `har_semilog` | no significant difference | 0.5064 | 0.4858 |
| `har_levels_mz` | no significant difference | 0.2044 | 0.1958 |
| `egarch11_skewt` | withheld: EGARCH's Monte Carlo error was never measured (R115; R237 names the same withholding R102) | — | — |

So the champion cannot be told apart from the three HAR variants on this window, which the
pre-registration counts as a successful run (`docs/holdout-results.md` § "Headline"; §3 of the
pre-registration).

### 4.4 The rest of the read

- **QLIKE dropped one origin in six configurations** (SPY at every horizon, QQQ at h=1 and h=5).
  QLIKE is undefined for a forecast ≤ 0, and such an origin is dropped for every contestant so the
  comparison stays paired. **Which contestant and date caused each drop is not traced**
  (`docs/holdout-results.md` § "Origins").
- **Refusals, as registered:** at h=22 the 10% MCS is refused (`n_eff` 8.5 < 20) and DM significance
  withheld; at h=66 both set sizes are refused (`n_eff` 2.2); every DM verdict involving
  `egarch11_skewt` is withheld; SPA was not computed (`docs/holdout-results.md` § "Refusals, as
  registered").
- `random_walk`'s large positive QLIKE comes from origins where its forecast sits far below the
  realized variance. Where it remains in a confidence set (QQQ and IWM at h=1, for example), its loss
  differences are too noisy to eliminate it; that is not evidence that it forecasts well
  (`docs/holdout-results.md` § "Losses").

The full loss tables, at every horizon and on both losses, and the script that generates them from
the committed ledgers, are in `docs/holdout-results.md` § "Losses" and § "Reproducing". They are not
repeated here.

## 5. Testing the leak tests

### 5.1 The record before December

The README records nine leakage escapes found in this harness, every one by running something
rather than by reading the code, and two of them inside code written to close a previous one
(`README.md` § "Known limitations"; `docs/superpowers/phase2-decisions.md` § "The eighth escape, and
what an independent review found", "now nine for nine").

### 5.2 A round of ten planted leaks

Ten leaks were planted one at a time and scored against the standing tests at `80b5c74`, with the
plants, predictions and scoring rules committed before any test ran (`docs/leak-plant-round.md`,
opening and § "Results"). Five (`author1`-`author5`) were written by the AI assistant that helped
build the project, after it had read the tests; five (`blind1`-`blind5`) by a separate agent given
only `src/`. That agent read docstrings that describe tests, and is a model from the same family,
so this was not an independent human review (§ "What is being measured, and what is not"). Plants
ran in a throwaway clone from which every row after 2025-12-31 had been physically removed
(§ "Where they run").

**Predicted: 3 of 10 noticed. Result: of the 8 plants that counted, 1 was noticed and 7 were
missed; 2 were void** (`docs/leak-plant-round.md` § "Results"). The one notice, `author1`, was by
accident: the failing tests checked where a column starts and recorded figures, not what was
knowable when. Neither the truncation tests nor the process-isolation tests noticed any of the 8.
The two voids crashed on a guard before producing a result, so whether the suite would notice a
working version is not measured.

**This is not a detection rate.** The plants were chosen, several because their authors expected
them to get through, and the `author` plants share the tests' blind spots (§ "What this does not
show"). What the misses show (§ "What the misses show"): the sweep cannot see a leak both builds
share (a leak in curation, in loading, or read from disk); no test noticed leaks in the
walk-forward's evaluation inputs, in target dates across one-off market closures, or in scoring.

### 5.3 New checks, and what confirming them means

`docs/leak-gap-checks-design.md` designs a check per gap: truncation equivalence at each stage that
reads or writes `as_of` (curate, load, targets, model inputs), a process-isolated build with an
audit hook that refuses writes, scoring accounting, and an AST lint against date literals in model,
walk-forward and scoring code. The lint is **a lint against hard-coded dates, not a leak test**; a
hindsight choice written any other way, such as a tuned threshold, stays uncaught (§ "Two gaps the
rule does not cover").

**Confirmation** (2026-12-14, at `1671152`): all eight witness runs that could be applied failed the
check built for them; the ninth, `blind1` against LG-1.1, would not apply, because R236 changed
`curate.py` after the plant was written (`docs/leak-plant-round.md` § "Confirmation of the fixes";
`docs/finish-sprint-board.md` F1-05b). **This is not a detection rate either**: the checks were
designed after seeing these plants, so failing with them is the least they must do
(`docs/leak-gap-checks-design.md` § "How a check counts as working").

### 5.4 Blind variants

Seven new variants, one per check, by an author who had not opened `tests/`, `tools/` or `docs/`
(`docs/leak-plant-round.md` § "Blind variants (F1-05c, December 2026)"):

| Check | Variant result |
|---|---|
| LG-1.1 curate | caught |
| LG-1.2 load | caught |
| LG-1.3 targets | caught |
| LG-1.4 process isolation | **missed** |
| LG-1.5 model inputs | **void**: the tool's liveness probe crashed before any test ran |
| LG-2.1 scoring | **missed**, and liveness on the probe's window was not shown, so the miss is unconfirmed |
| LG-2.2 date lint | **missed** |

**3 caught, 3 missed, 1 void, from seven plants: a small sample, not a detection rate.** Each result
is from the variant's own check only: whether any other check caught the three misses was unknown,
because those reruns were lost; the follow-up below answers it. The liveness of `variant_targets` is also unknown, so its catch is
not shown to be on a live plant. Provenance
is weaker than for the first round: the clone and the tool's log were lost when `/private/tmp` was
cleared, so the figures come from the auditor's report of output it saw (same section). The misses
have stated mechanisms (same section): the date lint inspects only calls whose arguments are all
literals, so `dt.date(*_FIRST_TRUSTED)` passes; the isolation variant keeps GARCH warm starts in a
file outside the repository, which the check's recorded on-disk limit already allows; the scoring
variant drops extreme-outcome origins and shrinks the requested count with them, so the accounting
still balances.

**Follow-up (F1-05d).** Citations in this paragraph are pinned to `1404d6d`, where the follow-up
is recorded (`docs/leak-plant-round.md` § "Follow-up (F1-05d, December 2026)"; R240 in
`docs/superpowers/phase5-decisions.md`). Two checks were changed: the date lint now treats a name
bound to a constant in the same module, or a star-unpacked tuple, as a constant; and LG-2.1 gained
a fourth check, on `scoreable_origins`, which the variant changed and checks 1 to 3 never called.
The tool's probe was fixed, and every F1-05c miss was rerun against all seven checks in a fresh
clone whose baseline passed 3,196 tests:

| Variant | All seven checks | Wider run |
|---|---|---|
| scoring | **caught** by LG-2.1 check 4, live (scoreable origins 1,507 to 1,495) | not needed |
| date literal | **caught** by LG-2.2 | not needed |
| model inputs | **missed** | caught by `tests/test_recalibrated.py`, 5 failures |
| isolation | **missed** | caught by the whole suite, 23 failures in `tests/test_garch.py` |

After the follow-up, five of the seven variants are caught by their own check and all seven by the
whole suite. That is still seven plants, two of them caught by checks fixed after seeing them, so it
is not a detection rate. The model-inputs variant shifts `target_as_of` the same way in both runs a
truncation check compares, which is outside what LG-1.5 can see; the isolation variant writes state
during a model fit, and LG-1.4's write hook wraps feature builds only. That fit-time gap is recorded,
not closed (`docs/leak-gap-checks-design.md`, rule item 5, "Known limits").

**An honest new score needs a fresh round**: new plants from an independent author, registered
before any run (`docs/leak-gap-checks-design.md` § "How a check counts as working"). None has been
run.

## 6. What the harness cannot show

- **No significance at 1 or 3 months.** h=22 and h=66 refuse it by rule, so rankings there are
  orderings and nothing more (`docs/holdout-results.md` § "What this does not show").
- **One window.** The holdout is 209 sessions of 2026; nothing here says how the ranking holds in
  another period (`docs/holdout-results.md`, same section).
- **No claim about `egarch11_skewt`** beyond its losses (same section).
- **No intraday data.** Every realized measure is a daily-return proxy (`README.md` § "Known
  limitations").
- **Nasdaq closes are unadjusted.** Each distribution injects a spurious negative return of about
  0.3%; SPY and IWM return no dividend rows, so that bias is present and documented rather than
  detected (`README.md` § "Known limitations").
- **FRED's `as_of` is an assumption.** The keyless endpoint serves only the latest vintage, so
  publication dates are modelled as a one-session lag (`README.md` § "Known limitations";
  `docs/superpowers/phase1-decisions.md` R31).
- **The leak checks have known holes**: the two variants in §5.4 that only checks outside the LG set catch, including LG-1.4's fit-time gap (`1404d6d`); a cache at a fixed
  path that an earlier, unhooked process seeded is read silently, and I/O inside C extensions emits
  no audit event (`docs/leak-gap-checks-design.md`, rule item 5, "Known limits"); and no plant has
  targeted `store.py`, the seal or the reveal (`docs/leak-plant-round.md` § "What is being
  measured").
- **A miss is not evidence of a leak in clean code**, and a catch rate on chosen plants is not a
  detection rate (`docs/leak-plant-round.md` § "What this does not show").
- **The development window was searched**, by the shootouts and the agent. That search is counted at
  the level of evaluations, not proposals, and one evaluation is disclosed but uncounted (§3.2).
- **The README's own reading of its escape count:** a new mechanical claim here should be assumed
  to have a hole until a plant has been run against it (`README.md` § "Known limitations").

## 7. Data and redistribution

`data/vendor_payloads/` holds raw vendor responses, so the public repository redistributes them.
Research for Dhruv's decision read Nasdaq's terms as granting no redistribution right, found none
for the Cboe files (to be treated as not granted), and found a Moody's copyright notice on FRED's
`BAA10Y` that prohibits redistribution (`docs/data-provider-terms.md`). These readings came from
search excerpts, not the live pages, and are not legal advice (same file, "Not checked"). The repository stays public for now
(`docs/finish-sprint-board.md` F3-01).

## 8. Future work

None of the following is part of the holdout claim, and only A and B1 have results:

- **A, matched implied-vol indices** (VXN, RVX and VIX3M, and a contestant on each ETF's own index).
  Built (R250), and its cohorts recorded at h=22 and h=66 at `4791eaf`
  (`docs/superpowers/phase5-decisions.md` R251). These 90 trials are exploratory: they were run after
  the holdout was read, on the development window only. For QQQ and IWM at h=22 there is **no
  measurable difference** between the ETF's own index and VIX: both contestants are in the 90% MCS
  under both losses. For SPY at h=22 the two are the same forecast, because SPY's own index is VIX,
  so that cell compares nothing. h=66 is inconclusive, with about 17 effective observations.
- **B1, option-implied variance**: model-free implied variance from each ETF's own option chain.
  Exploratory, on 2016-2025 only, because the 2026 holdout is spent and the chain data ends in
  December 2025; it makes no confirmatory claim
  (`docs/superpowers/specs/2026-12-15-option-implied-variance-b1-design.md` § "Decided"). Its cohort
  was recorded at h=5 and h=22 at `84d874d` (`docs/superpowers/phase5-decisions.md` R274): 96
  exploratory trials. The rule set before the run, that it beat the ETF's own index for QQQ and IWM
  at h=5 under both losses, **is not met**, and for QQQ and IWM there is no measurable difference at
  either horizon. SPY differs in both directions: better than VIX9D at h=5, worse than VIX at h=22
  under QLIKE. A result in one symbol was declared a direction in advance, not a result. B2, a test
  of whether the forecasts are worth money, comes after it with its own design (same file).
- **A fresh, independently authored plant round**, registered before it runs (§5.4).
- **Phase 3's implied-vol contestant**, which needs a later, separately registered read
  (`docs/holdout-preregistration.md` §5).
- **Validating numeric parses at fetch time**, so a bad vendor value is refused before a reveal
  attempt is spent on it (`docs/superpowers/holdout-reveal-decisions.md` R236, "Follow-up").

## 9. Reproducing

All read-only, from a checkout:

- `python3 docs/paper/ledger_counts.py .` prints the ledger counts by run and asserts the totals
  (750 lines, 150 of them dirty; 414 before the holdout run, 150 in it and 186 after it; 48 agent
  trials, 12 cohorts, 4 sprints; 100 comparisons, 24 agent comparisons; 81 audit lines, 39 looks).
  The other ledger figures (462, 612, 52, 76) are in the cited documents.
- `python -m volab.leaderboard` prints every contestant, confidence set and DM pair; the holdout run
  is the section headed `run 2026-12-14T22:31:36.544078+00:00 sha 82e0190f`
  (`docs/holdout-results.md` § "Reproducing").
- The holdout loss tables come from the script in `docs/holdout-results.md` § "Reproducing".
- `git show fed9bca:data/holdout_access.jsonl` gives the audit log as committed after the read
  (same section).

## Note on authorship

Much of the code, and the `author` plants, were written with an AI coding assistant
(`docs/leak-plant-round.md` § "What is being measured, and what is not"). The decisions logs under
`docs/superpowers/` record which rulings were the user's.
