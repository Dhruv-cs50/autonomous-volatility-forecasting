"""Print the ledger counts that docs/paper.md quotes. Read-only, standard library only.

Run from the repository root:  python3 docs/paper/ledger_counts.py .
It reads the committed ledgers and the holdout audit log, prints each count, and asserts the
ones the paper states, so a ledger that has moved fails here instead of the paper going stale.
"""
import collections
import json
import sys

root = sys.argv[1] if len(sys.argv) > 1 else "."


def lines(name):
    with open(f"{root}/data/{name}") as f:
        return [json.loads(line) for line in f if line.strip()]


trials = lines("trials.jsonl")
agent = lines("agent_trials.jsonl")
comparisons = lines("comparisons.jsonl")
agent_comparisons = lines("agent_comparisons.jsonl")
access = lines("holdout_access.jsonl")

print("## trials.jsonl, by run")
runs = collections.Counter((t["at"], t["git_sha"][:7], t["git_dirty"], t["every"], t["first_origin"]) for t in trials)
for (at, sha, dirty, every, first), n in sorted(runs.items()):
    print(f"  {at}  sha {sha}  dirty {dirty}  stride {every}  from {first}: {n}")
dirty = sum(t["git_dirty"] for t in trials)
holdout_run = [t for t in trials if t["first_origin"] > "2025-12-31"]
# By time, not by subtraction: development runs recorded after the holdout read are not "before it".
before = [t for t in trials if t["at"] < min(h["at"] for h in holdout_run)]
after = [t for t in trials if t["at"] > max(h["at"] for h in holdout_run)]
print(f"total {len(trials)}; dirty {dirty}")
print(f"before the holdout run {len(before)}; holdout run {len(holdout_run)}; after it {len(after)}")
print(f"dirty before {sum(t['git_dirty'] for t in before)}; dirty after {sum(t['git_dirty'] for t in after)}")

print("\n## agent ledgers")
cohorts = {a["cohort"] for a in agent}
sprints = {c.rsplit("-", 1)[0] for c in cohorts}
print(f"agent trials {len(agent)}; cohorts {len(cohorts)}; sprints {len(sprints)}")
print(f"agent comparisons {len(agent_comparisons)}")
print(f"all trial ledgers together {len(trials) + len(agent)}")

print("\n## comparisons.jsonl")
print(f"total {len(comparisons)}; holdout run {sum(c['at'].startswith('2026-12-14') for c in comparisons)}")

print("\n## holdout_access.jsonl")
kinds = collections.Counter((a["reveal_id"][:8], a["kind"]) for a in access)
for (rid, kind), n in sorted(kinds.items()):
    print(f"  reveal {rid}  {kind}: {n}")
looks = sum(n for (_, kind), n in kinds.items() if kind == "look_open")
print(f"lines {len(access)}; look_open {looks}")

print("\n## development run 2026-10-28T11:55:57 (stride 5): h=1 QLIKE 10% MCS size per symbol")
for c in comparisons:
    if c["at"].startswith("2026-10-28T11:55:57") and c["horizon"] == 1 and c["loss"] == "qlike":
        print(f"  {c['symbol']}: {len(c['mcs']['sizes']['0.1']['members'])} of {len(c['contestants'])}, origins {c['origins']}")

# The figures docs/paper.md states. If one fails, the paper is stale, not the ledger wrong.
assert len(trials) == 750 and dirty == 150
assert len(before) == 414 and len(holdout_run) == 150 and len(after) == 186
assert len(agent) == 48 and len(cohorts) == 12 and len(sprints) == 4
assert len(comparisons) == 100 and len(agent_comparisons) == 24
assert len(access) == 81 and looks == 39
print("\nall stated figures hold")
