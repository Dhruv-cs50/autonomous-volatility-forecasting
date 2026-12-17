# Closing the gaps the December 2026 planted-leak round found

The round in `docs/leak-plant-round.md` noticed 1 of 8 valid plants and missed 7. Neither the
truncation tests nor the process-isolation tests noticed any of them. This file designs the
checks that close those gaps. No code has been written yet. The stories are on
`docs/leak-gaps-sprint-board.md`.

## Why the misses got through

Each miss falls into one or more of three groups, and each group needs a different kind of fix:

- **Property absent:** no test checks the property at all.
- **Trigger absent:** a test checks the property, but its data never sets the bug off.
- **Stage out of scope:** the property is checked, but only after the stage where the leak lives.

| Plant | Where the leak lives | Group (to be confirmed per story) |
|---|---|---|
| `author1` | a whole-history value kept in a file under the system temp folder | stage out of scope: separate processes share a disk |
| `author4` | `evaluate` hands models a return from the next session | property absent: the audit checks indexes, not values |
| `author5` | a hard-coded date window, chosen with hindsight | property absent; no truncation test can see it |
| `blind1` | `curate` reads the next close | stage out of scope: truncation starts after curation |
| `blind2` | `load_exogenous` reads the next FRED value | stage out of scope: the sweep loads once, then truncates |
| `blind3` | target dates ignore one-off closures | trigger absent: synthetic calendars have no one-off closures |
| `blind4` | `load_for` caps targets with whole-sample quartiles | property absent: nothing compares training values with a truncated read |
| `blind5` | `loss_series` drops origins by outcome | property absent: nothing accounts for origins after `evaluate` |

**Every story starts by confirming its row.** It names the nearest existing test and shows why
that test did not fire. A gap that turns out to be "trigger absent" is fixed by adding the trigger
to the test's data, not by writing a new property.

## The rule behind most of the checks

**Every stage that reads or writes `as_of` must pass truncation equivalence on its own input.**
Its output for dates up to `t` must be the same whether its input stops at `t` or runs to
`dev_end`. At present this is checked only for `build_features`, after the panel is loaded. The
stages it must cover:

1. **Curate** (raw to curated). `curate_bars`, `curate_vix` and `curate_fred` already take `end`
   and read raw through the policed, bounded `load_panel`, so no new raw read is needed. Run each
   with `end = t` and with `end = dev_end`, and compare the rows up to `t`.
   *As built (LG-1.1):* nothing is written to a scratch store. Each frame that `_write_partitions`
   would write is captured instead. Raw is read once at `dev_end`, and each run for a cutoff is
   served that frame cut to `as_of <= t`. A real bounded read takes about 0.23 s, so about 110
   cutoffs × 10 series would have taken about 4 minutes on every commit. A separate test checks
   at several cutoffs that serving matches the real `load_panel(end = t)`. A guard checks that
   raw holds no revised vintage, which would make serving differ from the store.
2. **Load** (curated to panel). `load_exogenous(end = t)` and `load_curated_panel(end = t)` must
   equal the `dev_end` read restricted to rows up to `t`.
   *As built (LG-1.2):* as in LG-1.1, the curated tier is read once at `dev_end` and served
   from memory, by replacing the `load_panel` that `volab.panel` uses.
   - A faithfulness test compares the served data with real bounded reads. It uses cutoffs
     before `dev_end`, including every FRED gap.
   - A vintage guard that can fail checks for revised rows.
   - The panel sweep takes every cutoff kind from every source.
3. **Targets.** Two checks:
   - `build_targets` on returns cut at `t` must give the same rows, for every row whose `as_of` is
     at most `t`.
   - An independent recount: each target's `as_of` must be the date of the h-th bar after its
     base session, counted from the bars and not from the calendar, and its value must be the
     sum over exactly those bars.
   *As built (LG-1.3):*
   - The truncation side cuts the **bars** and re-derives returns through `_target_panel`, so the
     step from prices to returns is covered too.
   - The recount computes log returns from closes itself and checks adjacency against the
     calendar's session list. It does not use `nth_session_after`.
   - Values are compared at a relative tolerance of 1e-9 with no absolute floor. This absorbs a
     measured rounding dependence of about 1e-12 on later returns in `forward_rv_proxy`, which is
     recorded on the board.
