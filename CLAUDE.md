# Working in volab

A harness for forecasting realized volatility of SPY, QQQ and IWM. A deterministic pipeline owns the data, the splits
and the scoring; models propose and never touch the evaluation path. `README.md` is the authority on design and
invariants; read its "The split" and "Enforced invariants" sections before changing anything under `src/volab/`.

## Hard rules

- **The seal holds, and the reveal is spent.** `dev_end` is 2025-12-31 in `config/base.yaml`; never move it later. Research reads (walk-forward, compare, evaluators, `load_for`, any trial) stop at `dev_end` forever. The holdout was scored once (2026-12-14, `docs/holdout-results.md`); a new look needs a new pre-registration and is counted. Since that reveal is committed, only the daily job reads past `dev_end`: `ingest`, `features` and `daily.forecast`, each to `min(--as-of, store.read_limit(splits))`. Never add another caller, a key or a flag, and never let a post-`dev_end` row reach a trial or a reported number.
- **Every change goes through a pull request.** No direct pushes to `main`.
- **No trading.** This repo forecasts; nothing here places orders. Its outputs may feed Dhruv-cs50/breakout-desk as a
  risk layer, which is paper only.
- **Every trial is counted.** Never edit or delete a line of `data/trials.jsonl` or `data/comparisons.jsonl`.
- **No tolerance in a leakage test.** Exact comparison only.

## Before a research claim

1. Anything that will be scored on held-out data needs a pre-registration first (skill `preregister`).
2. Before reporting or acting on any loss, DM, MCS, SPA or VaR/ES result, run skill `forecast-number-check`.
3. Before a held-out look, or when asked to challenge a change, run skill `break-the-harness`.

## Attack the premise

Once two or more contestants or fixes that share one premise have failed the same gate (same feature family, same
proxy, same loss), write that premise down in one sentence and test it directly before building another on it.

## Commands (CI runs all of these)

```bash
uv sync
uv run --locked ruff check . && uv run --locked ruff format --check .
uv run --locked mypy src && uv run --locked pytest -q
```

Always pass `--locked`: a bare `uv run` re-locks silently. Pipeline order: ingest, features, walkforward, compare,
evaluators, leaderboard (README "Getting started").

## Rules and what enforces them

| Rule | Enforced by |
| --- | --- |
| Only `store.py` touches Parquet | `tests/test_import_discipline.py` |
| `dev_end` can only move earlier via env | `load_settings` + `tests/test_config.py` |
| **Before a committed reveal**, sealed rows can't be read without both keys | `tests/test_store_seal.py`, `tests/test_holdout_scan.py` |
| Only the three daily stages read past `dev_end` | the `read_limit` caller scan in `tests/test_store_seal.py` |
| Truncated panel equals the full panel cut at the origin | `tests/test_truncation_equivalence.py` and the other `*_truncation.py` tests |
| A contestant can't see past its origin | the conformance suite in `tests/model_conformance.py` |
| The research agent can't express a peek | `tests/test_agent_discipline.py`, closed tool vocabulary |
| Pre-registration before a held-out look | judgement only; skill `preregister` |
| Numbers checked before they are reported | judgement only; skill `forecast-number-check` |
| Attack the premise after repeated failures | judgement only |

When a mistake repeats, enforce its rule with a test and update this table, rather than adding more prose.
