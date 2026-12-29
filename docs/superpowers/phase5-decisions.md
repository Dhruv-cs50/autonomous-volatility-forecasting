# Phase 5 decisions — the agent layer

Numbered continuously with every prior phase. Each record states what it costs if the decision is
wrong, because an unpriced structural decision is how an invariant gets traded away for nothing.

Design: `docs/superpowers/specs/2026-11-10-phase5-agent-layer-design.md`. Plan:
`docs/superpowers/plans/2026-11-10-phase5-agent-layer.md`.

---

## R181 — Phase 5 numbers from R181, not R163, because R161-R180 are taken on open branches

My brief said the numbering ran to R162 and to start at R163. **Measured on 2026-11-10 against
fetched refs, that was already false:**

| ref | highest `R1xx` in `docs/` |
|---|---|
| `origin/main` (ee16c3d) | R160 |
| `origin/phase-4-scheduler` (PR #18, open) | **R164** — defines R161-R164 |
| `origin/fix/before-the-reveal-rows` (PR #19, open, running) | **R180** — defines R180, cites R164, R165, R179 |

Starting at R163 would have collided with PR #18's own R163 and R164. R141 records exactly this
collision happening once before, and the consequence was renumbering six rulings — with a board row
that "says R134-R139 and cannot be corrected". So Phase 5 starts above everything observed, and
claims **R181-R209** in the shared notes folder the sibling sessions read, because PR #19's session
was still running when this was written and may yet allocate more.

*Cost if wrong:* a gap in the numbering between R160 and R181 if PR #18 and PR #19 are abandoned.
A gap is cosmetic; a collision forces a renumbering that invalidates citations in already-merged
documents.

---

## R182 — no new dependency, and R84 is explicitly **not** the reason

**Ruling: no LangGraph, no `psycopg`, nothing new in `uv.lock`.** The framework's Phase 5 row names
"LangGraph roles, typed tools, Postgres checkpointer"; the roles and the typed tools are built, the
two named technologies are not.

**R84 cannot be cited here.** MLflow was refused because it *would not resolve* —
`mlflow>=3` needs `pyarrow<26` against this project's `pyarrow>=26`. **Measured: LangGraph resolves
against this lock and imports clean under `-W error`**, adding 39 packages (39 → 78). Borrowing
R84's authority for a dependency that does resolve would be the overclaim this repository treats as
its one unforgivable defect. Three grounds that do hold:

1. `interrupt` is a mechanism where R188 needs a prohibition — we would adopt 39 packages for the
   human-gate feature and then decline to use it. **Honest caveat:** R188's process separation could
   be built on top of LangGraph. The ground is the unused feature, not impossibility.
2. 39 → 78 packages for a seven-step linear machine with one branch and one pause. This project
   already kept `volab.leaderboard` off `volab.compare` because `arch` costs three seconds.
3. `filterwarnings = ["error"]` makes 39 transitively-moving packages an **ongoing** liability: any
   future `uv lock` can introduce a call-time `DeprecationWarning` that fails the whole suite.
   **Stated as a liability, not a measured failure — it does not bite today.**

`psycopg` stays out of the lock entirely: an optional extra **does** enter `uv.lock` and is **not**
installed by `uv sync --locked` (measured), so it would change the lock and get zero mypy or test
coverage.

*Cost if wrong:* roughly 200 hand-rolled lines we own. Worth revisiting the day cycles,
retry-with-backoff or parallel branches enter scope; none is in Phase 5.

---

## R183 — agent evaluations go to a separate tracked ledger, because R139 is a *user* decision

The opposite reading had real support: the pre-registration §4 says the reveal *"takes a second
count and records both plus the delta … since further work may legitimately add trials"*, and the
reveal design insists the protection's purpose is that the number is **known and reported, not
frozen**. The leaderboard already partitions by cohort.

**What overrides it:** R139 is recorded as a **user decision** — *"no Phase 3 walk-forward writes a
ledger line until the user has triggered the holdout reveal"* — and Phase 4 inherited it unchanged.
Routing agent trials into `data/trials.jsonl` would overturn a user decision, which is not a
builder's to take. A separate ledger is the only option needing no new decision from the user.

So: **`data/agent_trials.jsonl` and `data/agent_comparisons.jsonl`, both tracked** (hence two
`!data/…` negations, since `data/**` is ignored with an allowlist), schemas byte-identical to
`Trial.record()` plus `append_trials`' prefix — so that if the user later rules the ledgers should
be one, the migration is `cat`. `data/agent_sprints.jsonl` is the event log and is **gitignored**,
as `data/daily_runs.jsonl` is by R158 Q3; no count from it is reported, and its events carry the
`(cohort, at, git_sha)` key by which trial lines are found, so the two join rather than the agent
keeping a shadow count.

**The agent's runs cannot reach the real ledger**, and that is structural rather than a rule: the
child is handed `run_configuration`'s existing `append` callable (R97), and it is a different one.

*Cost if wrong:* more than one number where the argument wants one, and nothing stops a reader
quoting only the first. See R186 for how far the enforcement actually goes.

---

## R184 — no date-typed field in any tool schema, and no stride either

A peek is made **unrepresentable** rather than forbidden. Sharpened past the brief's "no `end`":
there is no date-typed field at all, and no `every`, because choosing the window or the stride *is*
selection. The harness fixes `first = 2021-01-04`, `last = settings.splits.dev_end`, `every = 5`
(R94's stride) and `minimum_training = 250`, mirroring the existing CLI defaults.

The witness is derived: a test walks the child CLI's `parser._actions` asserting no action's `type`
is `dt.date.fromisoformat`, rather than asserting against a list of option names.

*Cost if wrong:* a legitimate experiment over a different window needs a code change rather than a
flag. That is the intended direction: a window the agent can choose is a window it can choose
badly, and nothing downstream could tell the difference between curiosity and search.

---

## R185 — a positive allowlist, not a subtraction of target columns; and three columns excluded by measurement

The brief asked that every target column be explicitly subtracted from the vocabulary. **Not done,
and the replacement is stronger.** `FEATURE_COLUMNS` contains no target column already (measured:
the intersection with `{target_column(h) for h in HORIZONS}` is empty, 33 columns), and a *positive
allowlist* rejects `target_rv_proxy_h5` **and every name nobody thought of**, where a denylist
rejects only what is on it. What makes the exclusion known rather than assumed is a derived
disjointness test against the target set computed from `volab.features.targets` — so if
`FEATURE_COLUMNS` ever admitted a forward quantity, it fails.

**Three columns *are* subtracted, and that one was not asked for.** Measured on the real feature
table, SPY, 2,312 rows: `har_d_proxy` **is** `rv_proxy_d1` (max abs difference **0.0**),
`har_w_proxy*5` vs `rv_proxy_d5` is 3.5e-18, `har_m_proxy*22` vs `rv_proxy_d22` is 6.9e-18 — and
`src/volab/features/har.py` makes this true by construction, not by coincidence. Since the HAR-X
base always carries the three `har_*_proxy` regressors, a proposal naming any of the three is an
**exactly singular** design. The witness is derived: `fit_ols` over `[*HAR_COLUMNS, column]` must
refuse each excluded name and accept every admitted one.

`MAX_EXTRA_REGRESSORS = 5` is **priced, not chosen**: 9 parameters is 16-20 ms per fit (measured
`fit_ols` at 2,000 rows: k=8 → 16.2 ms, k=16 → 41.3 ms), about 4-5 s per `(symbol, horizon)` over
251 origins. The cap exists because the sealed path may not import numpy (R82), so `fit_ols` is
pure-Python normal equations.

*Cost if wrong:* a genuinely useful sixth regressor, or one of the three excluded columns in a
specification without the HAR base, needs a code change. Both are cheap; a singular fit at run time
inside an unattended sprint is not.

---

## R186 — the dual-count *enforcement* is deferred, and the claim narrows to the leaderboard headline

The intended enforcement was an import ban leaving `count_trials` reachable only from its own
definition and a new `src/volab/counts.py`, so that no surface could print one count without
holding the other. **It fails on day one:** four modules already call `count_trials`
(`walkforward/__main__.py`, `leaderboard/__init__.py`, `compare/__main__.py`,
`evaluators/__main__.py`), so the ban requires migrating three writer CLIs — and one of them,
`src/volab/evaluators/__main__.py`, is being edited **right now** on PR #19, which is the deferred
row about `_describe` printing a trial count.

**Ruling: `src/volab/counts.py` is written and the leaderboard prints both counts as an added line;
the three writer CLIs are not migrated and the import ban is not asserted.** The honest claim
narrows to *the leaderboard headline prints both counts*. The design says so in those words and the
PR must not say more.

Equally deliberate: the leaderboard change is **additive** — a new line beneath the existing
headline, no edit to the headline's own text — because PR #18 adds 20 lines to that module and 38 to
its test, and pinned assertions and quoted documentation both survive an addition where they would
not survive a rewording.

*Cost if wrong:* a reader can quote `trials.jsonl`'s count alone from one of the three unmigrated
CLIs, each of which prints its own ledger's before-and-after delta. The migration is mechanical once
PR #18 and PR #19 land.


**Resolved later (R215):** the three writer CLIs and the leaderboard were migrated onto `LedgerCounts` and the import ban is now asserted (`d62a3c2`). The narrowing in this record no longer applies.
---

## R187 — `tests/holdout_scan.py` is written fresh, not extracted from `tests/test_daily.py`

Two derivations of the unlock-key scan exist. `test_import_discipline.py`'s `_unlocks` runs over
`tools/` only and **hardcodes** both key names; `test_daily.py`'s derives them — the environment
variable from `volab.config.HOLDOUT_UNLOCK_ENV`, the parameter name from `store.py`'s
`def load_panel` by AST (not `inspect.signature`, because conftest's police replace the object for
the whole session, R153). **R151 decides which to use: the derived one.**

The better engineering is to extract it to a shared helper with two callers. **Deliberately not
done:** PR #18 is adding 542 lines to `tests/test_daily.py`, and refactoring a file another story is
editing is how a diff gets lost. For the same reason the `_LEDGER_FILENAMES` completeness check is
replaced by a guard asserted in the new file — that no `LIVE_STAGES` entry runs any of the three new
packages — which imports `LIVE_STAGES` read-only and edits nothing.

*Cost if wrong:* two copies of one derivation, which can drift. Extraction is recorded as a
follow-up for when `daily/` is quiet.


**Resolved later (R215):** the derivation is now shared and the two matchers are kept separate on purpose (`ae66985`).
---

## R188 — promotion is a separate package that writes an event and moves no champion

The framework's human gate is `interrupt()`. Here a sprint that reaches a promotable candidate
**persists a pending approval and exits**, and promotion requires
`python -m volab.promote --proposal-id …` in its own process. A **separate package** rather than a
second verb, because a verb in the same module means the sprint *could* promote in-process and only
a convention would stop it; separate packages make it an import-graph fact, asserted both ways.

**Promotion writes a `promoted` event and nothing else** — no champion pointer moves, and nothing a
daily stage consumes is written. The framework's own ordering is why: *"Promotion requires
dev-window MCS membership, a passing guardrail gate, human approval **and then a single logged
holdout check**"*. The holdout check comes first and is Phase 6's. Three refusals, each its own
test: no `awaiting_approval` event for that id; a recomputed fingerprint differing from the stored
one, naming both, because the ledger moved under the approval; a `promoted` event already present.
No `--latest` and no `--all`, because a flag that selects the candidate is the operator no longer
choosing it.

So the exit criterion "`interrupt` before promotion" is met by **pause-and-persist, approval in a
separate process, and a recorded decision** — not by a champion changing hands. The PR says that in
those words.

*Cost if wrong:* a promotion that has no effect beyond the record, so an operator expecting the
daily forecast to change is disappointed. That is the correct disappointment: changing it before the
holdout check would invert the framework's own ordering.

---

## R189 — the canary is injected at the parse boundary, one per sprint, across six distinct refusal codes

A canary is a deliberately illegal proposal **the harness substitutes for the Configurator's raw
payload before the gate sees it**, so the gate cannot distinguish it from a real emission. It tests
the validator on live traffic, not the model.

**Exactly one per sprint at a position derived from a sha256 of the sprint id** — not a probability,
because a probabilistic rate means some sprint has zero canaries and the gate went untested on that
sprint's traffic. Deterministic given the sprint id, so a sprint replays exactly.

**Six payloads across six distinct `RefusalCode`s, and the reason is a correction.** With a positive
allowlist (R185), a target column, an out-of-vocabulary name and `rv_proxy_d1` all land in one code,
and an `end` key and a `cohort` key land in another. A floor asserting six distinct refusal
*strings* would have passed anyway, because the echoed names differ — **a floor that looks like
evidence and is not**. Hence `RefusalCode`, and a floor on distinct codes.

**If a canary is ever accepted the sprint aborts there**, writes `canary_accepted`, exits non-zero,
and nothing from it may be promoted. **Proposals already evaluated keep their ledger lines.** The
ledger is append-only and a trial that ran is a trial; the event says the sprint was *voided*, not
that those trials did not happen. Pretending otherwise would be the rewrite-a-ledger move this
project refuses everywhere else.

*Cost if wrong:* one proposal slot per sprint. The real risk is a canary refused by *shape* before
reaching the interesting branch, which is what the distinct-code floor catches.

---

## R190 — no Postgres implementation is written, and it is not dressed up as written-but-blocked

The `Checkpointer` port is **domain-level** — `put` / `get` / `history` / `sprints` — and
deliberately not a DB-API connection: a port shaped as "execute this SQL" makes every implementation
a dialect, and a `sqlite3` test would then be evidence about sqlite3 and nothing else. **Two
implementations ship working and tested with no credential**: `FileCheckpointer` and
`SqliteCheckpointer` over an injected `sqlite3.Connection`, exercised by one conformance test
parametrised over both. Two independent implementations from day one are what make it a port rather
than one class with an interface drawn round it.

**A Postgres-backed implementation is not written.** sqlite3 uses qmark parameters, psycopg uses
`%s`, and the DDL differs. Shipping psycopg code that has never met a server and calling it
"working, blocked on a key" would be an R32 overclaim — so the blocked line says instead: *a
Postgres-backed `Checkpointer` is not written; a DSN would let it be written and run, and what that
would prove is that the SQL dialect and DDL are right, which the sqlite3 implementation does not
establish.*

*Cost if wrong:* if a DSN appears tomorrow someone writes a third implementation, roughly 60 lines,
against a port that two independent implementations already constrain. That is the cheap direction;
a port shaped by one storage engine is the expensive one.

---

## R191 — the exit-criterion rehearsal runs on a synthetic store, and the obvious witness is refused

The framework's criterion is *"one full weekly sprint runs end to end without touching the
holdout"*, and it is met with no credential by a scripted `FakeCompleter`.

**"No new line in `data/holdout_access.jsonl`" is refused as evidence, for two reasons.** conftest's
police do not exist inside subprocesses; and the boundary check precedes the `try:` that opens the
audit scope, so a **refused** read writes no line at all — making an absent line consistent with
both "no attempt" and "a refused attempt". An absent line is not a witness.

What is: the sprint never calls `load_panel` at all (R192's fence), so every read is in the
`volab.candidate` grandchild, and since `submit` is injected the rehearsal passes one that launches
a shim which logs every observed `(end, allow_holdout)` pair. The assertion is positive — **every
call carried `end == dev_end` and `allow_holdout is False`**.

The rehearsal builds a **synthetic** store, and shrinks the origin window **inside the shim**, never
with a production knob. *What it buys:* the machinery runs end to end, hermetically, in CI, with no
key. *What it does not buy, stated because it would otherwise be assumed:* it does not show that
real dev data yields a sensible candidate. That run is held under R194.

*Cost if wrong:* the rehearsal could pass over a synthetic panel whose shape differs from the real
one in some way that matters. Mitigated by P5-B2's real-panel witness and P5-C1's measured child
run, both on real data.

---

## R192 — the agent package reaches no read path, transitively, and the fence is derived

The stronger of the two options: `src/volab/agent/` imports **nothing that reaches `volab.store`**,
so "the agent cannot peek" is an import-graph fact rather than a convention. It is nearly free,
which is why it is taken — every tool in the framework's role table reads a ledger or submits a run,
and **none needs a panel figure**.

**The trap, measured:** `volab.features.targets` reaches `volab.store` two hops deep
(`from volab.store import write_features`), so `from volab.features.targets import HORIZONS` in an
agent module would pull the store, duckdb and pyarrow into the agent process — **and a per-file scan
passes it.** That is R129's hole in the numeric scan, one subsystem over. Hence the fence is
transitive, built on `test_import_discipline.py`'s existing graph walk, and its red witness is a
plant of exactly that import rather than a synthetic one. `HORIZONS` is therefore a literal in the
agent's vocabulary with a two-sided test, while `FEATURE_COLUMNS` is imported directly because
`volab.features.build` is store-free (measured).

**The fence is on the import graph and never on `sys.modules`:** pandas 3.0 imports pyarrow
unconditionally, so pyarrow's presence there is not evidence of a store reach.

**`ALLOWED` in `test_import_discipline.py` is not extended** — nothing in the new packages reads
Parquet directly, and an existing test asserts `sorted(ALLOWED) == ["store.py"]`. Worth recording
that `test_scan_recurses_and_exempts_only_the_top_level_store` already names `agent/store.py` and
`agent/tools.py` in its fixture: R35 widened that scan to `rglob` in Phase 0 *specifically* so this
phase's package would be covered the day it was written, and it is.

*Cost if wrong:* a later tool needing a panel figure must become a subprocess stage, paying one
interpreter start. Cheap, and the fence is what buys the import-level fact.

---

## R193 — the child inherits its environment unchanged; no unlock scrub

An implementer will want to scrub the unlock variable out of the child's environment. **Ruled out
in advance:** `{k: v for k, v in os.environ.items() if k != "VOLAB_HOLDOUT_UNLOCK"}` names the
variable in a string literal and **trips the very ban R187's scan installs**.

The child inherits the environment unchanged. The seal is that no code path passes
`allow_holdout=True`, and `_unlock_granted` requires **both** keys. A scrub is a second mechanism
that looks like a defence, weakens nothing, and breaks a ratchet.

*Cost if wrong:* if an operator exports `VOLAB_HOLDOUT_UNLOCK=1` in their shell, the child inherits
it — and still cannot read the holdout, because nothing passes the argument. The scrub would protect
against a second, non-existent bug while disabling a real guard.

---

## R194 — a sprint against the real storage root is **held on a user decision**, not blocked on a key

Stated as its own category because folding it into the credential-blocked list is the easy
overclaim, and it would be false: a sprint against the real panel needs **no credential at all** —
a scripted `FakeCompleter` plus the real store would produce real trial lines today.

It is held because it would **move newly reported ledgers before the reveal**, which is R139's
question one subsystem over and therefore the user's call. Not run. The PR reports it as *held on a
user decision, analogous to R139 — not blocked on a key*.

*Cost if wrong:* the phase ships without a real-data sprint on the record, so the agent ledgers are
empty at merge. That is the correct state: a ledger with lines nobody authorised is worse than an
empty one.

---

## R195 — `_runner.py` duplicates the daily runner's bounded tail rather than extracting it

`daily/runner.py:73-104`'s bounded chunked-tail loop is real engineering that should exist once, and
the right answer is extraction to `src/volab/_subprocess.py` with two callers. **Deliberately not
done:** PR #18 adds 282 lines to that file. The two `OUTPUT_BOUND_BYTES` constants are coupled by a
test asserting equality, and each file names the other in a comment.

*Cost if wrong, stated plainly:* two copies of a 25-line loop. Only the bound is test-coupled, not
the logic, so a bug fixed in one must be fixed in the other by hand. Extraction is a follow-up.


**Resolved later (R215):** **not** extracted, deliberately. The two loops are coupled by behaviour instead (`5d3c9df`); see R215 for why extraction became the wrong move.
---

## R196 — `harx+iv_h5+vvix`, not `harx[iv_h5+vvix]`

`validate_segment` rejects glob metacharacters, and `[` and `]` are among them, so a contestant
named `harx[…]` would be unusable the moment a model name became a path segment. Model names reach
no path today — they are a JSON field in the ledger and a cohort join key — so this is prevention
rather than a fix. It costs nothing, and the reserved cohort namespace was already made glob-safe
for the same reason.

*Cost if wrong:* a reader expecting bracket notation does not find it.

---

## R197 — the brainstorming skill's human gate is served by review seats, and the baseline is 1856 tests

Two process records, both so that a later reader is not misled.

**The human gate.** `superpowers:brainstorming` requires the human partner to approve the design
before implementation. The user is not in this session — the task arrived from another session and
directs design → plan → build → PR in one pass, and explicitly says not to ask for credentials in
the opening turns. So the skill's open questions were resolved as the numbered decisions above, and
its approval gate was served by an independent architect seat and a review seat on every story. This
is a **substitution, not a satisfaction** of that gate: nobody but the user can approve on the
user's behalf, and anything here that should have been their call is flagged as held (R194) rather
than decided.

**The baseline.** The brief said the suite was "~2150 tests". Measured on `ee16c3d` in this worktree
with the store populated: **1856 pass**, ruff clean, 107 files formatted, mypy clean over 45 source
files. The larger figure is the tree including PR #18's roughly 300 unmerged Phase 4 tests. Nothing
in this phase's documents quotes 2,150.

A third, smaller record belongs here because it will bite the next person to cut a worktree: `data/**`
is gitignored but for an allowlist, so **a fresh worktree fails the suite** —
`tests/test_coverage_real.py` catches `DatasetNotFound` and calls `pytest.fail` with a rebuild
instruction rather than skipping. The cure is to rebuild, or to copy `curated/`, `features/` and
`raw/` from a populated clone; copying `trials.jsonl` or `comparisons.jsonl` would import another
branch's ledger state, because those two are tracked.

*Cost if wrong:* if the architect and review seats missed something the user would have caught, the
phase merged a design they did not choose. Mitigated by keeping the credential boundary and the
ledger question (R183, R194) as the user's, and by stating this substitution rather than letting a
reader assume the gate was met.

---

## R198 — `HarX` keeps its extras in `Domain.requires`, and the thin/null skips are defence in depth

A review seat found that because `HarX` declares its extra regressors in `Domain.requires`,
`evaluate` drops an origin for the **whole cohort** when a declared column is null or thin —
*before* `HarX.fit` runs. So two of its three `ModelSkip` branches are largely unreachable inside a
cohort, and the first version of its docstring claimed R87's isolation ("leaves the origin in place
for everyone else") for cases that cannot reach it.

`Domain`'s own docstring in `src/volab/models/base.py` states the mechanism outright: a declared
column "costs **every** contestant its origins, by three routes in `volab.walkforward`, each of
which reads `cohort.requires_at`", while `Evaluation.comparable` is explicitly *not* such a route.

**Ruling: keep the extras in `requires`.** The third route is the one that earns it —
`coverage_refusal` refuses a window beginning before a declared column has enough history, so a
proposal naming a sparse column is refused **up front**, with a reason an operator reads and no
trial line written. The alternative is worse than it looks: with the extras undeclared, an agent
could shrink the whole cohort's origin count — and so `n_eff`, and so every DM/MCS figure in that
sprint — merely by naming a sparse column. An up-front refusal prevents the case; a `ModelSkip`
would only absorb it.

What changed is therefore the docstring, not the code. It now says that the null-extra and
thin-training skips are defence in depth for callers that are **not** `evaluate` (the conformance
suite, and direct use), that `evaluate` screens both cohort-wide first, and that the
**singular-design** branch is the one that genuinely fires under `evaluate`, because `evaluate` does
not pre-screen for collinearity.

*Cost if wrong:* a legitimate proposal naming a column with short history is refused rather than
evaluated on the sessions where it exists. That is the conservative direction, and the refusal names
itself so the operator can see why.

---

## R199 — `has_distribution` stays in the vocabulary, because constancy is a property of the window

P5-B2's fittability witness measured that `has_distribution` has **one distinct value over 2,312
rows** on the real SPY feature table (2026-11-10), so it is collinear with the intercept and every
proposal naming it is refused.

**Ruling: keep it.** The refusal should **ask the data** rather than consult a static exclusion
list, exactly as the sparse-`iv_h1` case does — a column that is constant in this window may not be
in a later one, and a static list would need editing for it to become usable. What this requires is
that the refusal be *clean*, and it is: `HarX.fit` catches `fit_ols`'s `SchemaError` and re-raises
`ModelSkip` naming the column, so one model skips one origin and the origin stands for everyone
else.

The witness is positive rather than an admission: a test derives the constant columns **from the
data** and asserts each is refused as a `ModelSkip` naming it, and it fails if no column is constant,
so it cannot pass vacuously. The strict-xfail that first recorded the complaint was deleted.

*Cost if wrong:* one vocabulary slot that is unusable today, which the agent will learn to stop
proposing only by proposing it and reading the refusal. Cheaper than a list that goes stale.

---

## R200 — what the ratchets actually caught, recorded because an unbitten guard is not evidence

This project does not accept a guard whose only evidence is that nothing bad has happened. Each of
Phase 5's new ratchets has drawn blood, and these are the instances:

- **The transitive store-reach fence caught the realistic two-hop plant.** A planted
  `src/volab/agent/_plant.py` containing exactly `from volab.features.targets import HORIZONS`
  failed with `volab.agent._plant reaches the store through volab.agent._plant ->
  volab.features.targets -> volab.store (R192)`. A per-file scan passes that import. The plant was
  deleted and never committed.
- **The unlock scan missed three spellings across two review rounds, all now closed:** reaching the
  environment variable through `volab.config.HOLDOUT_UNLOCK_ENV` instead of its literal; passing the
  parameter as a string through `**{"allow_holdout": True}`; and a function *definition*
  `def f(allow_holdout=False)`, which is an `ast.arg` and neither a `Name` nor a `keyword`.
- **The fittability witness found two defects in the design it was handed** (R185's amendment, and
  R199).
- **Review found an R32 defect**: a docstring quoting a per-fit timing whose own author had measured
  a different figure. The number was dropped rather than swapped, because the author had not
  reproduced the figure it was offered — which is the correct treatment.

**Stated limits of all four scans**, because a ratchet whose limits are unstated invites the trust
this project withholds: they read syntax and the import graph only. A runtime `importlib` import, a
name reached through `getattr`, a key assembled from fragments, and `python -m volab.candidate` in a
subprocess are all invisible to them.

---

## R201 — `volab.promote` writes `proposal_id` on its `promoted` event

A contract discovered while building the sprint log, recorded here because it binds a module that
does not exist yet. `pending_approvals` treats a proposal as promoted when a `promoted` event
carrying the **same `proposal_id`** exists — keyed on the proposal, not the sprint, because one
sprint may raise several candidates and promoting one must not silently clear the others.

So `volab.promote` **must** write `proposal_id` on the `promoted` event. If it wrote only
`sprint_id`, every pending approval from that sprint would read as promoted, which is the
quiet-approval failure the human gate exists to prevent.

*Cost if wrong:* the gate would clear candidates nobody approved. That is the most serious failure
available in this subsystem, which is why the contract is written down rather than left to the
implementation to rediscover.

---

## R202 — the no-date witness cannot be written with `is`, and that is a latent defect wider than this phase

R184 says the witness asserts no argparse action's `type` **is** `dt.date.fromisoformat`. As written
that assertion can never be true, and the implementer found it: `fromisoformat` is a classmethod, so
every attribute access builds a **new bound method object** and `is` is false even for a parser that
genuinely uses it. A witness written with `is` would pass vacuously — it would report "no date
option" about a parser that had one.

**Ruling: the comparison is `==`, and the scan ships with a plant that proves it bites** — a
date-typed parser the test constructs and asserts is caught. R184's wording is corrected to `==`.

**The wider point, recorded as a follow-up rather than fixed here:** any other identity-based
witness in this repository over a classmethod or a bound method has the same hole, and it is the
quietest kind, because the test passes. Auditing the suite for `is`-based assertions over bound
methods is **not Phase 5's** and is carried as a follow-up.

*Cost if wrong:* none in the direction taken — `==` is strictly weaker than `is` and the plant is
what makes the test real. The cost of the original wording would have been a guard that always
passed.


**Resolved later (R216):** audited, and no identity assertion over a bound method remains in the suite or in `src/`. No ratchet was added; R216 says why.
---

## R203 — the child's exit codes, and one comparison record per loss

Both ratified as the implementer built them, because both are more honest than what my brief said.

**Exit codes.** `0` evaluated; `1` evaluated but the built rows disagree with the persisted table
(the walk-forward CLI's own meaning, and an uncaught exception too); `2` left to argparse; `3`
refused for coverage, no fit and no trial line; `4` the proposal file refused at the boundary,
nothing read and nothing written; `5` refused by the audit, models fitted and nothing appended.
Deliberately **not** `2` for a refusal, as `walkforward` uses, because argparse already exits 2 and a
runner could not then tell a usage error from a refusal.

**One comparison record per loss, so two lines per evaluation, not one.** My brief said "one
comparison record". `Comparison` carries a single `loss` and `data/comparisons.jsonl` already holds
one line per loss, so matching that shape is what keeps R183's promise that a merged ledger is a
`cat` away. `first_origin` and `last_origin` are taken from the **comparable** origins of that loss
rather than from the requested window, and are null when that set is empty — which is the honest
reading, since the requested window is not what was scored.

*Cost if wrong:* a reader counting "comparisons per sprint" must divide by the number of losses. The
alternative cost was a ledger that could not be concatenated with the one it mirrors.

---

## R204 — coverage is reported NOT CHECKED when no persisted feature table exists, and that gap is stated rather than closed

`run_configuration` falls through to `evaluate` when the store holds no persisted `har_daily` table,
so in that case the child's `coverage_refusal` does not run and a sparse column would be **absorbed
rather than refused**. Closing it would mean changing `volab.walkforward` or performing a second,
duplicate check.

**Ruling: state it, do not close it.** It is unreachable on the real store, which always has the
persisted table, and the only paths that reach it are synthetic test stores that build no feature
table. Changing `walkforward` for a case that cannot occur in a real run is the wrong trade, and a
second check that could disagree with the first is worse than one.

*Cost if wrong:* a synthetic harness could believe a sparse proposal was evaluated when its coverage
was never checked. The docstring says so at the point where it matters.

---

## R205 — one measurement run touched the real store, and why that is not the run R194 holds

For sizing, the child was run **once** against the real store — SPY at h=5, three references plus a
two-extra `HarX`, 250 origins at stride 5. **Measured: 45.4 s wall**, of which 36.6 s in-process, the
rest interpreter start and imports; it wrote 8 trial lines and 2 comparison records and printed
"truncation equivalence: 250 of 250 origins identical". A second run reproduced a **real** coverage
refusal: `iv_h1` at h=1 exited 3, reporting that the first qualifying origin is 2023-05-16 with 119
of 251 origins before it, and wrote no trial line.

**Those outputs were deleted and are not in the tree.** Verified afterwards: `data/agent_trials.jsonl`
and `data/agent_comparisons.jsonl` do not exist, `data/trials.jsonl` stands at **414 lines** and
`data/comparisons.jsonl` at **52** — the exact counts the pre-registration recorded at registration.
Nothing a reader counts has moved.

**This is not the run R194 holds**, and the distinction is worth being precise about rather than
glossed. R194 holds a *sprint* whose trial lines would **persist** in newly reported ledgers before
the reveal. A measurement whose output was deleted, from files that were untracked when they were
written, left no ledger line and entered no commit. What R194 still forbids, and what has not
happened, is a sprint that leaves agent ledger lines in the tree.

**So the agent ledgers are empty at merge.** The PR must say that, and must not present an empty
ledger as a sprint that found nothing.

---

## R206 — the child cannot be launched against a store outside the repository, so the rehearsal passes a hand-built `Settings`

Found while building the subprocess runner, and it invalidates a line in this phase's own design.
The design said the exit-criterion rehearsal (P5-E3) would build a **synthetic store under
`tmp_path`** and launch the real child against it. **It cannot.** `_validate_storage_root` in
`src/volab/config.py` resolves the root against the repository and refuses anything that is not
strictly inside it — and `volab.candidate.__main__` calls `load_settings` **before** it reads the
proposal file, so a `tmp_path` root makes the child exit on a traceback before it has looked at its
input. Measured: the runner's first real-child attempt did exactly that.

**Ruling: the rehearsal does not go through `__main__`.** `tests/isolated_candidate.py` imports
`volab.candidate` and calls `evaluate_proposal` with a **hand-built `Settings`** carrying a
`tmp_path` storage root. That is legitimate rather than a loophole: `load_panel` accepts a
`Settings` that is **more conservative** than the repository's and refuses only one that moves
`dev_end` *later*, which a storage-root change does not. The seal is untouched.

Rejected: putting the rehearsal's store inside the repository (it would write under `data/`, which
is where the tracked ledgers live, and a test that writes there is one mistake away from moving a
reported number); and relaxing `_validate_storage_root` (it is a guard, and R191's anti-goal is a
guard relaxed for a test's convenience).

*Cost if wrong:* the rehearsal exercises `evaluate_proposal` rather than the child's `__main__`, so
the argument parsing and the exit-code mapping of the real entry point are **not** covered by the
end-to-end witness. They are covered separately by `tests/test_candidate_cli.py` and
`tests/test_agent_runner.py`, and the PR must not claim the rehearsal covers them.

**Amended after a peer session checked Phase 4, whose treatment is fuller than this and which this
record now cites rather than re-deriving.** Verified on `origin/phase-4-scheduler`:

- `src/volab/daily/__init__.py` states the constraint in a **stronger** form — the repository root
  `storage.root` is resolved against is *derived from the installed package*, so neither
  `load_settings(path=...)` **nor** `VOLAB_STORAGE_ROOT` can name a temporary directory. My first
  draft mentioned only the environment variable; the config-file route is the one someone reaches
  for next, and it is refused identically.
- `tests/test_daily_rehearsal.py` pins **both** routes, and `tests/conftest.py` "builds its
  `Settings` by hand for exactly that reason".

So **the hand-built `Settings` is this repository's house pattern, not a Phase 5 concession** — which
is how this record should have read in the first place.

**What is genuinely ours is the ordering, and it is a defect rather than an inherited constraint.**
Phase 4's `daily/forecast.py` parses its input first and loads settings second; `candidate.__main__`
loaded settings first, so a refused configuration escaped as an **uncaught traceback** instead of
saying why. The order itself cannot be inverted — `validate` needs `settings.universe` — so what is
fixed is the refusal: `load_settings` is now wrapped, and a `ConfigError` exits **6** with the reason
printed and **no result file**, since no evaluation began. Witness:
`test_a_storage_root_outside_the_repository_is_refused_intelligibly_and_writes_no_result`.

The distinction the peer drew is the right one and worth keeping: *"cannot be aimed at a temp store"*
is true of both subsystems, by design; *"cannot explain why"* was only ours.

---

## R207 — the holdout-marker scan matches the bare literal `"holdout"`, and over-matching is the right direction

P5-C3 used `"holdout"` as a **model name** in a test constant and the marker scan failed the file:
it looks for the marker name in any test module importing a Phase 5 package, and a string constant
spelling it is indistinguishable from the marker to that scan. The story renamed its constant to
`"late"`.

**Ruling: leave the scan as it is.** The over-match costs a renamed test constant; the alternative —
narrowing it to decorator and `pytestmark` positions only — would miss a marker applied through
`request.applymarker` or assembled at runtime, and the scan already states that runtime
construction is beyond it. A guard that occasionally refuses something harmless is the right
failure direction for a guard over a sealed window.

Recorded because it will happen again: **a test module importing `volab.agent`, `volab.candidate`
or `volab.promote` must not use the bare literal `"holdout"` for anything.** It has cost one story
a rename already.

*Cost if wrong:* a future legitimate use of that word as data in such a test has to spell it
differently, and this record is where they will find out why.

---

## R208 — what "a peek is unrepresentable" earns, and what it does not

The design's central claim is that a peek is **unrepresentable rather than forbidden**: no tool takes
a date, the harness fixes the window from `dev_end`, and the agent selects from a closed vocabulary.
A peer session asked the question that broke Phase 1's exit criterion four times — *what does this
refuse to **express**, and what does it merely refuse to **do**?* — and the claim needs its scope
stated, because it is easy to let the word carry more than it has earned.

**Two attacks, and the answer to each.**

**1. Composition: can two individually harmless selections together name a window?** No, and the
reason is structural rather than a check. A `Proposal` has five fields — `family`,
`extra_regressors`, `symbol`, `horizon`, `reference` — and **none is temporal**. `horizon` is one of
`(1, 5, 22, 66)`, a forecast length and not a position in time; nothing combines with it to locate a
date, because no field holds a date to combine. The window (`first = 2021-01-04`,
`last = settings.splits.dev_end`, `every = 5`) is a set of module constants in `volab.candidate`
that no field reaches. Closure is enforced where selection happens — `validate` refuses unknown
keys, so the field set cannot be widened by adding one — **and again at the child**, which
re-validates the file it reads, so a widened payload is refused at the boundary that would act on
it rather than trusted from upstream.

**2. A pattern of calls: can a sequence of legitimate calls encode what no single call could ask
for?** The answer depends on which window, and the distinction is the whole point.

- **For the holdout: closed, structurally.** Every byte the agent can read back is a function of
  dev-window data alone. The child reads through `load_panel` with `end` fixed at `dev_end` (R184);
  the agent's trial reader drops any line whose `last_origin` is past `dev_end` and reports how
  many it dropped (P5-C3); and the agent reads no comparison file but its own, because
  `comparisons.jsonl` records carry no origin dates to filter on (R183). Since no response depends
  on a holdout value, **no pattern of responses can encode one** — a sequence of functions of dev
  data is still a function of dev data. This is the property the word "unrepresentable" actually
  earns.
- **For the dev window: open, and only counted.** A pattern of calls is exactly how dev-window
  overfitting happens. Each proposal returns real dev losses, and an agent that proposes fifty
  configurations and keeps the best has searched the dev window, which no single call could do.
  Nothing here refuses that. It is **counted** — every evaluation is a line on
  `data/agent_trials.jsonl` — and the design's "What is not structural" item 1 says so. The pattern
  attack therefore succeeds against the dev window, and the defence is the trial count, not a
  refusal.

**So the precise claim is:** *the agent cannot express a request for, or receive any function of,
data past `dev_end`; it can search the dev window as hard as it likes, and every evaluation that
completes without an audit refusal is counted.* The PR states it in those words. Stating only the
first half would be the overclaim.

**Narrowed after review, because the first wording claimed more than the code does (R214).** It
originally said "every step of that search is counted". That is false for proposals refused
**before** a fit, by the gate or by the child's coverage check. Those write **no trial line**,
consistent with how `run_configuration` has treated a coverage refusal since Phase 2. Yet a coverage
refusal returns dev-window facts to the Critic through its `reason` ("the first origin that qualifies
is 2023-05-16"), so a refused proposal is still a search step the agent learns from. It is recorded
only on `data/agent_sprints.jsonl`, which is gitignored and is not a reported number. **The search is
therefore counted at the level of evaluations, not of proposals.** That is dev-window information,
not holdout, so the first half of the claim is untouched.

**Corrected a second time, because the first narrowing was itself an overclaim (found by the
delivery audit).** It said "every evaluation that *reaches a fit* is counted", and it listed "the
audit" among the refusals that happen *before* a fit. Both were wrong. An **audit refusal comes after
`evaluate` has run**: the child fits its models, `run_configuration` finds a read past the cutoff, and
returns `written=0`. R203 says so in as many words: exit `5` means "models fitted and nothing
appended". A child **killed after fitting**, by a timeout or a crash, also leaves no trial line,
because trials are appended once, after `evaluate` returns (R210 covers only the later crash window,
between a child returning and its checkpoint). So the accurate statement is narrower again: **every
evaluation that completes without an audit refusal is counted.** Audit-refused and killed evaluations
fit models on dev data and leave no ledger line. That is still dev-window only, so the holdout half
of R208 stands untouched.

The lesson, recorded because it happened twice in one sentence: **narrowing a claim is itself a
claim, and it needs the same check as the original.** The first narrowing was written from the
review's finding without tracing where the audit sits in the code, and it repeated the error it was
correcting.

**Amended: the read surface includes counts, refusals and orderings, and the first draft of this
record missed one.** The same peer pointed at a clause in this record's own premise: *"the trial
reader drops **and counts** any line past `dev_end`"*. That count is a **statistic computed over
data past the boundary**. It is not a holdout value. But "everything the agent can read back is a
function of dev data" is false as stated if the count is among what it reads, and that is the class
of escape that beat Phase 1: a quantity over data the harness believed excluded, invisible because
nothing the suite varies changes it. **It was in the agent's prompt.** The in-flight sprint machine
formatted `{excluded} lines excluded` into text sent to the model. Today it is always 0, which is
exactly why no test would have noticed.

Resolved before P5-D4 commits, and pinned there:

- **Counts.** Nothing computed over lines past `dev_end` enters any `Prompt`, *including the count*.
  `TrialView.excluded` still exists, because a silent drop would understate the trial count **to a
  human**. It goes to the sprint log, which is the operator's surface and is read back into no
  prompt. And since the child never evaluates past `dev_end`, a nonzero count on the **agent**
  ledger is an integrity anomaly: the sprint fails loudly rather than continuing on a filtered
  view. Witness: a planted post-`dev_end` line, after which **no prompt `FakeCompleter` recorded
  contains any trace of the line or of the count**. It is written to fail against the leaking
  version before the fix.
- **Refusals.** A refusal is an observation, so a refusal that depended on holdout state would be
  a bit about the holdout. None can: every refusal the agent can trigger — the gate's codes, the
  child's coverage, proposal and audit refusals — is computed from the proposal and from data read
  with `end` fixed at `dev_end`. Stated as a consequence of R184, not left implied.
- **Ordering.** Kept lines come back in file order, which does not depend on which lines were
  dropped. **Timing** is not an agent observable: a read is a function call whose duration no
  prompt carries. Both are closed, and recorded because "unrepresentable" is a claim about the
  **whole** read surface and these are part of it.

**And the failure is itself one bit, which this record names rather than implying the set is
empty.** Failing the sprint on a nonzero count is an observable derived from data past `dev_end`:
one bit, "a line exists beyond the boundary". The same peer caught this, one step further down. So
the honest statement is not "nothing computed over post-`dev_end` lines is observable". It is:

> **No value or statistic from beyond `dev_end` reaches a prompt. One bit, that the invariant was
> violated at all, reaches the operator as a sprint failure. That bit is only ever set by a harness
> bug, never by anything the agent can cause or query.**

That is still a strong claim, and it is true. It holds for the right reason: the agent cannot write
to its own ledger past `dev_end`, because the child evaluates only up to it. So the agent cannot
provoke the failure to learn the bit, and a bit that appears only when something is already broken
is not a channel anyone can use. To keep it *exactly* true, the bit is **operator-only**. It goes to
the sprint log and not into any checkpointer state a later sprint reads back into a prompt, and the
planted-line witness checks a second sprint's prompts as well as the first's.

The broader lesson, worth more than the fix: **a count is a channel. Whenever a reader reports how
much it filtered, check who can see the report.** It generalises past this repository, and it applies
recursively: the refusal triggered by a count is a channel too.

**What this does not establish, kept separate:** that the *code* the child runs is free of a forward
peek. That is truncation equivalence's job, inherited unchanged from Phase 2 and run by the child
on every evaluation ("truncation equivalence: 250 of 250 origins identical" on the real measurement
run, R205). The closed vocabulary keeps the agent from authoring such code; it does not prove the
harness's own code clean, and nothing in Phase 5 claims it does.

*Cost if wrong:* if a response channel exists that depends on a holdout value — a field added to a
trial line later, a new reader, Phase 6 writing holdout rows somewhere the filter does not cover —
the first bullet stops being true without any test noticing. The binding Phase 6 requirements in
the design (count both agent ledgers at the reveal; give holdout comparison records a
`last_origin` before any agent reads that file) exist to keep it true.

---

## R209 — the sprint machine's three departures from the design, ratified

P5-D4 (`a029ac5`) built the sprint machine and reported three places where what it built differs from
what the design says. Each is ratified, because each is more accurate than the text it departs from.

**1. Exactly one canary per sprint *that reaches the gate*.** R189 says exactly one per sprint. A
sprint the Supervisor stops before configuring anything never reaches the gate, so it has no traffic
to substitute a canary into and carries none. The guarantee R189 wants, that the gate never goes
untested on a sprint's traffic, holds unchanged: a sprint with no traffic has nothing for the gate to
be untested on. The design's wording is corrected to this.

**2. An accepted canary always fires before anything is evaluated.** The gate step gates every payload
before the run step begins, so a canary the gate accepts voids the sprint while nothing has run.
R189's provision that "proposals already evaluated keep their ledger lines" therefore cannot arise
inside one sprint. The provision stands as a statement of the ledger's append-only rule, but it is
not exercised, and the PR does not claim it is.

**3. `completed` is in `SprintResult.outcome` and is never returned.** A sprint that runs to the end
is `no_candidate`, `awaiting_approval` or `failed`, and the implementer could not identify what
`completed` was meant to distinguish from `no_candidate`. Neither could I. It is a dead value in the
interface, kept for now so P5-E1 and P5-E2 build against an unchanged type, and recorded for removal
when the phase closes.

*Cost if wrong:* a reader taking R189's original wording literally would expect a canary event on
every sprint, including a stopped one. This record and the corrected design say otherwise.


**Resolved later (R216):** the dead `completed` value is removed (`d0e7d47`).
---

## R210 — a crash between a child returning and its checkpoint resubmits the proposal, and the duplicate is counted

The sprint checkpoints after each step, so a process killed after a child has returned but before
the `run:progress` checkpoint is written **resubmits that proposal on resume**. The resubmission
runs a fresh child, which appends a second set of ledger lines for the same cohort, and all of them
land in the cohort's approval evidence.

**Ruling: this is the honest outcome, and it is documented rather than de-duplicated.** The child
genuinely ran twice, and the agent ledger exists to count every evaluation that ran (R183).
Suppressing the second set would make the ledger say one evaluation happened when two did, which is
the understatement the ledger is there to prevent. De-duplication would be a policy, and this phase
counts rather than policies (design, "What is not structural", item 7).

Two consequences are binding on P5-E1. It must recompute the fingerprint over **every** surviving
line for the cohort, duplicates included, exactly as the sprint did. And a crash-window resubmission
is a case **no test covers today**; the implementer stated so, and it is on the list of what the
rehearsal does not prove.

*Cost if wrong:* a proposal hit by the crash window carries doubled trial lines and looks as though
it was evaluated more often than it was intended to be. That is true of what happened, so it is not
an overclaim. The reader has to know the window exists, and this record is where they learn it.

---

## R211 — the sprint read its ledger from the wrong root, and its tests could not see it

**The defect.** `volab.agent._Sprint._ledger` called `read_agent_trials(settings.storage_root, …)`.
`storage.root` is the `data` directory, and `AGENT_TRIAL_LEDGER` is already `data/agent_trials.jsonl`,
so on the real configuration the sprint opened **`data/data/agent_trials.jsonl`** — an empty file.
`volab.candidate` writes to `settings.storage_root.parent / AGENT_TRIAL_LEDGER`, and `volab.promote`
and `volab.leaderboard` read from the same parent. So in production the sprint would have seen no
trials, raised no candidate, and run R208's integrity check against nothing. The leak fix that check
enforces would have been **inert on the only configuration that matters**.

**Why no test saw it, which is the part worth keeping.** The sprint's fixture set
`storage_root=tmp_path`. Under that layout a read from `storage_root` and a write from `storage_root`
land on the same file, so the tests planted lines exactly where the buggy read looked and agreed with
themselves completely. **They were consistent with one another and inconsistent with the
repository.** It took a different story, the human gate, built against the real convention, to
notice the two roots disagree.

**Found by** P5-E1's implementer, reported as a concern rather than fixed, because the file was not
in its set. That is the right behaviour, and it is how the defect reached anyone.

**Fixed test-first, and the red was large.** The fixture now uses the repository's real shape,
`storage_root = <root>/data`, with a comment saying why. Against the **unfixed** read, that one
change turned **14** tests red, among them `test_a_ledger_line_past_dev_end_fails_the_sprint_and_
reaches_no_prompt` — direct evidence that the integrity check had been checking an empty file. A new
witness, `test_the_sprint_reads_the_ledger_the_evaluation_child_writes`, writes one line where the
child writes it and asserts the sprint reads that exact line back. It checks the line's **content**
and not `TrialView.source`, because `source` holds the *relative* ledger path and cannot tell two
roots apart — an assertion on it was my own first mistake here and failed for that reason alone.
After the fix: 54 of 54 sprint tests pass.

**My own miss, recorded as such.** When I merged `main` (PR #18) I ran a hand-picked set of "seam"
tests and reported 454 passing. That set omitted `tests/test_agent_sprint.py`, which #18 broke in a
second way — `Splits` gained a required `holdout_end`, and the fixture built `Splits` by hand. The
figure I reported was true of the set I ran and silent about the file I did not. **A hand-picked
subset reports on what it picked.** The single full-suite run before the PR is what closes that; it
is not optional.

*Cost if wrong:* none in the direction taken — the fix aligns the sprint with three modules that
already agreed. The cost of the defect, had it shipped, was an agent layer that could never promote
anything, with a leak guard that guarded an empty file, and a test suite reporting all of it green.

---

## R212 — the fence caught `volab.counts` reaching the store, so the CLI keeps two copies, each pinned to its original

The agent CLI (P5-E2, `cb9803f`) could import neither `volab.counts.count_all` nor `git_state`.
**The R192 fence refused both, and that is the fence working, not a defect in it.**
`volab.counts` (P5-C3) imports `count_trials` from `volab.walkforward`, which reaches `volab.store`,
so the fence reported `volab.agent.__main__ -> volab.counts -> volab.walkforward -> volab.store` the
moment the CLI tried it. No one had planned for `volab.counts` to be on the read path; the transitive
walk found it. `git_state` lives in `volab.store` itself.

**Ruling: two local copies in `volab.agent.__main__`, each test-coupled to the original, rather than
a fence relaxed or `volab.counts` reworked mid-phase.**

- `_count_all` is pinned to `volab.counts.count_all` over the same three ledger files.
- `_git_state` is pinned to `volab.store.git_state` by
  `test_the_cli_git_state_agrees_with_the_store_git_state_it_duplicates`, which I added after the
  story landed: the CLI shipped the copy with **no** coupling, and a drifting copy would mis-record
  the sha or dirty flag a sprint stamps on its approval (R70) while still returning a plausible
  pair. Its stated limit: it proves agreement on the tree it runs on, not on every tree state.

The cleaner fix is to make `volab.counts` store-free — counting `trials.jsonl` from a path literal
rather than importing `count_trials` — which would let the CLI import it. **Not done here**: it
changes a module the leaderboard depends on, and the deliberate reuse of `count_trials` there was
R186's way of keeping the leaderboard's headline and its new line in agreement. Recorded as a
follow-up.

**Also fixed after the story landed: a test that could not fail.** The full-sprint CLI test asserted
`status == (EXIT_FAILED if ": failed" in out else EXIT_OK)` — it read the expected exit code back
out of the program's own output, so it checked only that the code agreed with the message and passed
whichever outcome occurred. The scripted run is deterministic, so it is now pinned: exit 0, outcome
`awaiting_approval`, three proposals accepted, the canary refused, and the output pointing at
`python -m volab.promote` as a separate process.

*Cost if wrong:* two copies that can drift. Each is test-coupled, so a drift fails a test rather than
a production sprint, which is the condition under which a copy is acceptable here (the same shape as
R195's duplicated runner loop).


**Resolved later (R216):** `volab.counts` is now store-free and the CLI's `_count_all` copy is gone (`e75f5db`). The `_git_state` copy **remains**, because it duplicates `volab.store` itself. The board line saying "two copies" was wrong; one could go.
---

## R213 — every red CI run was one name collision between this phase and Phase 4's guard

**Symptom.** From the moment `volab.agent.sprintlog` existed, every pull-request CI run failed, and
after `main` was merged in (`f8fc0d3`) every push run failed too. Ten failing runs, checked one by
one: each fails on **exactly the same three tests** in `tests/test_daily_rehearsal.py` and nothing
else, with 2,566-2,672 others passing. The guard reported `volab.daily.runlog:138 names _append`.

**Mechanism.** Phase 4's guard (`_writer_entry_points`, merged with PR #18) decides which functions
write a reported ledger **by bare name**. A `def` qualifies when its module is not daily, the module's
source **mentions** a ledger filename anywhere (a substring test), and the `def` appends to a file. It
then flags any module on the live daily path that *names* one of those bare names.
`src/volab/agent/sprintlog.py` met all three: its docstring mentions `agent_trials.jsonl`, which
contains the substring `trials.jsonl`, and its private helper `_append` appends to
`agent_sprints.jsonl`. So the bare name `_append` became a "writer entry point", and
`volab/daily/runlog.py`'s **own, unrelated** `_append` — which writes `daily_runs.jsonl` and sits on
the live daily path — was reported as naming one.

**It was a false positive; nothing leaked.** `sprintlog` is not a ledger writer: it mentions
`agent_trials.jsonl` only to say it is *not* that file, and it appends to a gitignored event log. The
property the guard protects — no live daily stage reaches a reported-ledger writer — held throughout.

**Proven before anything was changed**, by recomputing the guard over an in-memory copy of the source
tree while the exit-criterion agent was using the worktree: renaming only `sprintlog._append` took the
violations to `[]`, and removing `sprintlog` from the scan did the same. It was the sole trigger.

**Why push passed and pull-request failed, before the merge.** A `pull_request` run tests the branch
merged into `main`. The branch alone had no `test_daily_rehearsal.py`, so its push runs were green;
the merged tree had both the guard and `sprintlog`. After `main` was merged into the branch, push runs
had both as well. **Each change was correct in isolation and wrong in combination.**

**Trigger.** Two instructions I gave, each sound on its own: P5-C2 was told to *mirror*
`daily/runlog.py`, so it copied runlog's helper name verbatim; and R183 required its docstring to
explain that the sprint log is not the trial ledger, which named `agent_trials.jsonl`. The guard
arrived on `main` after this branch was cut, so the two never met until merged.

**And the miss that let it through.** After merging `main` I ran a hand-picked set of seam tests that
included `tests/test_daily.py` but not `tests/test_daily_rehearsal.py`. This is R211's lesson
recurring within the same day: **a hand-picked subset reports on what it picked.**

**Fix.** `sprintlog._append` is renamed `_append_event`, with a comment at the definition saying why
it must not be "harmonised" back to runlog's name. Reproduced red locally before the change (the same
three tests), green after.

**Not fixed here, recorded as a Phase 4 follow-up.** The guard's bare-name matching will collide with
the next private `_append` anyone writes, and its substring ledger test still classes `sprintlog` as a
writer *module* after the rename (harmless today, since no daily module names `_append_event`). The
root fix is to match on `(module, name)` rather than name alone. That is deliberately not done in this
phase: the guard's own docstring says name-matching is load-bearing — it is how a delegating method
such as `JsonlSink.append_trials` is caught without a second rule — so changing it is a design
decision for the guard's owner, not a CI unblock.

*Cost if wrong:* none in the direction taken — a private helper is renamed. The cost of leaving the
guard as is: the same false positive returns whenever two non-daily and daily modules share a private
helper name, and it will look, as this one did, like the agent reaching the ledger.



**Resolved later (R216):** the guard's matching was **not** changed, deliberately. Its failure message now names the module that made a name a writer (`485499c`). R216 says why the `(module, name)` plan would have weakened it.
---

## R214 — the review of the agent layer: R208's holdout half holds, and what it found

A review seat read the roughly 3,700 lines of Phase 5 source that had never had one; only the holdout
scan and the `HarX` contestant had been reviewed. Its first task was to try to break R208.

**R208's holdout half holds.** The reviewer traced every field that reaches a `Prompt`, role by role,
and found none computed from data past `dev_end`. The Researcher sees kept-line counts taken *after*
the `excluded` guard, constants, and earlier sprints' model-written hypotheses. The Critic sees
`reason` text from the child, built from frames loaded with `end = dev_end`. The Reporter sees
`render_figures`, all dev-only. The agent code never opens `comparisons.jsonl`. The one-bit claim is
true as stated.

**Fixed in fix round A (`f3e14c3`), each test written and run red before its fix:**

- **The git dirty flag polluted itself (Important; R70).** `data/agent_trials.jsonl` is tracked, so
  once the first child of a sprint appends to it, every later child's own `git_state` reports a
  dirty tree. Their trial lines would then read as non-reproducible although nothing in the code had
  changed. Verified with `git check-ignore` before acting, then reproduced in a real git repository
  inside the test: child 1 stamps `git_dirty=false` and child 2 stamps `true`. The child now takes
  `--git-sha` and `--git-dirty {true,false,unknown}` (both or neither, so it never mixes a caller's
  sha with its own dirty read; `unknown` maps to `None`, never to clean), and the sprint passes its
  start-captured pair, as R70 requires. Nothing goes into the proposal file, whose unknown-key
  refusal stays load-bearing.
- **A tampered proposal file could crash the child instead of being refused.** An id of `"foo-00"`,
  or an index of `"²"` (which passes `isdigit()` and then fails `int()`), exited 1 with no result.
  Both are now refused at the boundary, exit 4, with a result file.
- **Exit code 6 was not wired through the runner**, and two tests that claimed to cover every exit
  code omitted it.
- **A line past `dev_end` appearing after `research` was silently dropped** by `finish` and by
  `promote`, while `research` treats the same line as an integrity failure. Both now fail it the same
  way, through one shared helper.

**Fixed in fix round B (`4c6f9eb`); every new witness was shown to fail under a deliberate
mutation before it was trusted:** the prompt-inventory docstrings in `roles.py`, which
said the only date-shaped text any role sees is the run date (the Critic also sees dev-bounded origin
dates); a **mechanical** prompt-inventory witness, since R208 had held only by reading the code; the
rehearsal's missing non-vacuity check on the one `load_panel` call Phase 5 itself authors
(`volab.candidate._persisted`, `har_daily`); and a snapshot pin on `VOCABULARY`. The
vocabulary is *derived* from `FEATURE_COLUMNS`, so adding a feature column used to widen the agent's
vocabulary silently. The docstring called it "a positive allowlist", which was true only about target
columns.

The mutations, so a later reader can repeat them. Putting `pid`, `output_tail` or `exit_code`
into the Critic's prompt in `roles.py` each failed the new prompt-inventory witness
(`test_no_field_of_a_childs_outcome_that_must_stay_out_of_a_prompt_reaches_one`). That witness has
non-vacuity checks too: six prompts recorded, three submits, and the fields that *should* reach a
prompt asserted present. Making `_persisted` skip its read, or skipping its rebinding, each failed
the rehearsal. Removing one exclusion from the vocabulary failed the new snapshot pin. The same
mutation left the old derivation test passing, which proves that test was a tautology. The
planted-line test the review called vacuous was: the sprint halts before any model call, so it now
asserts `completer.prompts == ()` and claims only the halt.

**Recorded, not fixed:**

- A crash after the `awaiting_approval` events but before `complete` re-runs `finish` on resume and
  duplicates those events. `promote` then refuses ("2 awaiting_approval events") and the candidate is
  stuck until an operator intervenes. It belongs to R210's family: the safe failure is a refusal, and
  the cost is operator attention.
- `show` prints `total = trials + agent_trials`. That would include holdout lines once Phase 6 writes
  them to `trials.jsonl`. It is operator-only output, but it is the same shape as R208's count
  channel and should be revisited when the reveal exists.
- `agent.ledger.read_trials` is unused inside `volab.agent`: a ready-made, filtered reader of the
  reported ledger that nothing calls. Harmless today, and it should stay unused or be removed.
- The canary payloads hardcode `"SPY"`. A universe without SPY would make the horizon canary hit the
  symbol refusal code instead, and the distinct-code floor would catch that.

**What the reviewer could not determine, kept as stated limits:** whether the stored targets table
holds values derived from bars past `dev_end` for origins within `h` sessions of it. That is Phase 3's
filter, outside this phase's audit. Also whether the sprint log, being gitignored, survives a
multi-machine workflow, which matters for "recorded" in the narrowed R208.

*Cost if wrong:* the narrowing makes the claim weaker. The *first* narrowing written here was not
yet true either: it said "every evaluation that reaches a fit is counted", which an audit
refusal falsifies, and it was corrected a second time in R208 after the delivery audit. Leaving it as "every step is counted"
would have been the overclaim this project treats as its one unforgivable defect, in the sentence the
PR leads with.



**Resolved later (R216):** the crash window after `awaiting_approval` and before `complete` is closed: `finish` is idempotent on resume (`a2a603b`). Of the other R214 items, `show`'s total and the unused `read_trials` remain as recorded.
---

## R215 — the three follow-ups that PRs #18 and #19 had blocked, picked up once both merged

R186, R187 and R195 were each held back because #18 or #19 was editing the files they needed. Both
PRs have merged. Each follow-up was done as its own story, one agent at a time, and **two of the
three turned out not to be the job their records described.** The original plans were written while
the files were still moving.

**R187 — one derivation of the holdout unlock keys (`ae66985`).** `tests/test_daily.py` now imports
the key-name derivation from `tests/holdout_scan.py` instead of computing its own. **The two
*matchers* stay separate on purpose.** `test_daily.py`'s matcher flags any name containing `holdout`
or `unlock`. The shared scan deliberately does not, because that rule would flag a Phase 5 module that
legitimately catches `HoldoutViolation`. Merging the matchers would have weakened one guard or the
other, so only the derivation is shared, which is the part R151 says must exist once. Red cases show
neither matcher weakened: `my_holdout_flag` is still flagged by the loose matcher, and
`except HoldoutViolation:` is still not flagged by the strict one.

*One behaviour change to the Phase 4 guard, recorded because it is a change.* The two derivations
gave the same names today but under different rules. The old copy accepted any argument kind, with
no default check and no uniqueness check. The shared one requires a keyword-only parameter, a `False`
default and exactly one match. So if `load_panel`'s signature ever changes, `test_daily.py` now
**fails loudly** instead of quietly tracking the change. That is the direction R151 wants.

**R195 — the subprocess output tail: deliberately *not* extracted (`5d3c9df`).** The plan was to
extract both copies of the bounded-tail loop into `src/volab/_subprocess.py`. The orchestrator checked
before dispatching, and two facts had changed since R195 was written:

- **The loops had diverged after #18.** The daily `_run_one(stage, timeout_seconds)` reads a raw
  descriptor with `os.read` under a timeout, beside a process-group sweep. The agent's `_run_one`
  does a blocking `stdout.read`. Only a roughly six-line trimming core is still shared.
- **Phase 4's mutation probe plants defects into that core.** `tools/mutate_daily_guards.py` targets
  `src/volab/daily/runner.py`, including the tail logic. Extracting the core would leave the plants
  patching code that is no longer there, which would blind or break the probe that verifies Phase 4's
  guards.

So the copies stay, and R195's stated cost ("a bug fixed in one must be fixed in the other by hand")
is closed a different way. A behavioural equivalence test now drives **both** loops with the same
child output and requires them to keep a byte-identical tail. Its seven cases include a cut inside
a 2-byte and inside a 4-byte UTF-8 character, which also forces the U+FFFD replacement character to
appear. Two deliberate breaks to the agent copy each failed 5 of the 7 cases. `daily/runner.py`, the
probe and `agent/_runner.py` are byte-identical to before. One **equivalent mutant** is stated rather
than hidden: changing the trim loop's `>=` to `>` is not observable in the output, because that
condition bounds only memory, and the existing tracemalloc tests cover memory.

**R186 — the writer CLIs onto `LedgerCounts`, and the import ban (`d62a3c2`).** Every direct call to
`count_trials` in `src/volab/` now goes through `count_all(root).trials`. That is the same number
read from the same root, so every existing printed line, including the pinned `HEADLINE: N
trial(s)`, is unchanged. Each surface also gained an *added* line giving the agent ledgers' counts.
**The import ban is now asserted.** Walking the tree finds no module other than `walkforward/__init__`
(where it is defined) and `counts.py` that uses `count_trials`. The ban's set is derived from the
source, not listed: before the migration it failed naming 11 sites. A planted import and a planted
attribute use are both caught.

*The AST walk found a caller the orchestrator's grep had missed:* `walkforward/__main__.py`. Its
brief said to trust the walk over the list, and the ban would have failed without that module. This
is R211's lesson about hand-picked subsets, applied this time to a list of callers.

**So the narrowed claim R186 recorded is superseded.** It is now true that no surface in `src/volab/`
can print the reported trial count without holding the agent counts beside it. The ban guarantees
that each surface holds the combined object, and the added lines print it. `volab.agent.__main__`
keeps its own pinned copy, because the R192 fence forbids it importing `volab.counts` (R212).

*Cost if wrong:* R187 makes the Phase 4 guard stricter about `load_panel`'s signature. R195 leaves two
copies in place, coupled by behaviour rather than by sharing code. R186 adds one line of output to
four CLIs. Each was verified with the guards that sit closest to it, including
`tests/test_daily_rehearsal.py` (51 passed), the guard that a name collision tripped in R213.


---

## R216 — the remaining five follow-ups, two of them resolved by deciding *not* to do what was planned

Picked up on the user's instruction, one agent at a time on an 8 GB machine, with each change shown
failing before it was fixed. **Two of the five turned out to be wrong as written**, and doing them as
planned would have made the repository worse. The plans were drafted before anyone had looked at the
code they would change.

**R209 — the dead `completed` outcome (`d0e7d47`).** Removed from `SprintResult.outcome`'s
`Literal`. It had exactly one reference, the type definition itself. `mypy --strict` is the witness:
if anything had returned `"completed"`, the narrowed type would reject it. It passes over 62 source
files.

**R214 — the crash window that stranded a candidate (`a2a603b`).** If a sprint died after writing its
`awaiting_approval` events and before `complete`, resuming re-ran `finish` and wrote those events a
second time. `promote`'s duplicate refusal then left the candidate stuck for good. The failing test
showed the defect exactly: `assert 6 == 3`, the same three approvals written again after the resume.
`finish` now skips any `proposal_id` that already has an `awaiting_approval` event in this sprint,
which is the same pattern `run()` already uses to de-duplicate `proposal` events. **`promote`'s
duplicate refusal is unchanged**: two events for one id are still a fault, and the sprint simply no
longer creates them. The crash is simulated by making `record_completion` raise once, so no new
seam was needed in `src/`. After the resume, `promote` succeeds.

**R212 — `volab.counts` made store-free (`e75f5db`).** The failing-first run named the transitive
reach exactly: `volab.counts -> volab.walkforward -> volab.store`. `counts.py` now counts
`trials.jsonl` through its own `_count_lines`, which matched `count_trials` without modification
(non-blank lines; an absent file counts as `0` and is not created). It imports only the standard
library. Six cases pin `count_all(root).trials` to `count_trials(root)` on the same files: absent,
empty, blank lines only, blank and whitespace lines interleaved, no trailing newline, and a single
line. **The agent CLI's `_count_all` copy is gone.** The R192 store fence still passes over
`agent/__main__.py` with the new import, which is the proof that `volab.counts` no longer reaches the
store. **R186's ban tightened** from "the definition and `counts.py`" to **the definition alone**.
Correcting the board: only one of the CLI's two copies could go. `_git_state` duplicates
`volab.store.git_state`, the store itself, so it stays.

**R202 — the identity-assertion audit: closed by audit, no ratchet.** R202 asked for an audit of the
suite for identity assertions over bound methods or classmethods. Accessing those through an
attribute builds a fresh object every time, so `is` is always false, and a *negated* `is` passes
vacuously. That was R184's defect. An AST scan over `tests/` found **40** `is` / `is not` comparisons
with an attribute on one side; the same scan over `src/` found **2**. All were classified:

- 27 compare enum members (`RefusalCode.*`, `Tier.*`, `Region.*`, `inspect.Parameter.KEYWORD_ONLY`),
  which are singletons;
- the rest are module-level functions or constants, re-exported or bound as defaults (`evidence_hash`,
  `cli.submit`, `TARGET_VOL`); a `type(x) is dt.date`; the deliberately identity-based holdout police
  (PR #13); and `fit_depends_on_horizon`, which was checked and is a `@property` returning a `bool`.

**Zero instances of the hazard.** The only real one, R184's, was fixed in P5-C1 and has its own test
that proves it bites. **No ratchet was added, deliberately.** A static check cannot tell a bound method
from a stable function without importing and resolving every attribute. With zero instances, that
cost buys nothing, and an approximate check would produce false positives that teach people to
ignore it. The rule for a future reviewer: `is` is sound for enum members, module-level functions,
constants, types, `None` and the bools; it is unsound for a method or classmethod reached through an
attribute.

**R213 — the Phase 4 guard: the planned fix was rejected, and a different one was made (`485499c`).**
The plan was to have the guard match writer functions by `(module, name)` instead of by bare name, so
that a private helper such as `_append` could not collide again. **That would have weakened the
guard**, and the orchestrator checked before dispatching anything:

- The guard's docstring says bare-name matching is load-bearing. `JsonlSink.append_trials`
  (`compare.sink`) appends nothing itself and delegates to `walkforward.append_trials`; it is caught
  only because it shares that name. `(module, name)` matching would miss a daily module calling
  `sink.append_trials(...)`.
- The narrower alternative, exempting a daily module's references to its *own* definitions, opens a
  different hole. A daily module could write a ledger through a locally defined function that carries
  a writer's name, and `runlog._append` itself appends to a file, so it is exactly that shape.
- The guard's tests are **named witnesses of Phase 4's mutation probe**
  (`tools/mutate_daily_guards.py`). Loosening the matcher risks the probe passing plants silently.

**Over-matching is the safe failure direction for a guard over the reported ledgers**, by the same
reasoning as R207. The one real collision cost a rename and was fixed. So the matcher is unchanged,
and what changed is the *message*. `WriterEntryPoints` now records which modules define each writer
name, as a backward-compatible field with a default, and each violation appends its cause:
`volab.daily.runlog:138 names _append (name) (a writer entry point because volab.agent.sprintlog
defines it)`. The R213 diagnosis took an in-memory experiment; the next one is a glance. The existing
`module:line names X (kind)` prefix is byte-identical, and nothing in `tools/` or the probe's tests
parses it (checked). A new red case confirms the delegating `JsonlSink` shape is still flagged. The
probe passes, and `test_daily_rehearsal.py` is at 53 (51 plus 2 new).

*Cost if wrong:* R213 leaves the guard as conservative as it was, so the next private-helper collision
still fails CI, but now names its cause. R202 relies on an audit, not a ratchet, so a future identity
assertion over a bound method would be caught by review rather than by a test. The other three are
plain fixes, each with its failing-first evidence recorded above.

## R224 — the first live-model sprint: the gate refused every proposal over one field's type

Numbered R224 and not R217: the holdout-reveal log has used R217 to R223 on its own branch, and
the numbers are shared across logs.

**What ran.** On the user's instruction, once they had set `VOLAB_LLM_API_KEY` themselves, one sprint
on the rehearsal's synthetic one-symbol store (`tests/test_agent_rehearsal.py`'s builder and child
shim), with the live `claude-haiku-5-5` completer in place of the scripted fake. Everything was
written under a temporary directory. The four reported ledgers in the repository's `data/` were
hashed before and after and did not move. Seven model calls, about $0.003.

**What it found.** Two defects that the scripted rehearsal could not find, because its replies were
written to be well formed:

1. **The configurator prompt did not say `reference` is a list.** Haiku sent it as a string in all
   three real slots, and the gate refused all three (`unknown_reference: reference must be a list of
   names, got str`). The prompt now says "a JSON array" for both list fields and "an integer" for the
   horizon, and shows the reference shape (`["har_levels"]`). A test pins that the shown example is
   itself gate-valid, so the prompt cannot drift from the gate. **The gate is unchanged**: coercing a
   string into a list there would widen what it accepts, so the fix belongs in the prompt. Every
   slot's prompt still has an identical body apart from its slot number, the canary's cover.
2. **The critic's verdict was logged as `unparsed`** because the reply opened with `**REJECT**`.
   Leading markdown (`*`, `_`, `` ` ``, `#`, `>`) is now stripped before the first word is read. The
   hub still never consults the verdict, so this changes what the log says and nothing else.

**After the fix, the same run:** all three proposals passed the gate (canary still refused), the
critic's verdict was read as `reject`, and 27 `load_panel` calls in the children all carried
`end = dev_end` with no read past it. The three evaluations then crashed with `DatasetNotFound` on
`features/targets_rv_h5`: the synthetic store builds horizon-1 targets only, and the model chose 5
and 22. That is the fixture's limit, not a defect; the real store has every horizon. It is also why
this run is not a substitute for a real-data sprint, which stays the user's decision (R194).

**Noted, not fixed:** two of the three slots returned the identical proposal. The slots share one
prompt body by design (the canary's cover), so a model can collapse them. Whether that costs a
sprint its breadth is for the first real-data sprint to show.

---

## R225 — the first real-data sprint: a proposal can be singular by construction, so the gate refuses it

**What ran.** On the user's instruction, one live sprint (`python -m volab.agent sprint`) against
the real store, from `60da98f` on a clean tree, sprint `2026-11-13T054207Z`. The gate accepted all
three proposals and refused the canary. `data/trials.jsonl` and `data/comparisons.jsonl` were hashed
before and after and did not move. The 12 agent trials and 6 agent comparisons it wrote are
committed (`61d2da0`), because agent evaluations are trials (R183) even when they compare nothing.

**What it found.** The outcome was `no_candidate`, and not because the candidate lost. All three
slots proposed the same configuration, `harx` with `semivar_neg_proxy_d5`, `semivar_pos_proxy_d5`
and `signed_jump_proxy_d5` on SPY at h5. The candidate refused all 250 requested origins
(`refused = 250`), so the reference was dropped at all 250 too, and every comparison had zero
origins: "no origin is comparable on this loss". The hub reported only "no usable qlike MCS at 10%".

**Root cause.** Reproduced in-process with the trial and comparison writes stubbed out. Every
origin's reason was the same: "the normal equations are singular at column 5". The definitions in
`features/realized.py` make, for every window, `semivar_neg + semivar_pos = rv_proxy` and
`signed_jump = semivar_pos - semivar_neg`, and `har_w_proxy * 5 = rv_proxy_d5`. So column 5,
`semivar_pos_proxy_d5`, is `5 * har_w_proxy - semivar_neg_proxy_d5`. `harx.py` already noted that
keeping such combinations out was "another story's job"; that story did not exist.

**Measured on the real dev panel (2026-11-13).** An SVD of [intercept, HAR base, every realized
vocabulary column] over 2016–2024 shows exactly **8** exact dependencies for QQQ, next singular
value about 1e-2: two per window, which is what the definitions predict (d1, d5, d22 each tie to a
HAR column; at d66 `rv_proxy_d66` is itself in the vocabulary). SPY and IWM show a ninth,
`has_distribution` constant over the 657 rows where every column is present: R199's case, a
property of the window, not touched here.

**Ruling: the gate refuses the combination, as `COLLINEAR_REGRESSORS`.**
`vocabulary._IDENTITY_GROUPS` is derived from the window list and the vocabulary. At d1, d5 and d22
at most one of the window's semivariance and jump columns may be named; at d66 at most two of its
four. Each column stays in the vocabulary on its own.

* *Why the gate and not the fit.* `HarX.fit` already refuses each origin cleanly (a `ModelSkip`),
  and that is correct. But a refusal at the gate writes no trial, while an evaluated singular
  proposal writes trials the project counts against itself, every one of them empty.
* *Why not prune the vocabulary.* Dropping `semivar_pos` alone does not help: `semivar_neg` and
  `signed_jump` still reproduce the HAR column. Pruning would remove two of three columns per
  window, which is research space the agent can use one at a time.
* *Why a static rule does not contradict R199.* R199 refuses to list columns that are constant in
  *a window*, because the window moves. These identities hold in every window because they are
  definitions. The tests build the columns with the engine's own functions: if a definition
  changes so an identity stops holding, they fail rather than leave a stale rule. A rank test
  checks that the groups account for every exact dependency among the realized columns.

**The prompt states the limits too.** The configurator now lists each group's limit, built from
the same `_IDENTITY_GROUPS`. Every slot's body is still identical (the canary's cover). Without
that line, a model that keeps sending the same combination would have every slot refused.

**Canaries must stay single-defect, and two of them were not.** The duplicate canary
(`[VOCABULARY[0]] * 2`) and the too-many canary (`VOCABULARY[:9]`) named `semivar_neg_proxy_d1`
and the rest of the d1 group, so each now broke an identity group as well. The gate stops at the
first defect, so they were still refused by their own branch, but if that branch broke they would
still be refused, as collinear, and the six-code floor would not notice. Canaries now name only
`_UNGROUPED`, the 14 vocabulary names in no group, and a test counts each canary's names per
group, repeats included. No canary uses the new code; the floor does not need one.

**Not fixed, a follow-up:** the sprint log keeps the candidate's refusal *count* but not its
*reason*, so "no usable MCS" hid a 250-of-250 refusal. Keeping the first reason in the proposal
event would have shown the cause at once.

**Offline check, and an unrecorded look it cost.** To show the pipeline scores a fittable
proposal, `harx+semivar_neg_proxy_d5` on SPY at h5 was run in-process through
`run_configuration` on the dev window with the ledger write stubbed: 250 of 250 origins scored, 0
refused, all four ledgers byte-identical after. That run computed dev-period qlike and MSE for
this configuration against `har_levels`, and **no ledger records them**. It is disclosed here so it
counts: if the agent later proposes this configuration, its result is not independent of this
look, and the losses seen here are not to be quoted as a finding.

## R226 — a model reply counts only if it finished, and the cap is sized from measured replies

**What ran.** The second real-store sprint, `2026-11-13T110611Z`, on `67e28c6` (main after
PR #27), exited 1 in the Researcher step: `ParseRefused: provider response holds no text block`.
It reached no proposal. `trials.jsonl` and `comparisons.jsonl` are byte-identical (sha256 before
and after), the agent ledgers gained nothing, and the sprint log holds its `start` event with no
`complete`. It is **not resumed**: its start event records `67e28c6`, and resuming on fixed code
would put two code versions under one sprint id. The next sprint takes a fresh id.

**Root cause.** `claude-haiku-5-5` thinks by default when a request does not set `thinking`, and
thinking counts toward `max_tokens`. Every role used `Prompt`'s default cap of 1024. Here the
thinking took all of it and the reply carried a `thinking` block and no `text`. Evidence: the
same Researcher request (same memory, same ledger count) replayed four times at 1024 stopped with
`stop_reason: "max_tokens"` four times, each with a thinking block and then text cut mid-sentence.

**The first sprint was cut off too, silently.** `completion_from_response` read text blocks and
ignored `stop_reason`, so a reply that hit the cap with *some* text was accepted. Sprint
`2026-11-13T054207Z` stored a hypothesis ending at `- **Evaluation:**`, a critique and a report
each ending mid-sentence. What stands:
* The Critic's `reject` is genuine: the reply opens `**REJECT.**` and the verdict is read from the
  first word. Only the reasoning after it was lost.
* The Configurator's JSON was short enough to arrive whole, so R225's diagnosis (the payload was
  singular by construction) is unaffected.
* Later sprints' memory carries sprint 1's hypothesis as stored, i.e. truncated. That is what was
  recorded and it is left as is.

**Ruling.**
* A reply counts only if `stop_reason` is `end_turn` or `stop_sequence`. `max_tokens`, a safety
  `refusal` (Haiku 5.5 runs classifiers that decline with HTTP 200 and a `stop_details.category`),
  any other value, and an absent stop reason are `ParseRefused`. The message names the stop
  reason, the category when there is one, and the content block types, so a failure says why.
  Both halves are needed: refusing cut-off replies at 1024 would fail every sprint, and raising
  the cap without the check leaves the next cut-off silent.
* `DEFAULT_MAX_TOKENS = 8192`. Each role was replayed once at a 16000 cap on sprint 1's
  checkpointed state, and every reply finished (`end_turn`). Output tokens, thinking included:
  Researcher 1311, Configurator 343, Critic 2057, Reporter 1805. 8192 is four times the largest.
  A cap is a ceiling, not a charge: only the tokens a reply uses are billed.
* *Why not lower `effort` or turn thinking off.* Either adds a request field that this module has
  never sent under `anthropic-version: 2023-06-01`; raising the cap needs no new field. Whether
  the roles are better with less thinking is a separate question this change does not answer.
* *Residual risk:* `_TIMEOUT_SECONDS` stays 60. A reply that runs to the full 8192 could take
  longer than that and would fail as a transport error, loudly, not silently.

**What changes when a reply does not finish.** Before, a cut-off reply was stored as if whole,
or, at the Configurator, reached the gate as unparseable text and was refused there. Now the
`ParseRefused` stops the sprint at whichever step made the call:
* At *configure*, one slot's cut-off reply stops the sprint; it is no longer one refused slot.
* At *critique* or *report*, the candidates have already run and their agent trials are written
  and count. The sprint is left with no `complete` line. The recovery is to **resume with the same
  id**: the code is unchanged, and `run_sprint` restarts after the last checkpointed step, so a
  checkpoint after `run` resumes at `critique` and submits no candidate again. That differs from
  L5, which takes a fresh id only because the code changed under it.

**Disclosure: eight calls outside any sprint.** Diagnosis made four Researcher calls at 1024 and
sizing made one call per role at 16000, all from scratch scripts that wrote only to a scratch
directory: about 9.6k output tokens in all. Their inputs were sprint 1's checkpointed state and
the harness-rendered figures, which hold verdicts and counts and no dev-period loss. Nothing
reached a ledger, the sprint log or a checkpoint, and the real ledgers were hashed after each.

**Found, not fixed:** the Reporter's `invented_numbers` flagged `1`, `22` and `66`, the window
digits inside names like `semivar_neg_proxy_d1` and `rv_proxy_d66`. Those are not invented
figures, so `validated: false` on sprint 1's report is a false alarm. A board follow-up.

## R227 — a configuration runs once per sprint, and each slot sees what earlier slots proposed

**What happened.** Sprint `2026-11-13T122201Z` (P5-L8) emitted `harx + signed_jump_proxy_d22 +
iv_h22` on SPY at h22 in all three real slots. Each was accepted and evaluated, so one idea wrote
three cohorts, 12 agent trials, with identical results. The cause was by design: every slot got the
same prompt body, which R189 kept identical as the canary's cover, and the model answered the same
prompt the same way.

**Two changes, because either alone falls short.**
* *The prompt.* Slot k's prompt now carries one more line: the parsed payloads slots 0 to k-1
  emitted, as canonical JSON (`sort_keys`), or `none` for slot 0, so every prompt keeps one shape.
  A reply that is not a mapping is not listed. This gives the model the information to vary; it
  cannot guarantee it does.
* *The hub rule.* A proposal whose `configuration_key` equals one already accepted in the same
  sprint is refused as `repeated_proposal`, naming the earlier proposal id. It never runs and writes
  no trial. The key is the family, the sorted regressors (their order changes no fit), the symbol,
  the horizon and the reference *in order*: a key that separates too finely lets a repeat through,
  one that merges too much refuses a different configuration, and the first is the cheaper error.

**What the "same body" rule was for, and why it still holds.** Its purpose was that nothing upstream
of the gate can tell which slot the canary replaces. The new line is built from the model's own
emissions, and the canary's slot is chosen after the Configurator returns, so it depends on neither.
The two assertions that every slot's body was identical are replaced by the property itself: two
sprints whose canaries sit in different slots, run on one script, send byte-identical Configurator
prompts. The known cost: the canary slot's own emission is listed to later slots and then
discarded. Not listing it would need the canary's slot, which is what must stay hidden.

**The repeat rule never touches a canary, and runs after the canary check.** Otherwise a broken gate
that accepted a canary whose configuration repeated an earlier accepted slot would see it refused
as a repeat, and the sprint would look healthy instead of void. A test pins this with a gate that
accepts everything and a canary placed after an accepted slot. Mutation checks: applying the rule
to canaries fails that test and the existing accept-everything test; removing the rule fails the
repeat test.

**`repeated_proposal` is not a `RefusalCode`.** `validate` sees one payload and a repeat needs two,
and every `RefusalCode` is reachable from a single payload (`_PAYLOAD_PER_CODE` pins that). It is a
string constant beside the enum, stored in the same `code` field, and nothing in `src` converts a
stored code back to the enum. `gate`'s docstring no longer says it is the only refusal before a run.

**Not covered.**
* *Repeats across sprints.* A later sprint proposing L8's configuration again is not refused. The
  Researcher sees earlier hypotheses, not configurations. A follow-up if it happens.
* *Whether the model actually varies.* Unverified until a live sprint runs, and a live sprint adds
  counted trials, so that is the user's decision.

## R228 — a candidate is promotable only if it beats `har_levels`, not if it ties

Until now a candidate was promotable when the child evaluated it cleanly, it was a member of the
10% qlike model confidence set, and the agent ledger held a line of its cohort to fingerprint.
Membership alone says only that the candidate was not significantly beaten. The second live sprint
(P5-L8) showed why that is too weak: its candidate shared the 10% qlike MCS with `har_levels` (MCS
p-value of `har_levels` 0.89, Diebold-Mariano p 0.90, SPA finding nothing that beat `har_levels`),
yet the sprint ended `awaiting_approval`.

**Ruling (the user, 2026-11-14):** a candidate is promotable only if it is in the 10% qlike MCS
**and `har_levels` is not**. A tie is not enough.

**In code.** `_mcs_membership` reports both memberships and `_promotable` refuses a tie, with a
reason that says the candidate tied with `har_levels`; the sprint ends `no_candidate` and writes no
`awaiting_approval` event. A qlike comparison in which `har_levels` is not a contestant counts as
not reported, which is never promotable: a missing baseline fails closed. The Reporter's figures
now say `member, tied with har_levels` or `member, har_levels not a member`, so a report cannot
oversell a tie. `volab.promote` re-derives no promotability (it checks the event, single use and
the fingerprint), so it needed no change.

**A cost, accepted.** The rehearsal store is seeded noise, so its one real evaluation now ends in
the tie refusal, and no real evaluation exercises the approval path; stubs and `test_promote.py`
cover it. P5-L14 plants a signal in the rehearsal store so a real evaluation reaches it again.

**Not covered.** The rule reads the 10% MCS only: not DM, not SPA, not the other references such as
`har_levels_mz`, and nothing past `dev_end`.

**Three earlier approvals this ruling supersedes.** Sprint `2026-11-13T122201Z` (P5-L8) wrote three
`awaiting_approval` events, for `-00`, `-01` and `-03`, before this ruling; all three are the tie it
now refuses, and none has been promoted. `volab.promote` checks the event, single use and the
fingerprint, not promotability, so it would still accept them. They stand as recorded and **must not
be promoted**; whether `volab.promote` should refuse them mechanically is the user's call.

## R229 — digits inside a name are not figures

All three real sprints failed report validation, and most of what the digit check flagged came from
names the Reporter quoted correctly: `1`, `22` and `66` from feature names (`semivar_neg_proxy_d1`,
`iv_h22`, `rv_proxy_d66`, bare `d22`), and `054207`, `122201` from earlier sprint ids written short
(`054207Z`).

**Rule.** In the report, `invented_numbers` skips a digit run when the character before it is a
letter or an underscore, or when it lies inside a sprint id (`%Y-%m-%dT%H%M%SZ`, with an optional
`-NN` proposal suffix, or the short `HHMMSSZ`). Only the report side is filtered: every digit run in
the figures may still be quoted, so a report's `run -01` still matches the figures' `...Z-01`.
Backtick spans are deliberately **not** exempt: that would let `` `0.89` `` through.
**Amended after review:** a digit run counts as part of a name only when the `[A-Za-z0-9_]` run just
before it contains an ASCII letter. An underscore alone makes no name, so Markdown emphasis such as
`_47_`, `__0.93__` or `_5` is checked again; `rv_proxy_d66`, `iv_h22`, `d_22` and `baa10y` stay
exempt, and the three real-report results are unchanged.

**Still caught:** a number with a unit (`22%`, `5bp`), a decimal, a signed number, a number at a
line start, and an invented number in the same sentence as a name (`rv_proxy_d66 gained 47 bp`
flags `47`).

**Result on the real reports.** `2026-11-13T054207Z` now validates. `122201Z` and `004243Z` still
fail, on horizons written in prose (`22-session`, `h=66`, `1- and 5-session`), list markers (`2.`,
`(2)`) and `run -02`, a run the figures do not contain (it was the canary). None is a name, so this
ruling does not exempt them; P5-L15 puts each proposal's horizon into the figures.

**Costs and gaps.** A digit run directly after a letter is now unchecked, so an invented `R2`, `Q3`
or `x2` passes. Cohort ids from other sprints (`agent-YYYY-MM-DD-<hash>-NN`) are not exempt. A hex
hash in the figures can still supply a digit that excuses a bare number in the prose (`b33bf6e5`
excuses a `5`); that predates this ruling and is in the module docstring's stated limits.

## R230 — the agent is offered only horizons whose 10% MCS the development window can hold

The third live sprint (P5-L12) proposed three configurations at h=66, and every comparison refused
the 10% qlike MCS: `n_eff = 16.9` against the floor `2/alpha = 20`. None could ever have been
promoted, so those 12 trials bought nothing.

**The arithmetic.** `q = (h - 1) // stride` (`compare/dm.py`), `n_eff = n / (q + 1)`
(`compare/multiple.py`), and a size is refused where `n_eff < 2 / size`. On the child's fixed
window (`FIRST_ORIGIN` 2021-01-04 to `dev_end` 2025-12-31, `STRIDE` 5) the calendar gives n = 251,
250, 247 and 238 origins at h = 1, 5, 22 and 66, so `n_eff` = 251, 250, 49.4 and 17.0. The live
sprint's 236 at h66 is lower because model skips remove origins, so the calendar count is an upper
bound and the refusal is sound. A finer stride cannot rescue h66; only a longer window could, and
moving the window is a selection decision under R184.

**Ruling.** `vocabulary.AGENT_HORIZONS = (1, 5, 22)`: the subset of `HORIZONS` the gate accepts and
the Researcher and Configurator prompts list. A configured but unoffered horizon is refused as
`HORIZON_NOT_CONFIGURED`, with a message naming the floor, so no new code or canary is needed; every
canary not about the horizon names an offered one, and a test checks that.

**Why a literal, and why that is not R199's mistake.** The origin count, the stride and `n_eff` all
live in modules that reach the store, which `vocabulary.py` may not import (R192). Which horizons
clear the floor is a property of the window, so a test derives the set from `volab.candidate`'s
`FIRST_ORIGIN` and `STRIDE`, `dev_end`, and the compare layer's own `overlap_lag` and
`effective_observations`; if any of them moves, the literal fails rather than going stale. A
real-store test confirms the calendar count equals the child's `scoreable_origins` count for SPY,
QQQ and IWM. `HORIZONS` stays pinned to `volab.features.targets`, so the harness still runs h66.

**Side effect.** The candidate child re-validates every proposal file, so a recorded h66 proposal
would now be refused there too. Nothing replays recorded proposals; this is consistent, not lost.

## R231 — a configuration runs once across sprints

R227 stopped a configuration repeating within a sprint, but a later sprint could still re-run one an
earlier sprint evaluated (sprint 2's `harx + signed_jump_proxy_d22 + iv_h22` on SPY at h22,
reference `[har_levels]`), adding counted trials and no evidence.

**Source of truth: the agent trial ledger's kept lines** (`read_agent_trials`, R208), tracked in git
and durable, not the gitignored sprint log or checkpoints. `vocabulary.configurations_run` recovers
each cohort's configuration from its lines: the candidate is the single `harx+`-prefixed model, split
on `+` (tied to `HarX.name` by a two-sided test); the reference is the other models in
first-appearance order, which is the cohort's contestant order because the child writes losses,
then contestants; symbol and horizon must each be single-valued. **A cohort that does not read as
exactly one configuration contributes nothing**, so a malformed ledger can only miss a refusal,
never cause one; the whole cohort is dropped, not the bad line, since dropping a reference line
could shorten the reference and match a configuration that never ran. On today's ledger: 9 cohorts,
5 configurations.

**Only configurations the gate would accept are used (amended after review).** `research` passes
what `configurations_run` recovers through `vocabulary.offerable`, which runs each key through
`validate` with the sprint's universe. So off-vocabulary or date-shaped ledger text can never reach
a prompt, and configurations the gate now refuses anyway are not shown: on today's ledger 1 of the 5
remains, the three h66 ones (R230) and sprint 1's collinear one (R225) being dropped. A test ties the
parser to lines written by the child's own `Evaluation.trials()` and `append_agent_trials`, so
renaming a ledger key fails it rather than leaving the rule silently refusing nothing.

**The rule.** `research` computes the set once, from the same view as the trial count, and
checkpoints it, so prompt and gate rest on one read and a resume replays both. In the gate step the
order is: canary check, then `already_run`, then R227's `repeated_proposal`. `already_run` is a
string code beside `REPEATED_PROPOSAL`, not a `RefusalCode`; its reason names the earlier cohort and
the proposal never runs. It comes before the repeat rule so a refused proposal is never registered
as accepted, and a later slot with the same configuration is also `already_run`. Mutation checks:
disabling it fails three tests; applying it to canaries fails the canary test.

**The prompt.** The Configurator gets one more line, identical in every slot: the configurations
already run, as sorted canonical JSON, **without cohort names**, which carry run dates, so no new
date-shaped route reaches a prompt and the prompt still cannot depend on the canary's placement.
The R214 inventory and the R208 sentence in the package docstring are updated.

**Not covered.** A coverage-refused proposal writes no lines and stays re-proposable. Sprint 1's
singular-fit configuration no longer counts as run, since `offerable` drops it, but the gate refuses
it as collinear before `already_run` applies, so nothing can rerun it. The already-run line has no cap and grows with every configuration; it may need one. A
sprint resumed from a `research` checkpoint written before this ruling has no already-run set, so
it resumes with no cross-sprint refusals: the fail-open direction, which never touches a canary.

## R232 — the Reporter's figures state each run's symbol and horizon

All four real reports failed partly on horizons written in prose (`22-session`, `h=66`, `1- and
5-session`), because no figure gave a proposal's horizon. `render_figures` now writes each run line
as `run <id> (volab.candidate): SPY at horizon 22 sessions, evaluated; ...`, taking symbol and
horizon from the gated proposal in state, never from model text or the child's summary. A refused
proposal has no run line, so its horizon appears nowhere. The R228 wording and the report-side
filter (R229) are unchanged.

**Rejected: a line listing the offered horizons.** It was built and removed before merge. The digit
check reads no context, so `horizons offered: 1, 5, 22` would make those three numbers quotable
anywhere in every report (`5bp`, a list marker `1.`), the weakening R229 refused. A test now pins
that a horizon no run of the sprint used is still invented.

**On the fourth sprint** (`2026-11-25T211720Z`, all three runs SPY h1) the flagged list goes from
`500, 30, 24, 1, 5, 22` to `500, 30, 24, 5, 22`: the run line clears `1`; `5` and `22` were horizons
the report discussed but no run used, and stay flagged, as do the three non-horizon figures.

## R233 — the rehearsal store plants a signal, so a real evaluation reaches the approval path

After R228 the rehearsal's one real evaluation ended in the tie refusal, so only stubs exercised
`awaiting_approval`. P5-L14 plants a leakage-free signal in the synthetic store: VVIX's close is
drawn independently each session from its own seed, and the variance of the next session's SPY
return is linear in it, so `vvix` at `as_of` t informs r²(t+1) and nothing earlier. The draw takes
no return; a test checks it is prefix-stable and that moving it changes only later returns.

**One sprint now witnesses both R228 branches on real evaluations.** `harx+vvix` is the only member
of the 10% qlike MCS (`har_levels` p 0.0, DM p 0.0005) and reaches `awaiting_approval`, with its
evidence recomputed from the agent-ledger lines the child wrote; `harx+dgs10` (noise) ties
(`har_levels` 1.0, candidate 0.54) and gets no approval. Setting the coupling to zero turns the
signal run into a tie and fails the test.

**A fixture-realism trade, stated.** The shocks are light-tailed (random sign × sqrt(chi2_40/40)),
because with Gaussian shocks the same 19x signal still tied at 35 origins (`har_levels` p 0.14).
That describes this toy window's power, not the real one's. The rehearsal takes about 10s, up from
6.5s. Nothing here says any regressor beats `har_levels` on real development data.

## R234 — `_scan` reads through a private DuckDB connection with the external file cache off

CI's `pytest` step on the 16 GB ubuntu runner has died in a way consistent with memory
starvation. Three runs ended with "The hosted runner lost communication with the server": two on
`main` (43535964768, 45697993766) and one on a PR from `holdout-reveal` (43338668551). Run
47490683333, a push of `e0db68d` on `agent/leak-gap-checks`, ended with exit 137 in the `pytest`
step; its quiet log names no test, so which file was running is not established. The cause is
`_scan` reading through `duckdb.sql`, the process-wide default connection, whose external file
cache is on by default: it keeps every distinct Parquet file read, bounded only by `memory_limit`
(80% of RAM), so a suite that carves many scratch stores holds them all. The earlier diagnosis on
the 8 GB Mac measured the cache at roughly 10x on-disk size, and with the cache off a peak of about
1.9 GB of footprint at no measurable cost to read speed. Those three numbers are that diagnosis's
measurements; no committed test reproduces them.

`_scan` now reads through `store._scan_connection()`, one lazily created module-level connection
made with `config={"enable_external_file_cache": False}`. It is shared by every read in the
process, so a test that `SET`s on it must `RESET` in a `finally`. Nothing reads the store from
threads, so it takes no per-call cursor. `tests/test_store_file_cache.py` pins the setting; checks
that after a real `load_panel` neither the scan connection's nor DuckDB's default connection's
`duckdb_external_file_cache()` holds an entry; and pins the returned frame, dtypes and order
included, to what `main` returned before the change. The cache check was seen to fail twice: with
the setting flipped on (25 entries on the scan connection for three files), and with `_scan`
reverted to `duckdb.sql` (the same entries on the default connection), which is the revert the
first check alone could not see. `_scan_connection` is added to the import ratchet's
`BANNED_CALLS`, beside `_scan` and `_matching_files`, because it is a raw handle with none of
`load_panel`'s guard; the holdout ratchet's `ALLOWED` is unchanged.

**In `store.py`, not a test-only fixture.** The same accumulation hits the real pipeline: a full
`features build` or a walk-forward on an 8 GB Mac, and every child process that reads the store.
A conftest `SET` on the default connection would fix CI and leave those, and would depend on
nothing else having touched that connection first. A private connection also keeps the setting
from leaking into anyone else's DuckDB use.

**One existing test retargeted.** `test_load_panel_returns_timestamps_in_utc_whatever_the_session_timezone`
set `TimeZone` on the default connection, which after this change reaches no read: the test
would have passed with the UTC normalisation removed. It now sets it on `store._scan_connection()` and
`RESET`s it afterwards; with the normalisation removed it fails for `Asia/Kolkata` and
`America/Los_Angeles`, as its docstring requires.

No read result changes, and nothing in the seal is touched: the check order, the holdout
boundary, the unlock, the audit and the reveal predicate are as they were.

## R235 — every ledger appends through one helper that starts a torn final line's successor on a fresh line

`daily/runlog.py`'s `append_text` already handled a torn final line, but the counted and audited
ledgers did not use it: `append_trials` (`data/trials.jsonl`), `JsonlSink.append_comparisons`,
`JsonlSink.append_decisions`, `candidate.append_agent_trials`, `candidate.append_agent_comparisons`
and `store._append_audit` (`holdout_access.jsonl`) each appended with a plain `open("a")` and no
separator. A writer killed mid-line (an OOM `SIGKILL`) leaves a fragment with no newline, and the
next append glues its first record onto it: one unparseable line in place of two. Concretely, a
torn trial line followed by two appended trials gave `count_trials` and `counts.count_all` 2,
not 3 (the fragment's own line plus the two new trials), and a torn audit line followed by one
`look_open` gave `audit_tally(...).looks == 0`, because the tally skips what it cannot parse: a
sealed look that happened and is not counted.

`append_text` moved to a new module, `volab.jsonl`, with no `volab` imports, so `store.py` (the
bottom of the import graph) can use it without a cycle; `daily.runlog` and `daily.forecast` import
it from there, unchanged in behaviour. Each of the six writers above now builds its whole batch as
one string and makes one `append_text` call. If the file does not end in a newline, a newline is
written first in the same write; then `flush` and `fsync`. Field order, `json.dumps` arguments
(`allow_nan=False` where it was, not where it was not), return values and directory creation are as
before. `tests/test_jsonl.py` pins the helper; `tests/test_counts.py` and `tests/test_store_seal.py`
each pin one consumer, and both were seen to fail before the change (2 against 3; 0 against 1).

**What it does not guarantee**, as the helper's docstring states: a torn line is still a line
nothing can parse, and its own record is lost; the fix keeps it from taking the *next* record with
it. The tail check is not atomic with the write, so two writers racing on one file are not made
safe. And `fsync` is a request to the operating system, not a promise about the hardware:
durability against a power cut is not claimed.

**No written byte changes for a healthy file.** An empty file, or one ending in a newline, gets no
separator, so the bytes appended are exactly what the old loop wrote. Two side effects of building
the batch first: a record that fails to serialise (a `NaN` under `allow_nan=False`) now raises
before *any* line of its batch is written, where the old loop had written the lines before it; and
the trial, comparison, decision and agent ledgers are now fsynced, which they were not.

**Two test detectors widened, two witnesses repointed, one pin moved.** `tests/test_daily.py`'s
`_appends_to_a_file`, which the daily ledger guards use to find writer functions, recognises an
append only by its `open` call, so with the opens moved into `volab.jsonl` it stopped seeing every
ledger writer (17 guard tests failed in `test_daily.py`; the reviewer counted 26 across `test_daily.py`
and `test_daily_rehearsal.py` with the route removed). It now also treats a call to `append_text` as an append,
matched by name. `tests/test_compare.py`'s R95 path scan likewise counts `append_text` as opening
a path, and its blindness floor now requires that call in `sink.py` in place of the `.open` and
`.mkdir` that moved out; after review it also catches `append_text` called through its module
(`jsonl.append_text(...)`), which the bare-name match missed. No assertion was removed from either. The two fsync witnesses
(`test_the_start_line_is_fsynced_and_not_merely_written`, `test_the_batch_is_fsynced_and_not_merely_written`)
patch `fsync` through `volab.jsonl` instead of `volab.daily.runlog`, which no longer imports `os`.
`test_a_value_that_escapes_the_record_cleaning_fails_loudly` in `tests/test_evaluators_cli.py`
asserted the decisions file existed and was empty after the NaN; it now asserts the file does not
exist, the stronger form of its "no half-written line".

**Left alone:** `agent/sprintlog.py` (gitignored, not a reported count, its own `fsync`ed append)
and `agent/memory.py` (sprint state, not a ledger). Neither is counted or audited. The seal is not
touched: only how `_append_audit`'s line reaches the file changed, not what it says or when it is
written.

## R238 — `sweep_truncation.py --stage` runs each pre-panel truncation test over every session and prints a count

The panel sweep starts after curation, loading and target building, so a clean sweep says nothing
about them (the December round's `blind1` to `blind4`). `--stage {curate,load,targets,views}` now
runs that stage's per-commit test (`test_curate_truncation`, `test_load_truncation`,
`test_targets_truncation`, `test_model_input_truncation`) through pytest with its
`VOLAB_*_EXHAUSTIVE` variable set, so every dev-window session is a cutoff, and prints "N of M
cutoffs identical" per series from `cutoff_rules.TALLY`, which each test fills before asserting. No
comparison is copied; per-commit settings and `--tier`/`--exhaustive`/`--plant` are unchanged.
`--stride N` thins the exhaustive set.

Counts (SPY, QQQ, IWM; the exogenous series are listed in the output; 8 GB Mac, one stage at a
time), **no disagreement in any**:

| Stage | Setting | Count | Wall time |
|---|---|---|---|
| curate | every session | 10 series, 2,312 to 2,389 cutoffs each (VIX1D 912), all identical | 5m52s |
| load | exogenous every 2nd session; panel is the union of every source's cutoffs, so all 2,312 | 471 to 1,246 per exogenous series; 2,312 of 2,312 for each panel | 7m20s |
| targets | every session | 9,293 / 9,297 / 9,301 (cutoff, horizon) pairs, all identical | 10m54s |
| views | **stride 100**, not exhaustive | 100 of 100 (horizon, origin) pairs per symbol | 5m10s |

`views` is about 1 s per pair (a `load_for` per run, one isolated child), so every session is hours
and was not run; the figure is a stride, not a proof of the whole window.

**Blind spots it does not close.** It checks `as_of`-truncation of these stages on SPY, QQQ and IWM
and nothing else: scoring (LG-2.1), hard-coded dates (LG-2.2, a lint) and on-disk state seeded by an
earlier process (LG-1.4's recorded limit) are other checks. The load panel's stride does not thin
the union. Disagreement counts are per kind, so a cutoff in two kinds can count twice; with zero
disagreements this does not matter. The 10m54s targets run slightly exceeded the 10 minute budget
the story set.

## R239 — The leak-plant tool's throwaway clone drops the holdout audit log, now tracked, before its safety check

**The user's ruling, 2026-12-15.** Asked: "Allow this change to the tool? The throwaway clone would
delete data/holdout_access.jsonl before its safety check; the post-dev_end rows are still stripped
and checked." Answered: "Allow, run F1-05b and c". Before taking the number, `git grep` for R239
across every local and remote ref found no use.

**Why.** `tools/score_leak_plants.py` was written while the holdout was sealed. Its `require_safe`
refuses any tree holding `data/holdout_access.jsonl`, because a log there then meant sealed reads
had happened in that tree. Since the 2026-12-14 reveal the log has been tracked on `main` (`fed9bca`),
so every clone carried it. `build` then refused before LG-3.2's witness re-scoring could start. The
log records which reads happened; it holds no market data.

**The change.**
- `build` now runs `git rm` on the log in the throwaway clone, in the same throwaway commit that strips
  every payload row past `dev_end`.
- `require_safe` is **unchanged**:
  - a tree that still holds the log is still refused;
  - a partition past `dev_end` is still refused;
  - the in-interpreter check still runs before each plant and after each rebuild.
- `plant` gains `--tests <files...>`, which runs those files instead of `TARGETED`. That way the LG
  checks, which postdate `TARGETED`, run under each witness with a command that reproduces the
  result. `TARGETED` and its default are unchanged.

The change was made by the manager, who received the ruling directly. The auditor declined to act on
a relayed approval, which is the behaviour the project asks of subagents.

## R240 — F1-05d: the blind-variant misses get two check fixes, a probe fix and a recorded limit

Dhruv chose "Recommended set" for the F1-05c follow-up on 2026-12-17. Before taking the number,
`git grep` for R240 across every local and remote ref found no use; R240-R249 are the master
session's range for this push (`docs/finish-sprint-board.md`).

- **LG-2.2 widened, not replaced.** Names bound to constants in the same module and star-unpacked
  tuples now count as constants. Cross-module constants are left as a `shortcut:`: no plant or
  review has shown that shape.
- **LG-2.1 gains check 4** on `scoreable_origins`, rather than moving checks 1 to 3 onto it, because
  those checks deliberately pick extreme and typical origins; check 4 covers selection itself.
- **LG-1.4's fit-time gap is recorded, not closed.** Running every contestant's fit under the write
  hook needs a measurement of which writes the fitting libraries make legitimately. That is a story
  of its own; the whole suite already notices the F1-05c example through `test_garch.py`.
- **`variant_model_inputs` gets no new LG check.** `test_recalibrated.py` already catches it, and a
  label shifted identically in both runs is outside what a truncation comparison can see.

Results and commits: `docs/leak-plant-round.md`, "Follow-up (F1-05d)".

## R241 — `_scan` reads by name, so a dataset that gains a column stays readable across older files

Dhruv chose "union_by_name, own PR (Recommended)" on 2026-12-17, after WS-A found the hazard. `git
grep` for R241 across every local and remote ref found no use; R240-R249 are the master session's
range.

**The fault.** `_scan` read `read_parquet($files, hive_partitioning := true)`, which takes the first
file's schema as the scan's. Step 5 reads every partition in scope whatever `end` is (step 9 needs
the rows the window excludes), so a column added to a dataset always meets the files written before
it. Build A adds four columns to `har_daily` (37 to 41). In a scope holding both schemas the read
either **raised** `schema mismatch in glob` (newer file first in path order) or **silently dropped**
the new columns from every row (older file first), whatever `end` or `columns` asked for. The main
store holds 209 old-schema `har_daily` partitions per symbol past `dev_end`, written by the reveal,
so its first `features build` after A would have broken every `har_daily` read there.

**The change.** `union_by_name := true` in `_scan`'s SQL, and the null-key refusal below. An older
file reads a payload column it lacks as null for its rows.

**What the seal still refuses, and how that was checked.** Both parts sit after the step 3 boundary
test and after the audit opens, so which `end` is refused and which reads are audited is untouched;
`tests/test_store_seal.py`, `tests/test_holdout_scan.py` and
`test_holdout_guard_raises_before_touching_filesystem` pass unchanged. Step 9 rests on DuckDB
preferring the Hive `date` value to a file column of that name; with union-by-name in DuckDB 1.5.6,
`test_hive_partition_value_wins_over_a_same_named_file_column` still passes. A file missing `as_of`
beside files that have it now reads `as_of` as null, which step 8 refuses (`HoldoutViolation`);
before, it was refused as a DuckDB error or a step 6 `SchemaError` depending on file order. A new
test pins it in both orders.

**A null key is refused, not filled.** By-name reading would also read a file missing `ts`, `symbol`
or `ingested_at` beside files that carry it as nulls in that column, where before the read failed in
either order. The master session ruled on 2026-12-17 to close that rather than accept it, extending
this change from `_scan` to one check in `load_panel`: right after step 8, a null in any mandatory
column (and the partition `date`) raises `SchemaError` naming the column and the count. `as_of`
keeps its own step 8 refusal (`HoldoutViolation`). A new test drops each of the three columns from
one file beside an intact one, in both orders, and is refused. The check also refuses a null written
into one of those columns in a single-schema file, which used to pass; no table in the real store
holds one (below). Columns outside the mandatory set, such as the four build A adds, still read as
null for older files, which is the point of the change.

**Real-data identity.** The phase 5 store's partitions dated on or before `dev_end` (78,716 files,
none later) were cloned into a scratch `data/`. Every persisted table, per symbol and per dataset
across its symbols (48 reads, 78,730 rows), was read through `load_panel` before and after, with
union-by-name and the null-key check both in place: 47 frames identical by
`assert_frame_equal(check_exact=True)` plus column order and dtypes. The 48th, raw `cboe_vix` across
all four series, raised `schema mismatch` before (VVIX has no OHLC) and reads after; no caller reads
raw `cboe_vix` across series. Peak memory over the sweep was unchanged (1.4-1.6 GB both ways); time
rose from about 21 s to 26 s, the cost of reading every footer first.

## R250 — matched implied-vol indices (VXN, RVX, VIX3M) are added as exploratory columns and one exploratory contestant

Built from `docs/superpowers/plans/2026-12-05-matched-implied-vol-indices.md`. The design offered
(i) opt-in columns built beside `build_features` and (ii) appending to `FEATURE_COLUMNS`; Dhruv
chose (ii) on 2026-12-05. Its three accepted consequences, as built:

- **The agent vocabulary excludes the four columns.** `VOCABULARY` drops `MATCHED_IV_COLUMNS`, so
  its value, and `_PINNED_VOCABULARY` (R214), are unchanged; a proposal naming `iv_own_h22` is
  refused as out of vocabulary.
- **The reveal's holdout feature rows carry them as nulls.** The three series sit in a new
  `MATCHED_IV_SERIES` and `MATCHED_IV_READS`, read by `load_curated_panel` and the features CLI,
  never by `volab.reveal`, whose `VIX_SERIES`, `EXOGENOUS_READS`, `plan`, `canary_keys` and
  `derive_curated` are untouched; `expected_looks` stays 38, pinned by
  `tests/test_matched_iv_series.py`.
- **`har_daily` was rebuilt once, with every existing column byte-identical.** On the real store,
  at `dev_end`, the existing `har_daily` columns, every target table for SPY, QQQ and IWM, and the
  curated VIX, VIX9D, VIX1D and VVIX were snapshotted before the fetch and compared after the
  rebuild with `assert_frame_equal(check_exact=True)`: 19 tables, 0 differences.

**The columns.** `iv_own_h22` is the subject's own 30-day index (VIX for SPY, VXN for QQQ, RVX for
IWM; null for any other subject) and `iv_h66` is VIX3M; each `iv_var_*` is `(iv / 100) ** 2 * (h /
252)`, as `iv_var_h22` is. From 2016 on, all four are non-null on 2,312 of 2,312 sessions for SPY
and QQQ; for IWM `iv_own_h22` is null on 5 sessions where Cboe publishes no RVX close
(2018-05-01, 2018-12-03, 2019-02-20, 2019-07-05, 2020-10-16), and `iv_h66` on none. SPY's
`iv_own_h22` equals `iv_h22` on every row. All three series start in September 2009, so there is
no coverage refusal in the development window.

**The contestant.** `har_rv_iv_own` is `har_rv_iv`'s regression (both now call `_fit_matched`)
with `iv_var_own_h22` at h=22 and `iv_var_h66` at h=66. There is no matched short-dated index for
QQQ or IWM, so at h=1 and h=5 it reads VIX1D and VIX9D, the columns `har_rv_iv` reads; for SPY it
therefore equals `har_rv_iv` exactly at h=1, 5 and 22. VXN and RVX index the Nasdaq-100 and the
Russell 2000, a close but not exact match for QQQ and IWM, and VIX3M is an S&P 500 index, so at
h=66 it is the same cross-index proxy for QQQ and IWM that VIX is at h=22. Its cohorts,
`matched-iv` (h in {1, 5, 22}, beside `har_rv_iv`) and `matched-iv-h66`, are exploratory and not
part of the R130 registration; `SHOOTOUT`, `MULTISTEP` and `PHASE3_IV` are the same objects.

**One guard restored.** The plan's name `iv_var_h66` matches the `f"iv_var_h{h}"` pattern
`HarRvIv.fit` builds its column from, so its h=66 wiring guard stopped firing once the column
existed. No forecast moved, because its domain refuses h=66; `HarRvIv.fit` now also checks the
horizon against its declared domain, and `tests/test_iv_model.py` is unchanged.

**Adapted to the reveal having happened.** The plan expected `python -m volab.reveal check` to
print `this attempt plans 38 sealed looks`. It was written before PR #39; after it, `check` stops
at gate 9 (a completed reveal record is committed, the seal is lifted). Its output is
byte-identical at the pre-change merge commit and after this work, and the 38 is pinned by test.

**Where it ran.** The fetch (`python -m volab.ingest fetch --source cboe_vix`, approved by Dhruv on
2026-12-17) downloaded only VXN, RVX and VIX3M; VIX, VIX9D, VIX1D and VVIX already held a
December-2026 monthly slot. Build-raw, curate and the features rebuild ran in the
`vol-lab-matched-iv` worktree's own store, cloned from the master checkout with only partitions
dated at or before `dev_end`, so no shared store was written. The three payloads are committed in
the archive.

**No evaluation was run.** No `volab.compare run`, walk-forward CLI run or agent sprint: nothing
was added to any counted ledger. Whether to run the `matched-iv` cohorts is Dhruv's decision.

**Open before merge: a store holding both `har_daily` schemas cannot be read.** `store._scan` reads
without `union_by_name` and `load_panel` does not prune partitions on `end`. Measured in a scratch
store with two dev-window SPY partitions: when the later file lacks the four columns, `load_panel`
raises `schema mismatch in glob` at any `end` and for any `columns`; when the earlier one lacks
them, the four columns are silently dropped. A store with reveal-written `har_daily` partitions
past `dev_end` (the master store holds 209 per symbol) reaches the first case as soon as `features
build` rewrites its dev partitions. CI rebuilds only to `dev_end` and this build's store was cloned
without post-`dev_end` partitions, so neither saw it. The fix is outside this build's paths
(`union_by_name` in `store._scan`, or rebuilding the holdout partitions) and is left to Dhruv;
until then, do not run `features build` in a store that holds old-schema holdout partitions.

## R251 — the matched-iv cohorts are recorded at h=22 and h=66: own-index implied vol shows no measurable difference from VIX

**Verdict: no measurable difference.** For QQQ and IWM at h=22, `har_rv_iv_own` (VXN, RVX) and
`har_rv_iv` (VIX) are both in the 90% model confidence set under QLIKE and under MSE, and no
Diebold-Mariano test between them finds a difference at 5% in both of its columns. Development window, 247 origins from 2021-01-04 to
2025-11-25 at stride 5, about 49 effective observations. This record adds 90 trials and 12
comparisons, which takes the reported ledgers to 654 and 88.

**What ran.** Once each, on `6937ea9`, in the `vol-lab-matched-iv` worktree's own store, reads
stopping at `dev_end`:

- `python -m volab.compare run --cohort matched-iv --horizon 22` (48 trials, 6 comparisons, 321 s)
- `python -m volab.compare run --cohort matched-iv-h66 --horizon 66` (42 trials, 6 comparisons, 304 s)

Everything else is the CLI default, as in the 2026-10-28 cohort records.

**Why not h=1 and h=5.** The first attempt, `--cohort matched-iv` at its default horizons, was
refused at SPY h=1 before anything was counted: VIX1D starts on 2022-05-13, so `iv_var_h1` has 250
usable training sessions only from 2023-05-16, and 119 of the 251 requested origins precede that.
At h=1 and h=5 `har_rv_iv_own` reads the same columns as `har_rv_iv` for every symbol, so trials
there would count a duplicate. Dhruv chose h=22 and h=66 only on 2026-12-20.

**Expected in advance.** Written before any result was read: both in the 90% set for QQQ and IWM at
h=22, with no measurable difference. What would have changed a decision was `har_rv_iv_own` in the
90% set with `har_rv_iv` excluded, or DM in its favour at p < 0.05, for QQQ or IWM, consistent under
both losses. Neither happened.

**h=22, own index against VIX.** Differences are `har_rv_iv` minus `har_rv_iv_own`, so positive
favours the own index. The two p-values are the headline and Bartlett columns; the harness makes
a claim only where both agree.

| Symbol | Loss | `har_levels` | `har_rv_iv` | `har_rv_iv_own` | Difference | DM p | 90% set |
|--------|-------|-------------|-------------|-----------------|------------|------|---------|
| QQQ | QLIKE | -4.4798 | -4.4780 | -4.5026 | +0.0246 | 0.067 / 0.026, columns disagree | both in |
| QQQ | MSE | 1.537e-05 | 1.444e-05 | 1.338e-05 | +1.05e-06 | 0.222 / 0.126 | both in |
| IWM | QLIKE | -4.3747 | -4.3695 | -4.3852 | +0.0157 | 0.457 / 0.368 | both in |
| IWM | MSE | 8.019e-06 | 9.328e-06 | 7.794e-06 | +1.53e-06 | 0.175 / 0.232 | both in |
| SPY | QLIKE | -5.0094 | -5.0347 | -5.0347 | 0 | refused: identical | refused |
| SPY | MSE | 8.870e-06 | 8.081e-06 | 8.081e-06 | 0 | refused: identical | refused |

The own index has the lower loss in all four QQQ and IWM cells. That is a direction, not a result.
Against `har_levels`, it is significantly better in one of the four (QQQ MSE, p = 0.039 / 0.037), but the SPA
test, which allows for the number of contestants, does not reject `har_levels` in any h=22 cell
(consistent p from 0.11 to 0.85).

**SPY at h=22 is also a duplicate.** SPY's own index is VIX, so the two contestants' losses are
identical there. The confidence set refuses identical contestants, so `matched-iv` has **no
confidence set for SPY at h=22** at either size. A later cohort should leave one of the two out for
SPY.

**h=66 is inconclusive.** With 238 origins and about 17 effective observations, the 90% confidence
set is refused (it needs 20) and no DM or SPA result is claimed. `har_rv_iv` cannot answer h=66, so
these cells compare VIX3M with the HAR and GARCH models, not own-index with VIX, and VIX3M is an S&P
500 index for all three symbols. IWM is the most favourable: `har_rv_iv_own` is alone in the 75% set
under both losses. SPY and QQQ do not repeat that. The p-values below compare the two models in the
table; the harness claims none of them, IWM's included, because the effective sample is too small.

| Symbol | Loss | `har_levels` | `har_rv_iv_own` | DM p (n_eff about 17, none claimed) |
|--------|-------|-------------|-----------------|-------------------|
| SPY | QLIKE | -3.8407 | -3.8378 | 0.649 / 0.549 |
| SPY | MSE | 4.527e-05 | 4.548e-05 | 0.863 / 0.828 |
| QQQ | QLIKE | -3.3101 | -3.3157 | 0.382 / 0.268 |
| QQQ | MSE | 9.267e-05 | 8.836e-05 | 0.085 / 0.097 |
| IWM | QLIKE | -3.2781 | -3.2882 | 0.044 / 0.020 |
| IWM | MSE | 3.462e-05 | 2.990e-05 | 0.057 / 0.024 |

**Checks.** No origin was skipped or refused; QLIKE dropped 1 origin for SPY h=22, 1 for QQQ h=66
and 3 for SPY h=66. Truncation equivalence held at every origin (247 of 247 and 238 of 238, per
symbol). Of the 72 new trial lines whose model, symbol, horizon and loss were already on the ledger,
the 48 non-GARCH ones equal an earlier line exactly and the 24 GARCH ones are within 6e-06 relative
of the nearest one. Recalibration does not explain the gap: `har_levels_mz` has a higher loss than
`har_levels` in all 12 cells.

**Two limits.** The h=66 lines carry `git_dirty: true`, because the first run had already appended
to the two tracked ledgers; nothing else differed from `6937ea9`. The split by year was not checked:
the ledger holds no per-origin losses, and getting them would mean another evaluation.

## R270 — B1-1: h=1 dropped, `MIN_STRIKES = 10`, and the option mirror read only by one exempted probe

**Dhruv's ruling, 2026-12-17, relayed by the master session.** He was asked three questions,
with B1-1's coverage table. His answers:
- h=1: "Drop h=1 (Recommended)";
- the strike threshold: "10, check SPY 2017 first (Recommended)";
- the import ratchet: "Tool-only exemption (Recommended)".

Before taking the number, `git grep` for R270–R279 across every local and remote ref found no use.

**The data.**
- The mirror is a sparse clone of 30 files: `{spy,qqq,iwm}/options_2016..2025.parquet`, 1,397,917,584
  bytes, at `37f6c45`. Dhruv approved that download as "B: 2016-2025 only".
- `docs/option-mirror-manifest.json` holds each file's SHA-256.
- `tools/option_mirror.py look` prints the coverage table, saved as
  `.master/WS-C/option-mirror-coverage.tsv`.

**h=1.** The share of days whose chain has an expiry at or before one session ahead and another
after it, both at least a day out, for 2016–2025:

| | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 |
|---|---|---|---|---|---|---|---|---|---|---|
| SPY | .28 | .41 | .60 | .62 | .63 | .62 | .68 | 1 | 1 | 1 |
| QQQ | .21 | .21 | .21 | .22 | .22 | .49 | .68 | 1 | 1 | 1 |
| IWM | .21 | .21 | .21 | .21 | .22 | .32 | .63 | .62 | .89 | 1 |

An h=1 column would be null on most days before 2023. That would trip the walk-forward's coverage
refusal. A fallback to a later expiry is ruled out, because it would no longer measure variance to
one session ahead. h = 5, 22 and 66 are bracketed on every day.

**`MIN_STRIKES = 10`.**
- This is the share of bracketed days on which both legs have at least 10 strikes
  `expiry_variance` would sum over. It is at least 0.96 for every symbol-year and h, with one
  exception: SPY 2017 at h=22 is 0.82.
- Dhruv asked for that dip to be explained first. All 46 short days have one leg on a Wednesday
  weekly. Each was listed about five weeks out with 10–11 strikes, of which 8–9 are usable after 1–3
  zero bids. The h=22 target, about 31 calendar days, falls on those new listings.
- It is a listing pattern, not bad data. Those days are null, because a later expiry is never used
  in place of a leg.

**The ratchet.**
- `tests/test_import_discipline.py` forbids `duckdb` in `src/volab/**` (`ALLOWED = {"store.py"}`) and
  in every `tools/*.py`. The approved plan read the mirror with DuckDB both in a tool and in
  `src/volab/ingest`, so it could not pass as written.
- The ruling: one named exemption, `VENDOR_READERS = {"option_mirror.py": {"imports duckdb"}}`, in the
  `tools/` scan only.
  - That probe may import `duckdb` and nothing else the scan forbids.
  - A second test fails if the exemption ever names a file that does not exist.
  - The source `ALLOWED` is unchanged. Task 3's `derive` moves into the tool, so `src/volab` never
    imports DuckDB.
- **Why this is acceptable.** The ratchet exists so that reads of the volab store go through
  `load_panel` and its seal. The mirror is not the store: it is untrusted vendor data outside the
  repository, and its chains end before `dev_end`. The tool executes nothing from it and writes no
  Parquet.

**Also recorded.** The chains end on 2025-12-12 (SPY) and 2025-12-15 (QQQ, IWM), not on `dev_end`.
Every MFIV series is null for its last 11–13 sessions.

No evaluation, walk-forward run or agent sprint was run.

## R271 — `Domain.horizons`: a contestant can name the horizons it answers when they are not a prefix

**The master session's ruling, 2026-12-20: option (a).** B1 dropped h=1 (R270), so `har_rv_mfiv` has
columns at h = 5, 22 and 66 only. `Domain` could express only "every horizon up to a maximum", so
both b1 cohorts were offered at h=1, where the contestant's `fit` raises a wiring `ValueError`.

**The change.** `Domain` gains `horizons: tuple[int, ...] | None = None`, set on `MFIV_DOMAIN` only.
- `answers` requires membership as well as the `max_horizon` bound, so every caller follows.
- `Domain.bound` is the one wording of what is answered: `h<=22` as before, or `h in {5, 22, 66}`
  when the set is declared. `Domain.__post_init__`, `Cohort.refusal` and `daily/forecast.py` use it.
- `b1-mfiv` answers h = 5 and 22. It is refused at h=66 because of `har_rv_iv`, as `matched-iv` is.
  `b1-mfiv-h66` answers h = 5, 22 and 66.

**`None` changes nothing.** The reveal's champion block records `repr(model.domain)`, so a plain new
field would have reworded every existing contestant's entry. `Domain.__repr__` therefore shows
`horizons` only when it is declared, and a test pins the existing text.

**Rejected:** a `ModelSkip` at h=1. The cohorts would still have been listed as answering h=1.

**Left alone.** `har_rv_iv`'s domain says `max_horizon=22` and answers only h in {1, 5, 22}. No
configured horizon falls in the gap, so it is a follow-up and not part of this change.

No evaluation, walk-forward run or agent sprint was run.

## R272 — B1's MFIV series on real data: nine derived series, six feature columns, nothing scored

**Status: exploratory.** The columns, `har_rv_mfiv` and the two b1 cohorts are outside the R130
registration. No evaluation, walk-forward run or agent sprint was run, and no counted trial was
added. Whether to run the b1 cohorts is Dhruv's decision.

**The method.** The VIX white paper's, on each ETF's own chain.
- Two expiries bracketing 16:00 New York `h` sessions ahead, interpolated in total variance.
- Out-of-the-money mid quotes, stopping after two zero bids in a row.
- A leg needs `MIN_STRIKES = 10` strikes (R270). The value is stored in VIX points.

**Null, never a substitute.** A day with no chain, no bracketing pair or a thin leg is null. It is
never filled forward and never taken from a later expiry. Of 2,389 sessions, 2016-07-01 to 2025-12-31:

| | after the chain ends | no chain that day | thin or unusable leg, h=5 / 22 / 66 | values, h=5 / 22 / 66 |
|---|---|---|---|---|
| SPY | 12 | 3 | 0 / 48 / 0 | 2374 / 2326 / 2374 |
| QQQ | 11 | 4 | 12 / 1 / 1 | 2362 / 2373 / 2373 |
| IWM | 11 | 7 | 5 / 1 / 0 | 2366 / 2370 / 2371 |

Of SPY's 48, 46 are in 2017, the days R270 explains. The null tail is 11 or 12 sessions; R270's
"11–13" was an estimate.

**The rate: FRED `DTB3`, downloaded by hand.**
- `volab.ingest fetch` got HTTP 403 on all three attempts on 2026-12-20. Dhruv then saved the file in
  a browser from `https://fred.stlouisfed.org/graph/fredgraph.csv?id=DTB3`.
- The file: 302,073 bytes, saved 2026-12-21 03:36:42 UTC, SHA-256
  `58bc75b8d6ec50ec2365e71993f82254d7275f1c35f9eb160dede1973976dcdd`. It was archived unchanged
  through `archive_payload`, with that time as `fetched_at`.
- **The payload's sidecar has no field for how a file was obtained,** so it reads like an automated
  fetch. This entry is the record that it was not. The format was not changed.
- The value is a percentage, divided by 100. FRED's row becomes knowable the next session. Day `d`
  uses the last published rate with `as_of <= d`, so a blank day uses the one before it and never a
  later one. Rates may be negative. A test pins all of this through the store.
- `DTB3` is a three-month discount rate, used as a continuously compounded rate for every horizon.
  That is an approximation. By arithmetic, ignoring a 5% rate altogether would move variance by about
  0.4% at h=22 and 1.3% at h=66, so the error from the quoting convention is far smaller.

**Checks.**
- **Byte identity.** Every curated series was rebuilt from raw with the B1 code. Against a store built
  from the code before B1, every curated file that existed is byte-identical, and so is every
  target file. All 42 existing `har_daily` columns are exactly equal
  over 6,936 rows. A control with one value moved by one unit in the last place failed the comparison.
- **Leakage.** The curate, load, model-input, target and feature truncation tests pass with the new
  series covered, compared exactly (190 tests with the seal and holdout-scan tests).
- **The reveal.** `expected_looks` is still 38. `volab.reveal check` exits 9, because the completed
  reveal is already committed; that is its answer for any tree since then.
- **Out of git.** No file under `data/vendor_payloads/option_mfiv/` is tracked. `derive` rebuilds them
  from the mirror at `37f6c45`, whose hashes are in `docs/option-mirror-manifest.json`.
- **Agreement with Cboe's own indices,** as a check on the calculation and not a result:

| series | index | correlation of levels | of daily changes | median gap, points |
|---|---|---|---|---|
| SPY h=22 | VIX | 0.994 | 0.911 | -0.23 |
| QQQ h=22 | VXN | 0.991 | 0.903 | 0.23 |
| IWM h=22 | RVX | 0.996 | 0.939 | 0.23 |
| SPY h=66 | VIX3M | 0.996 | 0.974 | 0.00 |
| SPY h=5 | VIX9D | 0.993 | 0.932 | -0.60 |

**What merging this asks of another store.**
- **A fresh clone, and CI, need nothing.** The derived payloads are not in git, so the tests that sweep
  them skip an absent derived series, with a reason naming `tools/option_mirror.py derive`, and keep
  sweeping every other series. An absent series whose payload is committed still fails.
- **A store built before this merge** has no `DTB3` and an older feature table, and both fail
  real-data tests. Run `python -m volab.ingest build-raw`, then `curate`, then
  `python -m volab.features build`. The MFIV columns are null.
- **To have the MFIV series too,** before the features build:
  1. `python tools/option_mirror.py derive --mirror <clone of the mirror>`
  2. `python -m volab.ingest build-raw --source option_mfiv`, then the same with `curate`

**`DTB3` is never requested by `fetch` or `backfill`.** `backfill` is the daily run's first stage and
one failed fetch stops that run, so a 403 on a series no forecast reads would have blocked every
daily forecast. `build-raw` and `curate` still take it from the committed payload, which already
covers everything up to `dev_end`. A failure on any other series still exits 1.

**`derive` refuses a mirror that is not the committed one.** The commit and every file's SHA-256 must
equal `docs/option-mirror-manifest.json`. The stored series were first derived before that check
existed; running `derive` again with it passed, and every payload came out byte-identical.

**The daily champion's definition hash changes,** because it covers `config/base.yaml`, the models and
the features. That is the over-coverage it is designed for.

**Known limits.**
- The ETF options are American. Early exercise is not modelled, which biases the estimate; the Cboe
  indices use European options.
- The close is taken as 16:00 on every day, so time to expiry is about three hours off on the 21
  early closes in the window.
- The mirror is third-party data whose original went offline in 2026. It is checked by hash, not
  against a second source.
- Weekend scaling was a concern at h=1 only, which is dropped (R270).

## R273 — one b1 cohort instead of two: `har_rv_iv` leaves, because it duplicates `har_rv_iv_own`

**Dhruv's decision, 2026-12-20, relayed by the master session: "Fix the groups".** It covers the cohort
definitions only. No counted run is approved.

**The problem.** `b1-mfiv` held both `har_rv_iv` and `har_rv_iv_own`. At h=5 both read VIX9D for every
symbol, and at h=22 both read VIX for SPY. The confidence set refuses identical contestants (R251), so
those cells would have spent trials and returned no set.

**The change.** `b1-mfiv` is now the multistep members, `har_rv_iv_own` and `har_rv_mfiv`: eight
contestants, answering h = 5, 22 and 66. That was `b1-mfiv-h66`, which is removed. The own index stays
because it is the closer benchmark for an own-chain measure, and R251 already records VIX against it.

**What this replaces.** The cohort lines of R271 (`b1-mfiv` at h = 5 and 22, `b1-mfiv-h66` at h = 5, 22
and 66), and R272's mention of two b1 cohorts. The rest of R270-R272 stands.

**Nothing recorded is renamed.** Neither b1 name, nor `har_rv_mfiv`, is on any trial or comparison
ledger, on any local or remote ref or in any worktree. `matched-iv` and `matched-iv-h66` have recorded
lines and are unchanged.

**The guard.** A test compares the *values* each implied-variance contestant reads, per symbol and
horizon, because for SPY `iv_var_own_h22` is `iv_var_h22` under another name. The same check run on
`matched-iv` finds the pairs R251 met.

No evaluation, walk-forward run or agent sprint was run.

## R274 — the b1-mfiv cohort is recorded at h=5 and h=22: the decision rule is not met; SPY differs, the other two do not

**Verdict: no decision changes.** The rule written before the run asked for `har_rv_mfiv` to beat
`har_rv_iv_own` for both QQQ and IWM at h=5, under both losses, in both DM columns. It does so in
none of those four cells. For QQQ and IWM at both horizons there is **no measurable difference**
between the two: both are in the 90% confidence set and no DM test between them is significant.
**SPY is different, in both directions.** At h=5 the own-chain measure is better than VIX9D under
both losses, and under QLIKE it is alone in the 90% set. At h=22, under QLIKE, VIX is better than
it. By the rule's own words, a result in one symbol is a direction, not a result. Development window,
2021-01-04 to 2025-12-10 (h=5) and to 2025-11-25 (h=22), stride 5. This record adds 96 trials and
12 comparisons, which takes the ledgers to 750 and 100.

**What ran.** Dhruv approved exactly one run on 2026-12-21 ("Run h=5 and h=22"), relayed by the
master session. It ran once, on `d08621c` with a clean tree, in the `ws-c-mfiv` worktree's own store,
with reads stopping at `dev_end`:

- `uv run --locked --offline python -m volab.compare run --cohort b1-mfiv --horizon 5 --horizon 22`
  (96 trials, 12 comparisons, exit 0, 937 s by the run's own clock, stamped 2026-12-23T04:30:19Z)

`--offline` only stops uv from downloading anything; the environment came from the lock file. h=66
was left out because R251 found about 17 effective observations there, and the 90% set needs 20.

**Expected in advance.** The note was written at 2026-12-21T04:59:13Z, two days before the run, in
the session notes folder rather than in git, so its three parts are quoted here exactly:

- Expected sentence: "har_rv_mfiv and har_rv_iv_own are both in the 90% confidence set at h=5 and
  h=22 for all three symbols, with no measurable difference between them, over 96 trials."
- What would change a decision: "har_rv_mfiv better than har_rv_iv_own for BOTH QQQ and IWM at h=5,
  under BOTH losses, with both DM columns below 0.05."
- Noise floor: "12 cells (3 symbols x 2 horizons x 2 losses), so 24 p-values for this one pair. One
  below 0.05 is expected by chance."

**Against that note.** The decision rule is not met: QQQ h=5 QLIKE even leans the other way. The
expected sentence holds in 9 of the 12 cells and fails in three, all SPY: h=5 QLIKE, h=5 MSE and h=22
QLIKE. The note's reasoning was wrong about where a difference would appear. It called SPY at h=5
"the same case" as h=22 and named QQQ and IWM at h=5 as the best chance. The data gave the opposite.
Six of the 24 p-values for the pair are below 0.05, in three cells, against about one expected by
chance: two cells favour MFIV (SPY h=5, both losses), one favours the own index (SPY h=22 QLIKE).
The bug trigger in the note did not fire: `har_rv_mfiv` is never significantly worse than
`har_levels`.

**The 12 cells.** Mean losses. Differences are the named contestant minus `har_rv_mfiv`, so positive
favours MFIV. Each DM entry gives the headline and Bartlett p-values; the harness claims a
difference only where both agree.

| Symbol | h | Loss | `har_levels` | `har_rv_iv_own` | `har_rv_mfiv` | iv_own − mfiv | DM p | levels − mfiv | DM p | 90% set |
|---|---|---|---|---|---|---|---|---|---|---|
| SPY | 5 | QLIKE | -6.6342 | -6.7116 | -6.7295 | +0.0179 | 0.003 / 0.005 | +0.0954 | 2.4e-05 / 2.7e-05 | mfiv only of the two; 1 of 8 |
| SPY | 5 | MSE | 7.695e-07 | 4.055e-07 | 3.903e-07 | +1.52e-08 | 0.036 / 0.027 | +3.79e-07 | 0.131 / 0.235 | mfiv only of the two; 6 of 8 |
| QQQ | 5 | QLIKE | -6.0587 | -6.0582 | -6.0324 | -0.0258 | 0.591 / 0.595 | -0.0263 | 0.623 / 0.606 | both; 6 of 8 |
| QQQ | 5 | MSE | 1.394e-06 | 8.929e-07 | 7.527e-07 | +1.40e-07 | 0.088 / 0.087 | +6.41e-07 | 0.174 / 0.225 | both; 7 of 8 |
| IWM | 5 | QLIKE | -5.8666 | -5.9069 | -5.9231 | +0.0162 | 0.435 / 0.420 | +0.0565 | 0.016 / 0.018 | both; 7 of 8 |
| IWM | 5 | MSE | 9.546e-07 | 7.311e-07 | 6.920e-07 | +3.91e-08 | 0.397 / 0.334 | +2.63e-07 | 0.014 / 0.069 | both; 7 of 8 |
| SPY | 22 | QLIKE | -5.0094 | -5.0347 | -5.0263 | -0.0084 | 0.016 / 0.004 | +0.0169 | 0.194 / 0.156 | both; 5 of 8 |
| SPY | 22 | MSE | 8.870e-06 | 8.081e-06 | 8.149e-06 | -6.87e-08 | 0.169 / 0.158 | +7.20e-07 | 0.348 / 0.293 | both; 8 of 8 |
| QQQ | 22 | QLIKE | -4.4798 | -4.5026 | -4.5045 | +0.0019 | 0.829 / 0.796 | +0.0247 | 0.041 / 0.037 | both; 6 of 8 |
| QQQ | 22 | MSE | 1.537e-05 | 1.338e-05 | 1.317e-05 | +2.16e-07 | 0.705 / 0.631 | +2.20e-06 | 0.078 / 0.046 | both; 5 of 8 |
| IWM | 22 | QLIKE | -4.3747 | -4.3852 | -4.3841 | -0.0011 | 0.708 / 0.666 | +0.0094 | 0.371 / 0.313 | both; 5 of 8 |
| IWM | 22 | MSE | 8.019e-06 | 7.794e-06 | 7.939e-06 | -1.46e-07 | 0.242 / 0.464 | +7.94e-08 | 0.881 / 0.892 | both; 6 of 8 |

**Confidence sets and SPA.** SPA tests whether any of the seven alternatives beats `har_levels`,
allowing for there being seven. Its consistent p-value does not reject `har_levels` in any cell,
from 0.094 to 0.774. In SPY h=5 QLIKE the two methods disagree: the 90% set holds `har_rv_mfiv`
alone and excludes `har_levels` (p = 0.0003), but SPA's consistent p is 0.536 while its lower
bound is 0.0. The harness states both; this record does not choose between them.

| Symbol | h | Loss | 90% set | SPA vs `har_levels`, lower / consistent / upper | block |
|---|---|---|---|---|---|
| SPY | 5 | QLIKE | mfiv | 0.0 / 0.536 / 0.5362 | 21 |
| SPY | 5 | MSE | levels, semilog, garch, gjr, mz, mfiv | 0.0992 / 0.4466 / 0.4561 | 7 |
| QQQ | 5 | QLIKE | levels, semilog, garch, gjr, iv_own, mfiv | 0.2626 / 0.403 / 0.7628 | 21 |
| QQQ | 5 | MSE | levels, semilog, garch, gjr, mz, iv_own, mfiv | 0.0935 / 0.4445 / 0.4616 | 6 |
| IWM | 5 | QLIKE | levels, semilog, rw, garch, mz, iv_own, mfiv | 0.0414 / 0.5793 / 0.5793 | 5 |
| IWM | 5 | MSE | levels, semilog, garch, gjr, mz, iv_own, mfiv | 0.0511 / 0.0944 / 0.2134 | 6 |
| SPY | 22 | QLIKE | rw, garch, gjr, iv_own, mfiv | 0.0498 / 0.5663 / 0.6538 | 19 |
| SPY | 22 | MSE | levels, semilog, rw, garch, gjr, mz, iv_own, mfiv | 0.2027 / 0.5612 / 0.852 | 11 |
| QQQ | 22 | QLIKE | levels, semilog, garch, gjr, iv_own, mfiv | 0.1086 / 0.1086 / 0.6581 | 19 |
| QQQ | 22 | MSE | levels, semilog, garch, iv_own, mfiv | 0.0739 / 0.3901 / 0.7564 | 11 |
| IWM | 22 | QLIKE | levels, semilog, rw, iv_own, mfiv | 0.2022 / 0.6862 / 0.8419 | 11 |
| IWM | 22 | MSE | levels, semilog, garch, mz, iv_own, mfiv | 0.6074 / 0.7744 / 0.9533 | 11 |

**Checks** (skill `forecast-number-check`):

1. *Did it forecast?* Every new line has `git_dirty: false` and one sha. At h=5, 250 origins were
   requested and 249 scored. 2025-12-17 was skipped for every contestant because MFIV is null there,
   as the note expected. At h=22, all 247 were scored. QLIKE dropped one origin for SPY at each
   horizon. Nothing was refused.
2. *Split by year:* **not checked.** The ledgers hold means, not per-origin losses, and computing
   them would be another run.
3. *A leak or a proxy?* Truncation equivalence held at every origin (250 of 250 at h=5, 247 of 247
   at h=22, per symbol). This also shows the stored features match `d08621c`. #46 added the MFIV
   series to the truncation sweeps. *Calibration?* In SPY h=5 QLIKE the recalibrated `har_levels_mz`
   is outside the 90% set (p = 0.0002), so recalibration does not close that gap. *A loss that
   favours one bias?* At SPY h=22 the two losses disagree in significance: only QLIKE finds a
   difference. At QQQ h=5 they point in opposite directions, and neither is significant.
4. *Bigger than the noise?* See the sets above. At h=5 the Politis-White block for SPY QLIKE is 21
   while DM's Bartlett lag is 4. A block that long means the loss differences are persistent, so the
   SPY h=5 DM p-values may be optimistic.
5. *Reproduce?* The 42 lines of the seven contestants shared with `matched-iv` at h=22 equal its
   recorded lines exactly, GARCH included, with 0 relative difference. That is closer than R251's
   6e-06. Nothing was rerun.
6. *Trials:* 750 lines on `data/trials.jsonl` after this run.

**What would turn the SPY direction into a result:** a new pre-registration, on data not yet looked
at. That is Dhruv's decision, and nothing here starts it.

## R242 — the daily job's three seal pins lift to min(--as-of, read_limit) after the committed reveal

**Dhruv's decision, 2026-12-23, after audit finding 1: "Lift the caps".** The finding was that the
daily forecast could not work after the reveal. `store.load_panel` already serves reads past
`dev_end` once the reveal is committed, but HR-7 left three pins at `dev_end`: `ingest`'s curate
step, the `features` build, and `daily.forecast`. So no live row was ever curated, built or read.

**What lifts.** `store.read_limit(splits)` is a new public accessor. It returns `dev_end` while the
seal holds and `date.max` once the reveal is committed, and it asks the same predicate
`load_panel` asks about the caller's splits. It holds no key. `ingest` and `features` take an
optional `--as-of DATE`, and the daily plan now passes it to both, as it already did to
`forecast`. Each stage reads to `min(--as-of, read_limit(splits))`. For `features` that date is
also `through`, so it is never `date.max`. Without `--as-of`, `ingest` and `features` stop at
`dev_end` exactly as before, printed line included.

**What stays.** Research reads stay at `dev_end` forever: `walkforward.load_for`, `compare`, the
evaluators, the walk-forward CLI and any trial. No key, flag or config value was added. The
forecast stage's heading no longer says the reveal has not happened. It calls the champion the
latest ledger run's winner: the pseudo-champion, not the registered one. How the champion is
chosen did not change.

**The guard.** A caller scan in `tests/test_store_seal.py` allows only `volab.ingest.__main__`,
`volab.features.__main__` and `volab.daily.forecast` to name `read_limit` under `src/`. The seal
witnesses now count `read_limit` as the second caller of `_read_limit` and a reader of
`_reveal_committed`. The suite still forces the seal shut whatever HEAD says. The revealed-world
tests monkeypatch the predicate on synthetic stores, and none reads the repository's `data/`.

**Still blocked.** With this lift about 7 of 12 configurations forecast, and the day still exits 1
until Dhruv decides these three:

- (a) VIX and FRED are archived monthly, so the live `iv_*` features go null mid-month and the
  `har_rv_iv_own` champions (IWM h22 and h66, QQQ h66) refuse.
- (b) MFIV comes only from the option mirror, which ends in 2025-12, so the `har_rv_mfiv`
  champions (SPY h5, IWM h5) refuse every live day.
- (c) The champion is the latest ledger run's winner, and the h1 champions come from the
  2026-12-14 holdout-scoring run.

No ingest, features, daily or forecast run was made against the repository's data.

## R243 — the daily job's three open decisions: a local VIX/FRED cache, no MFIV in the live pick, dev-window champions only

**Dhruv's decision, 2026-12-28, on the three blockers R242 left open.** He took the recommended
option for each.

**(a) VIX and FRED: a daily cache, not in git.** The committed archive still keeps one payload a
month for these full-history sources, so the repo does not grow by about 194 MB a year. When the
month's slot is taken, `fetch_source` now fetches anyway. It runs the same parse and value checks,
and writes the body to `data/live_payloads/<source>/<symbol>/`. That folder is under `data/**`,
so git ignores it, as it does the derived MFIV folder (R270). `build_raw` replays both trees
oldest-first by stamp, and the earliest stamp to carry a session owns it. So a cache body from late
January owns the sessions it carries ahead of February's committed payload, and raw is immutable,
so that holds on this machine even after February lands. A fresh clone gets those sessions from
February's committed payload instead. The two differ only if the vendor revised a value in
between: VIX does not revise, and FRED rarely does. Every session the cache can own is after the
committed archive's newest payload and so after `dev_end`, so no research number can depend on it.
The cache is local: a fresh clone forecasts mid-month only after its own fetch. Each VIX and FRED
series is now fetched every day, so a vendor outage mid-month now fails the ingest stage. Before,
a taken month made no request at all.

**(b) MFIV: left out of the live pick.** The option mirror ends in 2025-12, so `har_rv_mfiv` can
never forecast a live day. `daily/champion.py` names it in `NO_LIVE_INPUT`. The run is chosen first,
then those contestants are dropped from it, and the rest are ranked with the leaderboard's own
`ranked_trials`. So SPY h5 and IWM h5 forecast with the best model of the same run that needs no
MFIV.

**(c) Champions come from dev-window runs only.** `pseudo_champion` now considers only trials whose
`last_origin` is on or before `dev_end`. The 2026-12-14 holdout-scoring runs can no longer pick a
daily model, which is what the module's docstring always promised (audit finding 5). The latest
dev-window run still wins, so a new research run still changes the champion. That run is a trial
the user ordered, and its line says so.

No fetch, ingest, features, daily or forecast run was made against the repository's data for this
change.
