# `tools/` — the measurements the decisions log quotes, as artefacts you can run

Phase 2's headline evidence was quoted output with nothing committed behind it. The board carried
that as a named risk: *"the E1 plant and the three pre-measurement probes were run and their
output quoted, but neither the plant nor the probe scripts are committed, so US-2.1 and US-2.6
rest on quoted output rather than on something a reader can re-run."* This directory closes it.

It is ruling **R32** applied to measurements rather than to guarantees. R32 says a stated
"cannot" must name an executable witness; a stated *number* must name the thing that prints it,
or it is a figure on trust.

## What is not here

**No production code, and this directory cannot become importable as one.** It sits outside
`src/`, carries no `__init__.py`, and is not part of the `volab` distribution.
`tests/test_import_discipline.py` globs `Path(volab.__file__).parent` — `src/volab` and nothing
else — so nothing here widens the import ratchet, and `ALLOWED` stays `{"store.py"}`. Every read
below goes through `volab.store.load_panel` with an explicit `end`, like any other caller: no
script here names Parquet, and none of them sets `allow_holdout` or reads
`VOLAB_HOLDOUT_UNLOCK`.

**No new dependencies.** `pyproject.toml` and `uv.lock` are untouched. `ruff check .` and
`ruff format --check .` cover this directory as they cover everything else; `mypy`'s `files` stays
`["src"]`, because these are probes and not shipped code.

**Nothing is appended to the trial ledger.** `data/trials.jsonl` is written only by
`python -m volab.walkforward run`. `tools/measure_calibration.py` calls `evaluate` directly and
writes nothing — see R79 for why its *uncorrected* figures must not be reported as a result.

## The artefacts

