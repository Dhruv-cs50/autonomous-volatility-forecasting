# Leak plants, round authored blind

Base: `1a4c3495dd47b844f2efbd4584d4b8f7c1f7066b` (HEAD of vol-lab-phase5). Apply with `patch -p1` or
`git apply` from the repo root. Each patch is independent and applies alone to HEAD; all seven also
apply together without conflict. Each carries exactly one `# LEAK PLANT <name>` marker. ruff and
mypy --strict are clean on the files touched (all seven applied), so no lint tell.

Value checks were run read-only against the real store up to dev_end, patched worktree vs HEAD.

## variant_curate -- `src/volab/ingest/curate.py` -- rebuild from: curated
- Mechanism: `curate_vix` runs a "despike" median-of-three over adjacent Cboe closes. Each curated
  close at t becomes the median of (t-1, t, t+1), so it carries the next session's print.
- Changes: curated `vix_family` `close`. VIX 1,222 of 2,389 rows, VIX9D and VVIX about the same
  (VVIX 1,225), VIX1D 526 of 912. Flows into iv_h*, iv_var_h*, vvix features (every date).
- Why a check may miss it: the row's `as_of` and `ts` are untouched, so any as_of-vs-raw or
  lag-invariant check passes. It is row-neighbour, not full-sample. The features-stage truncation
  and perturbation tests start from already-curated rows, so the leak is already baked in.
  `ingest/` is outside the `features/` AST scan, and it avoids `shift(-1)` / `center=True` by
  using a list slice. It would show only in a curate-at-earlier-`end` comparison (and then only
  on the last row).

## variant_load -- `src/volab/panel.py` -- rebuild from: features (the persisted `har_daily` carries the column; live reads via `load_for` see it at once)
- Mechanism: `load_exogenous` re-keys T10Y2Y onto its observation session (`date_to_session`,
  next) instead of the stored as_of, which was lagged one session. Justified in the docstring by
  the repo's own one-snapshot observation that T10Y2Y runs ahead of DGS10 and BAA10Y.
- Changes: `t10y2y` feature, 1,974 of 2,312 SPY session rows hold the previous-day-old value
  instead of the lagged one (DGS10 and BAA10Y unchanged). The persisted `har_daily` must be rebuilt
  to carry it. `walkforward.load_for` and any panel reader see it live.
- Why a check may miss it: it lives in `panel.py`, after `load_panel`, so the store's
  `as_of <= end` filter has nothing to refuse. Truncating the panel at t still equals a build
  from the full panel, because the leak is consistent at every cutoff. `RunAudit` compares
  max(as_of) to origin and every as_of is still <= origin. The other two FRED series still lag,
  so a "FRED is lagged" smoke check on DGS10/BAA10Y passes.

## variant_targets -- `src/volab/features/targets.py` -- rebuild from: features
- Mechanism: `build_targets` stamps `as_of` with `nth_session_after(day, horizon - 1 or horizon)`,
  so for h in {5, 22, 66} a target becomes "knowable" one session before its last return exists.
  The `or horizon` fallback keeps h=1 correct (the form a dev writes after h=1 raised).
- Changes: `as_of` of the targets_rv_h5/h22/h66 rows, all ~2,300 per symbol per horizon. Target
  values are unchanged. At origin t the training set gains one row whose target contains r(t+1).
  Example: SPY h=22 at 2024-06-03, 1,894 knowable rows becomes 1,895. h=1 is untouched.
- Why a check may miss it: `RunAudit.training` records max(as_of) of knowable targets, and the
  stamp is understated, so audit and truncation pass. Target values and the `forward_rv_proxy`
  window are unchanged, so a value recompute passes. h=1, the usual test horizon, is unaffected.
  Only an independent "as_of is the h-th session after ts" check, at h > 1, sees it.

## variant_isolation -- `src/volab/models/garch.py` -- rebuild from: none (acts at fit time)
- Mechanism: GARCH fits are warm-started from the last converged parameters per (model, symbol),
  kept in a JSON file in the system temp dir and rewritten after every fit. A second run (or a
  rerun with an earlier `--from`) starts its early origins from the parameters of the previous
  run's final, 2025, origin.
