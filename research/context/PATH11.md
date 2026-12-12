# Cycle 11 · Requesting a known intermediate

Use `mode="path"` with `[start, via, end]` when the caller can name a
specific helper. On the [seven branch cases](PATH10.md#which-branch-was-visible)
this recovered every labeled route, including RadiantLines. Against two
separate path requests it saved one call per question and 17.3% of the
visible tokens, or 14.3% with excerpts. Keep the two-symbol form for
general exploration. It cost less on the fixed set at the same hit count.

## Evidence and cost

The [replay](path11_replay.py) includes one orientation per question. The
ordinary arm asks for both endpoint names. Both other arms also receive
the labeled helper name. They select handles by name and file from that
orientation, then request the two legs separately or together. The split
arm always asks for both legs, including on misses. All names resolved.
A hit requires the labeled intermediate, both file and line witnesses,
invocation usage and exact or scoped resolution. Each returned excerpt
was checked against disk. Token counts use o200k_base on compact JSON
arguments and replies, including misses. Calls are per run, with plain
and source runs counted separately.

| Set | Request | Hits | Plain tokens | With excerpts | Calls |
| --- | --- | ---: | ---: | ---: | ---: |
| Branch | Two endpoints | 0/7 | 4,241 | 5,782 | 14 |
| Branch | Separate legs | 7/7 | 5,889 | 7,823 | 21 |
| Branch | Through helper | 7/7 | 4,868 | 6,704 | 14 |
| [Fixed](../benchmarks/CHAINS.md) | Two endpoints | 60/64 | 43,304 | 58,418 | 128 |
| Fixed | Separate legs | 60/64 | 62,373 | 78,831 | 192 |
| Fixed | Through helper | 60/64 | 52,783 | 67,897 | 128 |

The fixed set includes four Python misses in each arm. In the branch
set, FloatingIcons and RadiantLines share endpoints. All seven questions
were selected because the first route missed the requested calls. These
counts measure structural evidence given a known helper. They cannot
estimate branch frequency, helper discovery, answer quality or billing.

The [search](../../docs/tools.md#following-a-call-path) shares five hops
and 64 symbol visits across both legs in one read snapshot. It reserves
one hop and one visit for the second leg. Either leg can miss even if
two independent searches succeed. A greedy first leg may block a later
connection, and the search never retries another prefix. On a miss check
`coverage.failed_leg` and `coverage.limits_hit`. No partial route is emitted.

The ordinary two-symbol path replies stayed byte-identical across all
142 requests, including source runs. SHA-256 of concatenated replies
in replay order matched the cycle 10 checkpoint `0e5a95f`.

| Root | SHA-256 |
| --- | --- |
| Python | `9c03d51ddf74711899b4cf560f20b41501c68e119fb9af173e57055b722e68df` |
| TypeScript | `f0569b9e7cbae2b84a5a25eb702e9af7ba4641a84280af89e4aa362056c8053e` |

Next, measure how often a solver can identify the helper from a scenario
alone. Include wrong helper guesses and count follow-ups after a miss.

## Reproduce

Use the [frozen roots](../benchmarks/CHAINS.md#reproduce) for Synapse
`b6ee279` and VS Code `3677fc95d0132b38fd8e8b64b8946d4709499eca`.
Use the checkpoint and this path change on the same writer and index.
The run used Python 3.14.4, local grammars and the cached tokenizer.

```sh
export SYNAPSE_NO_IGNORE_BOOTSTRAP=1
mkdir -p "$d/cycle10" "$d/path11"
git archive 0e5a95f src | tar -xf - -C "$d/cycle10"
git archive a415495 src | tar -xf - -C "$d/path11"
for lang in py ts
do
  root="$d/py"
  if [ "$lang" = ts ]; then root="$d/ts/src/vs/base"; fi
  export PYTHONPATH="$d/cycle10/src:."
  uv run --offline --frozen --extra dev python -m synapse index "$root" --force
  uv run --offline --frozen --extra dev --with tiktoken==0.14.0 python -m research.context.path11_replay "$lang" "$root" --pairs-only
  export PYTHONPATH="$d/path11/src:."
  uv run --offline --frozen --extra dev --with tiktoken==0.14.0 python -m research.context.path11_replay "$lang" "$root"
done
```

Both repeats produced identical JSON. Pinning the engine sources isolates
this comparison from later writer and extractor changes.
