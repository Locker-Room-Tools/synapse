# Cycle 37 · Reuse across inspections

**Keep full replies.** Reuse saved 2.9% of visible tokens across 64 complete
solver sessions. Only 27 sessions got cheaper. One lost reply per session
that used a reference turned the saving into a 15.2% increase.

| Frozen solver replay | Calls | Arguments | Replies | Extra guide | Visible total |
| --- | ---: | ---: | ---: | ---: | ---: |
| Full | 269 | 9,961 | 315,336 | 0 | 346,047 |
| Known projections | 269 | 12,613 | 300,342 | 2,304 | 336,009 |
| First reuse lost | 303 | 14,090 | 361,351 | 2,304 | 398,495 |

The [cycle 6–7](../benchmarks/TRIAL7.md), [8](../benchmarks/TRIAL8.md),
[9](../benchmarks/TRIAL9.md), [10](../benchmarks/TRIAL10.md) and
[11](../benchmarks/TRIAL11.md) totals include 20,750 tokens of unchanged
questions, original instructions and answers. The [replay](context37.py)
counts compact arguments and replies with o200k_base, plus 36 instruction
tokens per session. It excludes transport, hidden reasoning and billing
effects. Both incomplete logs were excluded. These Python and TypeScript
tasks include repeated questions and different historical engines.

## Protocol and limits

A local client hashes each visible sibling list with its file path and
hashes coverage.extraction separately. It adds these labeled 128-bit SHA-256
prefixes from the last symbol inspection to the next ordinary inspect.
Only fresh, matching projections become references to previous slots.
Source, relation sites, omission counts and all other fields stay inline.
The server needs no history. The client must retain the previous projection.

All 269 original replies round-tripped byte for byte. Checks cover edited
lists, changed paths and extraction, new source with unchanged siblings,
and stale or missing cached values. Of 43 replies using references, the
first in each of 34 affected sessions was retried without selectors after
simulated cache loss. Those full requests and replies added 62,486 tokens.
A client aware of loss before sending can omit selectors immediately.
The loss rate is a stress case. Replay cannot establish whether a solver
can follow references or maintains answer quality. Before a protocol change,
test that with fresh paired agents and context compaction.

## Reproduce

Use the dev environment, installed Python grammar and cached tiktoken
0.14.0. Trial records stay local per the [gateway](../benchmarks/trial.py).
With the original trial directories under `$LOGS`, run in Bash or Zsh.

```sh
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.context37 \
  "$LOGS"/{six,seven,eight,nine,ten,eleven}/logs/*.jsonl
```

For a standalone check, use engine `b7c100c` plus this script on a fresh
Synapse snapshot. Follow the first non-self call endpoint as in the
[earlier replay](../context/trajectories.py). One run on Apple M4, Python
3.14.4, tree-sitter 0.27.0 and language pack 1.28.1 produced 234 triples
(702 calls). Arguments, replies and extra instructions fell from 640,011
to 620,205 tokens. Retrying once per triple added 269,750. These scripted
checks have no question or answer. No timing comparison was made.

```sh
root=$(mktemp -d)
git archive b6ee279 | tar -xf - -C "$root"
SYNAPSE_NO_IGNORE_BOOTSTRAP=1 python -m synapse index "$root" --force
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.context37 --index "$root"
```
