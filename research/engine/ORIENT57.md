# Cycle 57 · One count per term and fewer fallback scans

The [cycle 56 fixture](PROFILE56.md#workload) contains 44 orientations
and 118 inspections from 40 solver sessions on Synapse and a VS Code
slice. This is warm handler time including readiness, SQL and JSON.
Cold indexing, transport and model inference are outside the timer.

- A uses the RC3 engine from `4a0747a`.
- B (`a446587`) chooses the page limit from the exact scoped count
  already needed for pagination. Orientation uses the same total for
  crowding and omissions.
- C (`3d551bb`) also returns empty pages early and stops fetching
  once all literal matches are accounted for. FTS candidates pass
  the same literal predicates as the count. The regular search API
  now pins both statements in one SQLite read snapshot, including
  when a watcher inserts a higher-ranked match during the request.

No index migration or cross-request cache is required.

| Per 162 calls | A | B | C | Median paired C vs A |
| --- | ---: | ---: | ---: | ---: |
| Declaration counts | 390 | 195 | 195 | −50% |
| FTS candidate scans | 195 | 195 | 138 | −29% |
| Fallback substring page scans | 187 | 187 | 24 | −87% |
| Wall ms | 1,679.6 | 1,410.2 | 976.2 | −46.9% |
| Process CPU ms | 1,642.1 | 1,357.4 | 954.3 | −46.4% |
| Orientation wall ms | 1,322.7 | 1,022.1 | 635.4 | −56.4% |

Time columns are medians across six fresh processes per build.
Pair by triplet before taking the median of relative changes. The
SQL trace ran separately. Every triplet favored C over A, with wall
reductions of 27.4–51.6%. B reduced paired wall time by 16.5% vs A.
C reduced it by another 29.6% vs B. Background load varied on this
shared Apple M4 running macOS 27.0.1, CPython 3.14.4 and SQLite 3.50.4.
An earlier run under load gave a paired 48.3% reduction before the
independent search snapshot fix. Do not extrapolate these timings to
all projects or to end-to-end agent latency.

All warm and measured responses matched byte for byte. The SHA-256
of the ordered JSON string list was
`398d7b1e0414f163357cb776d8c07f72636cc9e83fa7e6a94fafd2df4a485084`.
A separate [compiler replay](../navigation/MISSES56.md#reproduce) over
19 projects reproduced the stored diagnostics for all 13,033 pairs
(9,423 C#, 2,446 Rust and 1,164 Go). That comparison covers recorded
outcomes, token costs and failure details. It does not retain every
successful reply byte.

## Reproduce

Follow the [input setup](PROFILE56.md#reproduce) through both index
commands. Use the cycle 57 harness from the repository root with the
same database and watcher per input. Keep the two archived source
trees outside the indexed roots.

```sh
export PYTHONHASHSEED=0
mkdir "$d/a" "$d/b"
git archive 4a0747a src | tar -xf - -C "$d/a"
git archive a446587 src | tar -xf - -C "$d/b"
for arm in a b c b c a c a b c b a a c b b a c; do
  src="$d/$arm/src"
  if [ "$arm" = c ]; then src="$PWD/src"; fi
  PYTHONPATH="$src:$PWD" python -m research.engine.profile56 "$d/py" "$ts" --once
done
python -m synapse watch stop --workspace "$d/py"
python -m synapse watch stop --workspace "$ts"
```

Each process warms once, times one pass and checks replies against
its warmup. Compare the printed digests across builds before scoring.
