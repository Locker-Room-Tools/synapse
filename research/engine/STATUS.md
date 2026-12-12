# E1/E2 · First inspection replay · 2026-12-12

Keep the early rejection for coordinator review. When the initial serialization
already exceeds the character cap, replacing a fresh zero estimate with a positive
integer cannot make it fit. Skip the second serialization in that case. Still
check the exact final string for every possible fit. The minimal envelope keeps
both passes because shrinking reuses the previous estimate.

## Warm results

The baseline was c82a8ab (same engine as v0.7.0). Both arms read the same
b6ee279 Synapse index with 174 Python files, 3,779 symbols and an 18,178,048-byte
SQLite file. Apple M4, macOS 27.0.1 arm64, Python 3.14.4, SQLite 3.50.4,
tree-sitter 0.27.0 and tree-sitter-language-pack 1.28.1. No parsing during replay.

All 310 requests matched on handles, budget, UTF-8 length and SHA-256 of the full
wire string. The 232 production targets have invocation sites in both src and
tests. Use file, line and ID order for singles and nonoverlapping triples,
discarding the incomplete triple. The wide case takes the first eight at 500
estimated tokens. Counts below cover serialization inside budget enforcement.
The times are medians of three uninstrumented full passes per group, baseline
then candidate, with concurrent work on the host. Treat them as diagnostics.

| Group | Serializer calls | Cumulative UTF-8 bytes | CPU ms | Wall ms |
| --- | ---: | ---: | ---: | ---: |
| 232 singles | 464 → 464 | 1,675,724 → 1,675,724 | 242 → 237 | 248 → 244 |
| 77 triples | 1,890 → 1,025 | 20,182,481 → 10,778,300 | 313 → 289 | 316 → 297 |
| Wide | 314 → 158 | 4,715,719 → 2,359,157 | 37 → 27 | 37 → 27 |

Triple `3:126` had the largest cumulative serialization among triples,
1,180,581 → 599,787 bytes. A separate warm cProfile pass over the 77 triples
found 945 assemblies in both arms. Baseline cumulative times were 533 ms in
inspection, 286 ms in enforcement and 185 ms in assembly (nested). Including
class peers outside enforcement, serializer calls fell from 2,990 to 2,125.
A SQLite trace counted 988 SELECTs per arm. EXPLAIN QUERY PLAN for the first
triple used idx_symbols_handle and both directional relations indexes, with
temporary B-trees for the final relation ordering term.

## Reproduce

From the engine branch with dependencies and Python grammar available, use an
empty local scratch directory under .ai and the worktree environment.

```sh
export SYNAPSE_DATA_DIR="$PWD/.ai/workspaces-data"
mkdir -p .ai/baseline .ai/pinned-synapse
git archive v0.7.0 src | tar -xf - -C .ai/baseline
git archive b6ee279 | tar -xf - -C .ai/pinned-synapse
.venv/bin/python -m synapse index .ai/pinned-synapse
PYTHONPATH="$PWD/.ai/baseline/src:$PWD" .venv/bin/python research/engine/replay.py .ai/pinned-synapse --iterations 3 > .ai/baseline.json
PYTHONPATH="$PWD/src:$PWD" .venv/bin/python research/engine/replay.py .ai/pinned-synapse --iterations 3 > .ai/candidate.json
.venv/bin/python - <<'PY'
import json
from pathlib import Path
keys = ("case", "symbols", "token_budget", "wire_bytes", "sha256")
a, b = [json.loads(Path(f".ai/{arm}.json").read_text()) for arm in ("baseline", "candidate")]
assert len(a) == len(b) == 310
assert all(x[k] == y[k] for x, y in zip(a, b, strict=True) for k in keys)
PY
```

The instrumented pass measures calls and bytes and warms the index before
timing. This is a core-only replay. Cold builds, MCP transport, other languages,
memory and large-repository tails remain open. Next run quiet paired timing,
then profile assembly on a larger pinned corpus before changing drop order.