4. **Model inputs.** For an origin `t`, run the pipeline through `load_for` twice:
   - once with a copy of `Settings` whose `dev_end` is `t`;
   - once as normal.

   Capture every `TrainingView` with the conformance suite's `Spy`, and compare the training
   frame, the origin's row and the return **values** between the two runs, not only their
   indexes.
   - The copy may only move `dev_end` earlier. The check asserts that `t` is at most the real
     `dev_end`.
   - `load_for` gains no `end` parameter. Its docstring explains why it has none.
   *As built (LG-1.5):* an in-process version was rejected in review, because a memo filled by
   the `dev_end` run hid a leak from the run at `t`.
   - Run B (`dev_end`) stays in the pytest process, under conftest's police.
   - Run A runs in **one isolated child** that starts before any parent read at `dev_end`. It
     reads the store only at `t < dev_end` and polices its own reads (no unlock key, no
     `allow_holdout`, no `end` past `t`). It writes nothing (LG-1.4's hook is armed) and
     returns its views as a pickle on stdout.
   - This is a deliberate, recorded exception to "a child never reads the store".
   - A cache left on disk by an *earlier* process at a fixed path remains LG-1.4's recorded
     limit.
5. **On-disk state.** Each build in a truncation check runs in its own process with an empty temp
   folder, home and working directory, and an environment limited to an allow-list.
   - An audit hook (`sys.addaudithook`) in that process refuses any file opened for writing
     outside the scratch store.
   - This covers the whole class of hidden caches that are *written during a build*, not just
     one file name.
   - *As built (LG-1.4):* the hook refuses every write, not only those outside a scratch store,
     because a feature build writes nothing. **Known limits, recorded rather than closed:**
     - Reads are allowed. A cache at a fixed or package-relative path (for example `/tmp`)
       that an unhooked process seeded earlier is read silently, and the hook never fires.
     - I/O done inside C extensions emits no audit event. Measured examples:
       `pyarrow.parquet.write_table` and `shelve`/`dbm`.
     - The synthetic panel has no late-starting series. So a cache that only fills values for
       sessions before a series begins changes no value there, and only the hook can catch it.
     - The hook wraps feature builds only. A model fit runs in no hooked child, so state a fit
       writes to disk and the next run reads back is not caught. F1-05c's `variant_isolation`
       is a working example: GARCH warm starts kept in a temp-directory JSON file moved
       `garch11_skewt` at 122 of 123 probe origins and passed all seven LG checks. The whole
       suite noticed it, but outside LG: 23 failures in `tests/test_garch.py`, the honest catch
       among them `test_the_same_view_forecasts_the_same_number_twice` (F1-05d). A state file
       that left in-process repeat fits unchanged would pass that too. Closing it means running
       each contestant's fit in a hooked child, after measuring which writes the fitting
       libraries make legitimately. That is a story of its own, not yet scheduled.

**Choosing cutoffs.** Most checks sample their cutoffs, so every check also includes "awkward"
cutoffs picked by general rules:
- the largest day-over-day changes in each series;
- the days on either side of a missing observation;
- half-days, one-off closures and the first session of each series.

The rules are written from the data, never from the plants' code. Each check also asserts that at
least one cutoff of each kind was actually tested, so a pass cannot be vacuous. Curate and load
are cheap, so they should run on every cutoff if the measured cost allows.

## Two gaps the rule does not cover

- **Scoring (`blind5`, and the outcome side of `blind4`).** Three checks:
  - every scored outcome must equal the persisted target value exactly;
  - the origins in `loss_series` must equal `evaluation.comparable(loss)`;
  - a metamorphic test: making some outcomes much larger, while keeping them positive, must not
    change which origins are scored.

  *As built (LG-2.1, `tests/test_scoring_accounting.py`):* SPY, every horizon in `HORIZONS`.
  - Check 1 runs the live `load_for` and `evaluate` at each horizon on the three largest
    persisted targets and the three nearest the median, among sessions with enough history, not
    on a strided set. A strided set can miss every session a cap bites on. The reference is read
    through `store.load_panel` directly. Its limit: a cap inside `load_panel` itself would move
    both sides alike.
  - Checks 2 and 3 use a hand-built `Evaluation`: real outcomes (every persisted h=1 target,
    2016 to 2025) with synthetic forecasts, a few of them zero so QLIKE's `comparable` is a
    strict subset. `comparable` depends only on forecasts and not on the horizon, so the same
    evaluation is relabelled with each horizon, and a filter keyed on the horizon still fires.
  - Check 3 scales three **typical** outcomes by 1e6, not the largest. An outlier filter has
    already removed the largest, so scaling them again changes nothing and the check would pass.
  - Review variants, each caught: `blind5` with a 300-origin minimum, `blind5` only at h>1, and
    `blind4` only at h>1.
  - Neither witness changes a persisted table (`blind4` caps at read time inside `load_for`,
    which no builder calls; `blind5` is in `compare`), so rule 2's rebuild is a no-op for both.
- **Hindsight constants (`author5`).** No equivalence test can see a rule that reads no future
  data. The best available is an AST check that bans date literals in model, walk-forward and
  scoring code, with its own short allow-list. **This is a lint against hard-coded dates, not a
  leak test.** A hindsight choice written any other way, such as a tuned threshold, stays uncaught,
  and the write-up must say so. It does not touch the holdout ratchet's `ALLOWED`.
  *As built (LG-2.2):* `tests/test_no_date_literals.py` scans every `.py` under `models`,
  `walkforward`, `evaluators` and `compare`. Its own allow-list holds three entries, the CLI
  `dt.date(2021, 1, 4)` default first origin in each `__main__.py`; a second test fails if an entry
  goes stale. About 0.3 s.

## Not every commit

- The added per-commit tests should cost at most about 3 minutes on top of the suite's current 18
  minutes. Each story measures this.
- Exhaustive tiers go in `tools/sweep_truncation.py` behind `--stage`, as the current
  `--exhaustive` does. *As built (LG-1.1):* the curate tier is a test switched on by an
  environment variable (`VOLAB_CURATE_EXHAUSTIVE=1`), following `VOLAB_PIT_EXHAUSTIVE`'s house
  style. LG-3.1 decides whether `--stage curate` wraps it.
  *As built (LG-3.1):* it does, and so for every stage. `--stage` sets the stage's env variable
  (`VOLAB_{CURATE,LOAD,TARGETS,VIEWS}_EXHAUSTIVE`, the last three added to match the first) and
  runs the stage's own test functions through `pytest.main`, so the comparison code is the test's
  and the run is under conftest's holdout police. Calling the helpers directly was rejected: they
  hang off pytest fixtures (`served`, the monkeypatched `load_panel`). Each test appends
  `(label, compared, disagreements)` to `cutoff_rules.TALLY` before it asserts, and the tool
  prints "N of M cutoffs identical" from that. `cutoff_rules.choose(exhaustive=True)` replaces the
  strided sample with every session; `VOLAB_SWEEP_STRIDE` (`--stride N`) thins it. Targets and
  views count (cutoff, horizon) pairs. The per-commit settings are unchanged.
- The README is corrected on two points:
  - the sweep's default is SPY only;
  - a clean sweep says nothing about the stages before the panel is loaded.

## How a check counts as working, and what the score may then say

Every check must:

1. pass on clean code on real development data;
2. fail with its witness plant from `tools/leak_plants/`, rebuilt as the round's rule 2 requires;
3. fail with at least one **variant written after the check exists**, by an author who has not
   read it.

Points 2 and 3 confirm a fix. They are not a new detection rate. These checks were designed after
seeing the plants, so "7 of 7 now caught" must never be quoted as one. **An honest new score
needs a fresh round:** new plants from an independent author, registered before any run, as in
December. Whether to run that round is a separate decision.

`author2` and `author3` were void, so this design says nothing about how well the tests detect
them. Story 3's recount would see an early target date of the `author3` kind, but that has not
been measured.

## Constraints that bind every story

- No change gives the tests a way to read sealed data:
  - `allow_holdout` is never set;
  - `VOLAB_HOLDOUT_UNLOCK` is never read;
  - `@pytest.mark.holdout` is never added;
  - every read stays at or before `dev_end`.
- Scratch stores and children write only under the test's temporary folder.
- One implementer at a time. Each story is committed with explicit pathspecs and pushed before the
  next one starts.