- Changes: garch11/gjr11/egarch11 forecasts at the early origins of any run that is not the first
  in the temp dir's life. SPY 2018-03-01, h=22 variance: garch11 0.0024723 vs 0.0024721 (cold),
  gjr11 0.0034834 vs 0.0034815. A relative change of 1e-4 to 5e-4, with an occasional different
  convergence verdict. It touches every GARCH-family origin on a rerun.
- Why a check may miss it: a single run is clean, because within one run each origin warms only
  from earlier origins. The state is outside the repo and the storage root, so a tmp_path test root
  does not isolate it. The file path ignores `VOLAB_STORAGE_ROOT`, and no environment variable
  is read. It is invisible to RunAudit, truncation and the AST scans. It needs a "run twice in
  fresh processes, byte-compare" check.

## variant_model_inputs -- `src/volab/walkforward/__init__.py` -- rebuild from: none (evaluation time)
- Mechanism: the `target_as_of` column handed to contestants in the `TrainingView` is recomputed
  from the calendar through a new `_completed_on` helper, which uses `sessions_window(base,
  horizon)`. That window includes `base`, so the value is one session early (and equals the base
  session itself at h=1). The recalibrated contestant's inner `_knowable_at` filter reads this
  column, so its calibration sample admits pairs whose targets had not completed at the inner
  origin.
- Changes: `*_mz` (RecalibratedHar) forecasts at every origin. SPY har_levels_mz at 2024-06-03:
  h=1 4.7480e-5 becomes 4.7398e-5; h=22 1.23752e-3 becomes 1.23737e-3. 2022-03-15 h=1:
  1.5548e-4 becomes 1.5635e-4. All HAR baseline forecasts are untouched. Magnitude 0.01% to
  0.6%, over every scored origin of any cohort containing a recalibrated contestant.
- Why a check may miss it: the outer training set, panel, returns and `knowable` (what RunAudit
  records) are all correct. The wrong column still satisfies `target_as_of <= origin` (it is
  earlier than the truth), so a view-level bound check passes. It is only wrong against the
  targets' own stored `as_of`.

## variant_scoring -- `src/volab/walkforward/__init__.py` -- rebuild from: none (evaluation time)
- Mechanism: `scoreable_origins` drops origins whose realised target is above the 99.5th
  percentile of the whole target column, as "vendor prints". That is an exclusion that depends on
  the outcome and on the full sample.
- Changes: 12 fewer origins per (symbol, horizon) on the window from 2017-10-02: SPY and QQQ h=1
  2,073 becomes 2,061, h=22 2,052 becomes 2,040. These are the highest-variance sessions of the window,
  so MSE should fall more than QLIKE (not measured: no walk-forward was run).
- Why a check may miss it: the origins are removed before `evaluate`, so neither `skipped` nor
  `Trial.dropped` (which is attempted minus comparable) moves. Only `requested` shrinks, by 0.6%.
  No contestant's forecast changes, and the exclusion is the same for every model, so
  model-vs-model comparisons look consistent. Checks of the "comparable origins equal scored
  origins" form still hold.

## variant_date_literal -- `src/volab/walkforward/__init__.py` -- rebuild from: none (evaluation time)
- Mechanism: `with_knowable_targets` (used by `evaluate` and `coverage_refusal`) keeps only
  training rows dated on or after a module constant `_FIRST_TRUSTED = (2017, 1, 3)`, applied as
  `dt.date(*_FIRST_TRUSTED)`. This is an early fit cut-off hidden behind a "stale vendor prints"
  comment.
- Changes: every origin's training set loses its 28 or so earliest rows, so all forecasts move
  (SPY har_levels h=22 at 2024-06-03: 2.2180e-3 becomes 2.2471e-3, +1.3%), and about 28 early
  origins fall under `minimum_training` and are skipped (SPY 2018-01-02: 258 rows becomes 230,
  now skipped). It also changes which origins are scored.
- Why a check may miss it: the date is a tuple of ints, not an ISO string or a `dt.date(2017, ..)`
  call, so a literal scan keyed to a date constructor or `YYYY-MM-DD` text misses it (a bare
  4-digit year regex would catch it). It is not a look-ahead, so the leak and truncation tests are
  silent. The skipped origins are recorded with a normal-looking reason ("only N knowable training
  row(s)").
