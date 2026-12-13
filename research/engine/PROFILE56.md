# Cycle 56 · Warm navigation on recorded solver requests

Prioritize the duplicate declaration count in orientation. In 44 orientations
of 195 terms, the engine counted matching names **twice per term**. Reusing
the first count inside one read snapshot preserved every reply in this replay.
Keep the existing unresolved-reference index and exact omission totals.

## Workload

The [fixture](profile56.jsonl) preserves the request arguments and order
of 40 benchmark sessions from [trial 8](../benchmarks/TRIAL8.md),
[9](../benchmarks/TRIAL9.md), [10](../benchmarks/TRIAL10.md) and
[11](../benchmarks/TRIAL11.md), with 12, 12, 8 and 8 sessions respectively.
Each line starts with the corpus key. Both experimental arms are included.
There are no answers, responses, timings or session IDs. These requests
came from solvers working on ten selected questions. RC3 replays their
choices unchanged, without earlier experimental response transformations.
A solver seeing today's responses could choose different follow-ups.

| Frozen input | Files | Symbols | Sessions | Calls |
| --- | ---: | ---: | ---: | ---: |
| Synapse `b6ee279` | 174 | 3,779 | 20 | 95 |
| VS Code `3677fc95`, `src/vs/base` only | 520 | 14,080 | 20 | 67 |

[Replay](profile56.py) calls the [trial gateway](../benchmarks/trial.py)
in process, including readiness, SQLite and JSON generation. Warm both
indexes and watchers, then measure seven uninstrumented passes. Check
each reply byte for byte against its RC3 warm-up. All 37 path requests
found routes, all 21 line requests returned windows, and no selector was
missing or rejected. The ordinary inspection group includes one continuation.
Timing excludes cold setup, MCP transport, model work and application tests.
The separate synthetic stress set uses the [SQL replay](sql_replay.py)
to select the ten most frequent unresolved names with declarations in the VS Code slice,
from `test` (2,656 sites) to `map` (573).

## Measurements

RC3 `7f230a3` on macOS 27.0.1 arm64, Apple M4, Python 3.14.4 and SQLite
3.50.4. The median full pass took 3,125 ms. Orientation accounted for
77.5% of all uninstrumented handler time. Percentiles use pooled calls
across the seven passes and nearest rank for p95.

| Request | Calls per pass | Median ms | p95 ms | Mean total ms per pass |
| --- | ---: | ---: | ---: | ---: |
| Orient | 44 | 40.84 | 122.29 | 2,380 |
| Inspect | 60 | 5.71 | 21.06 | 472 |
| Path | 37 | 3.96 | 6.03 | 149 |
| Line | 21 | 3.35 | 4.60 | 70 |
| Synthetic common names, separate | 10 | 2.84 | 3.97 | 30 |

One separate cProfile pass attributed 1,836 ms to `_match_all_terms`,
including 571 ms for `symbol_name_match_count` and 1,166 ms for
`_search_page`. Readiness via `_navigation_workspace` took 379 ms and
`enforce_budget` took 335 ms. `unresolved_references_by_name` took
11.75 ms of 2,999.64 ms across both handlers (0.39%), or 1.25% of
inspection time. Even on the synthetic names it took 2.17 ms of 39.68 ms
(5.5%). These are inclusive times under instrumentation. Nested entries
overlap and the shared machine was running other measurements.

## Why the count repeats

[Orientation](../../src/synapse/core/navigation/orient.py#L258) needs the
exact number before choosing the crowded page limit. It ignores the page
metadata [returned next](../../src/synapse/core/navigation/orient.py#L274).
[The page reader](../../src/synapse/core/index/reads.py#L610) repeats the
same literal name and qualified-name predicate as
[the initial count](../../src/synapse/core/index/reads.py#L631), including
the import exclusion. A separate SQLite trace counted 4,012 statements per
recorded pass including transaction control and PRAGMAs. It also emitted
664 FTS internal events prefixed with `--`, excluded from that total.

| Selected statements | Executions |
| --- | ---: |
| Initial name count / page count | 195 / 195 |
| Fallback LIKE page after partial FTS | 187 |
| Path page / path count | 195 / 195 |
| Readiness statements including BEGIN | 810 |
| Unresolved name page / exact count | 158 / 8 |

[Unresolved-name lookup](../../src/synapse/core/index/reads.py#L1781)
only requests a count after filling the page. All ten synthetic calls hit
that branch. Frequency on deliberately crowded names would overstate the
potential impact here.

## Paired experiment

A uses the standard connection. B remembers only the last matching symbol
count on each connection. It compares whitespace-normalized SQL and bound
values and returns the scalar through an extra `SELECT ?` cursor. This
research-only shortcut assumes the fixed read-only queries in this replay.
ABBA twice yielded 195 hits per B pass. Every reply matched the baseline.

| Full pass measurement | A median ms | B median ms | Median paired change | Paired range |
| --- | ---: | ---: | ---: | ---: |
| Wall | 2,684 | 1,995 | −15.3% | −44.6% to +5.1% |
| Process CPU | 2,508 | 1,877 | −16.8% | −42.5% to −3.3% |
| Orient wall only | 2,111 | 1,437 | −22.2% | −48.4% to −5.9% |

Compute `100 × (B / A − 1)` within each adjacent pair before taking the
median. One of four complete passes got slower in wall time. The wide
spread limits confidence in the size of the gain. This experiment measures
an opportunity in the engine, with no change to production behavior.

Next, let the name-only page reader reuse the exact count inside the same
snapshot. Preserve metadata for independent paginated callers. Verify scoped
paths, escaped wildcards, imports, empty pages and both crowd limits. Repeat
on a larger corpus and a quiet host before forecasting latency. A cross-call
cache would need separate invalidation guarantees.

## Reproduce

Use the locked dev and events extras, installed grammars and local Git objects
for both [pinned inputs](../benchmarks/CHAINS.md#reproduce). Use a fresh
scratch directory, with `VSCODE_REPO` pointing to the local Git checkout.

```sh
mkdir -p .ai
d=$(mktemp -d "$PWD/.ai/profile56.XXXXXX")
mkdir "$d/py" "$d/ts"
export SYNAPSE_DATA_DIR="$d/data" SYNAPSE_NO_IGNORE_BOOTSTRAP=1
git archive b6ee279 | tar -xf - -C "$d/py"
git -C "$VSCODE_REPO" archive 3677fc95d0132b38fd8e8b64b8946d4709499eca src/vs/base | tar -xf - -C "$d/ts"
ts="$d/ts/src/vs/base"
python -m synapse index "$d/py" --force
python -m synapse index "$ts" --force
python -m research.engine.profile56 "$d/py" "$ts"
python -m synapse watch stop --workspace "$d/py"
python -m synapse watch stop --workspace "$ts"
```