## Integration replay

On 2026-12-12 the coordinator compared `v0.7.0` with `7e3dcb5` on a separate
index of the same snapshot. Both arms ran sequentially in the same environment
described above. The order was baseline, candidate, candidate, baseline with
`--iterations 4` per process after its instrumented warmup. No other benchmark
ran concurrently. The host was not dedicated to benchmarking.

The 310 full response digests matched on all four passes through the instrumented
replay. A second check compared 224 serialized orientation, inspection and
continuation results verbatim at several budgets with no differences.

| Warm requests | Baseline wall p50 / p95 (ms) | Candidate wall p50 / p95 (ms) |
| --- | ---: | ---: |
| 232 singles × 8 | 0.959 / 1.689 | 0.956 / 1.691 |
| 77 triples × 8 | 2.428 / 13.198 | 2.495 / 11.849 |

Across eight repetitions of all 310 requests per arm, including the wide case,
total wall time fell from 4,849 to 4,466 ms and CPU time from 4,742 to 4,365 ms.
These totals depend on the batch mix. Single-symbol median time was essentially
flat and the median triple was slightly slower. The one wide input is a stress
case, with median wall time of 37.1 ms before and 26.9 ms after.

### Reproduce the integration checks

Use the same archive, index and environment as above. Run the two replay
commands with `--iterations 4` in order A, B, B, A, keeping four distinct JSON
files. For each arm, pool the eight samples per case. Group by the prefix of
`case` before the colon. Use the median and the nearest-rank 95th percentile
(sorted sample at one-based rank `ceil(0.95 * n)`) of `wall_ns`. For overall
CPU and wall times sum every sample, including the wide case, then divide by
1,000,000 to convert nanoseconds to milliseconds.

The additional byte comparison was a local diagnostic. Recreate the inputs
with the same database and one Python 3.14 `random.Random(822)` instance.

1. Select `handle, name` from `symbols` for `kind IN ('method','function','class')`
   ordered by `id`. For each size in 1, 3, 8, take 32 consecutive
   `rng.sample(rows, size)` draws without resetting the generator.
2. Within each size, number batches from zero. Orient using the sampled names
   with alternating budgets `ORIENT_MIN_TOKEN_BUDGET` and 800. Inspect the
   sampled handles with budgets cycling through `INSPECT_MIN_TOKEN_BUDGET`,
   1871 and 2400. Use the core APIs to specify budgets.
3. For each inspection, follow only the first available `src.next` in symbol
   order, alone, at the default budget. Write each raw response followed by
   a newline. Compare the two files with `cmp`. This yielded 96 orientations,
   96 inspections and 32 continuations on the pinned corpus.

Retain the change in integration. Next investigate repeated assembly and
large-repository reads under E1/E3. The measurements do not establish the
latency of the MCP transport or whole agent tasks.

## E1/E3 · Second cycle · 2026-12-12

Keep the [partial index experiment](SQL.md) offline. Across 70 inspections
per corpus all wire responses matched. On VS Code `src/vs/base` the p95
for common names fell from 4.14 to 1.32 ms, while overall p95 rose from
4.26 to 4.66 ms and the backup grew 9.8%. Synapse aggregate wall time
was nearly flat. SQLite batch writes dominated fresh VS Code builds.
Next test full-graph reads, watch updates and deferred index creation.

## E3/E5/E6 · Third cycle · 2026-12-12

[Fresh rebuilds](BUILDS.md) with batched relation writes (`00bc64d`) took
30% less wall time on VS Code base and 28% less on Synapse across two
runs per arm. Peak RSS rose by 4–12 MB. Both the rebuild and one-file edit
matched baseline data and passed integrity checks. Advance batching for
review. Keep deferred indexes and the unbounded parse cache offline.
Next measure memory on a full graph and test whether deferral still helps
after batching.