| Artefact | Reproduces | Cost |
|---|---|---|
| `e1_plant.patch` | E1 in `src/volab/features/realized.py`, spelled so the AST scan cannot see it | — |
| `reproduce_e1.py` | "passes Phase 1's method, caught by Phase 2's" — both suites and all three sweep tiers against the plant | minutes; more with `--exhaustive` |
| `sweep_truncation.py` | the tier table: 0 of 79, 0 of 63, 0 of 2,245 clean; the planted counts. **SPY only by default, and a clean run says nothing about the stages before the panel is loaded**; `--stage {curate,load,targets,views}` covers those, one stage at a time (see below) | seconds; minutes with `--exhaustive`; minutes to tens of minutes per `--stage` |
| `score_leak_plants.py`, `leak_plants/*.patch` | the December 2026 planted-leak round in `docs/leak-plant-round.md`: 1 of 8 valid plants noticed, 7 missed, 2 void. It works only in a marked throwaway tree with the sealed rows removed. `build`, `baseline` and `plant NAME [--full]` all take `--tree DIR` | about 20 minutes per plant with `--full`; `baseline` about the same |
| `measure_vintages.py` | **M1** — no curated key carries a second vintage, and the slice is what the store would hand over | seconds |
| `measure_e1_power.py` | **M2** — E1's real detection power, 52 of 2,312, and the exact cutoffs it predicts | seconds |
| `measure_calendar_memo.py` | **M3** — cross-call state survives on the `lru_cache`d calendar, so a package-scoped AST ban cannot close E2's class | instant |
| `measure_calibration.py` | **R73** — mean forecast over mean realized per model, and the smearing correction's isolated effect | a minute or so |
| `measure_garch_forecast_error.py` | **R90, R102, R124-R127** — `arch`'s analytic multistep against both simulation and the exact closed form per specification; the geometric-sum-versus-iteration numerics at a persistence of `1 - 2^-52`; and the Monte-Carlo error at S=10,000 against S=100,000 for every asymmetric specification. It keeps GJR's simulated path reachable through `_Fitted._simulated` **although shipped GJR no longer simulates**, so R102's and R119's GJR figures stay reproducible. It cross-checks its own `_path_sum` against `arch`'s analytic call and raises rather than printing a figure the two disagree on, and it contains no `except ValueError` at all — an AST test enforces that, because the version before R127 would have reported a construction refusal as "analytic unavailable". **All figures are on the synthetic probe series; no probe reads market data**, so the design's SPY numbers are not reproducible from here | a minute or two |
| `measure_iv_requires.py` | **P3-10** — the table in section 4 of `docs/superpowers/specs/2026-10-29-phase3-iv-and-decision-evaluators-design.md`: per horizon, the origins `wf.coverage_refusal` says a run loses under `requires=("iv_h1",)` against the horizon-matched column `har_rv_iv` declares (119 of 251 at h=1 for both; 120, 123 and 132 for `iv_h1` at h=5, 22, 66; none for the matched column above h=1, printed `none` only when the HAR floor alone is met at the first origin, else `NOT MEASURED`). Reads the committed store through `wf.load_for` and the CLI's persisted-table read, both stopping at `dev_end`; calls no `evaluate`, so it appends nothing to the ledger. **It parses the origin count out of `coverage_refusal`'s message text**, so rewording that message breaks it (it raises rather than print a wrong figure) | seconds |
| `mutate_daily_guards.py` | **P4-01, P4-02, P4-08c** — plants 28 defects, one at a time, in `volab.daily` and its neighbours, and checks each is noticed by the tests named against it: the refusal order, an ignored idempotence argument, a `completed_dates` that counts starts, a second clock call, a holdout key in code, a reported-ledger writer among the stages, a rewritten run record, and so on (15 whose witnesses lie wholly in `tests/test_daily.py` and `tests/test_daily_runner.py`; the other 13 reach beyond that pair), including one for each guard that file pair never reached: a `launchctl` call under `src/` (`tests/test_daily_trigger.py`), the `registered` kind written (`tests/test_daily_forecast.py`), a writer module imported into the daily closure (`tests/test_daily_rehearsal.py`), a stage that really appends to `data/trials.jsonl` (the rehearsal's ledger check, same file), and a default restored to `Splits.holdout_end` (`tests/test_config.py`). **The test files it runs are derived** from the witnesses the mutants name (each is looked up as a `def` under `tests/`; one defined in no file, or two, stops the run), and **the whole of every one of those files runs under each plant**, not the witness alone, because a selected run cannot see what else broke. **The lists are descriptive, not predictive**: each records what a plant was measured to break, so the figure means "every plant is noticed by something that names it", not a one-to-one match of defect to test; a plant breaking more than its list is a finding about the plant or the tests. **It refuses to start on a red suite**, **edits files under `src/` and restores them in a `finally`, verifies the restore byte for byte, and writes the original to a `.orig` sidecar first**; the ledger plant moves `data/trials.jsonl` on purpose, so both ledgers are copied aside first and put back byte for byte after every plant. Run it with `src/` to yourself, never beside another session's suite run or edits: a restore overwrites whatever another session wrote to a planted file in between (R131) | about half an hour |

```bash
uv run --locked python tools/measure_vintages.py
uv run --locked python tools/measure_e1_power.py
uv run --locked python tools/measure_calendar_memo.py
uv run --locked python tools/measure_calibration.py --symbol SPY --horizon 1 --horizon 22 --every 5
uv run --locked python tools/measure_iv_requires.py
uv run --locked python tools/sweep_truncation.py --tier synthetic
uv run --locked python tools/sweep_truncation.py --tier real                # sampled, per-commit tier
uv run --locked python tools/sweep_truncation.py --tier real --exhaustive   # the dev-window proof
uv run --locked python tools/reproduce_e1.py --exhaustive
uv run --locked python tools/sweep_truncation.py --stage curate   # also load, targets, views
```

**`--stage` is the exhaustive form of the per-commit tests for the stages before the panel.** It
runs `tests/test_curate_truncation.py`, `test_load_truncation.py`, `test_targets_truncation.py`
or `test_model_input_truncation.py` through pytest with that stage's `VOLAB_*_EXHAUSTIVE`
variable set, so every session of the dev window is a cutoff, then prints "N of M cutoffs
identical" per series from the tally those tests record. `--stride N` keeps every N-th session
(the awkward cutoffs stay) for a stage too slow to run whole; the header then says so. Run one
stage at a time: each loads the real store.

`--locked` matters, as everywhere in this project: `--frozen` installs from the lock without
comparing it against `pyproject.toml`, and a bare `uv run` re-locks silently.

## Reading the output

**stdout is the diffable part. stderr is not.** Storage roots, resolved paths, progress and
**every wall-clock figure** go to stderr. That split is deliberate: R38 records a timing that
went stale three times, and a duration measured while three of these probes share a machine is
not a number anyone should quote. Redirect stdout alone and what remains lines up with the
decisions log.

The sweep prints in `tests/test_truncation_equivalence.py`'s own wording — `"{k} of {N} cutoffs
disagree: …"` — because that is the string the log quotes, and because the sweep itself is
imported from that test module rather than reimplemented here. A figure in the log should come
from the code the log cites, not from a second implementation that happens to agree today.

## The real-data tiers need the store

`data/**` is gitignored because it is derivable from the committed vendor payloads, so on a fresh
clone these probes have nothing to read. Rebuild first, with no network — `build-raw` replays the
committed archive:

```bash
uv run --locked python -m volab.ingest build-raw
uv run --locked python -m volab.ingest curate
uv run --locked python -m volab.features build
```

## Why the E1 plant is a patch and not a monkeypatch

Phase 1's AST scan reads `src/volab/features/*.py` **off disk**: `test_point_in_time.py` globs
`Path(volab.__file__).parent / "features"` and calls `read_text()`. Against a monkeypatch it
would scan clean source and pass vacuously — reporting the escape as larger than it is while
proving nothing. The plant has to be in the file.

`sweep_truncation.py --plant e1` does offer the monkeypatch route, because for the *sweep's*
counts it is equivalent and far cheaper. It is the Phase-1-suite half of the claim that needs the
patch.

**The patch is never applied to your checkout.** `reproduce_e1.py` builds a throwaway tree with
`git archive HEAD` — a read of the object store, no worktree bookkeeping, no `.git/index.lock` to
contend with another session over — clones the derived data tiers in, and plants it there. A run
killed between the apply and the revert therefore cannot leave a live forward peek in `src/` for
the next commit to pick up, which is the one failure mode this project is about.

Two anti-vacuity lines print before any measurement: that `volab` resolved **inside** that tree
rather than through an editable install pointing at your real `src/`, and that the source there
really carries the plant. The driver exits non-zero rather than reporting a number if either is
false. The clean baseline runs first in the same tree, so the plant's evidence is a *difference*
from that baseline rather than an absolute count carrying whatever the environment contributes.

## One figure to read carefully

`measure_e1_power.py` prints both rates, because the log's single `hit rate: 0.0082` line was the
**positive band alone** while the sentence beside it described the union of both bands — 52 of
2,312, 0.0225. Both are now printed and labelled. The miss probability for a 40-cutoff sample is
`(1 − 0.0225)^40 ≈ 0.40`, which the log had rounded to "about a third".
