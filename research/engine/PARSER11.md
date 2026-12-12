# Cycle 11 · Parser architecture

On 1,447 VS Code files the median forced build fell from **9.59 to
8.66 seconds** (9.7%). A build with only the parser change took 8.67 s.
Parser CPU inside that build fell by 16.4%. The stored graph, map and
ranked search digests matched in all 12 builds.

## Implementation

- Run the symbol and reference patterns in one tree-sitter traversal.
  The compiled query records the first reference pattern index using
  the byte length of the symbol patterns. This preserves pattern order
  within each projection, including custom symbol predicates. Each parse
  owns its cursor. Standalone symbol and reference readers still run only
  the requested query. TypeScript binding extraction has its own cursor.
- Declarations arrive sorted by start byte, widest first at the same
  start. Keep possible parents until they end, exclude equal spans and
  pick the narrowest enclosing range. This handles crossing ranges.
  Assign the parent ID during construction, avoiding a second allocation.
- Sweep ordered use sites with a heap of candidate owners. Width and
  original input position preserve the previous tie rule, including
  unsorted input to standalone reference extraction. Endpoints remain
  inclusive. This avoids scanning all declarations for every reference.

No workers or persistent parse cache are required. The [earlier pool
experiment](CYCLE5.md) had higher CPU cost across all three samples.

## Forced builds

Use the [cycle 10 corpus and build harness](COLD10.md). A is `0e5a95f`,
B replaces only its `src/synapse/core/indexing/parser.py` with `a4c1ad9`'s
copy, C is `775c20e`. Run A B C C B A B A C C A B on the same host in
fresh processes. Medians include the first run. Python 3.14.4, Apple M4.
RSS is process high water in decimal MB. Graph and map checks, SQLite
integrity, foreign key checks and FTS checks run outside the timer.

| Build | Wall s | CPU s | Parser CPU s | RSS MB | DB MB |
| --- | ---: | ---: | ---: | ---: | ---: |
| A | 9.587 | 9.193 | 5.090 | 176.2 | 228.065 |
| B | 8.667 | 8.302 | 4.256 | 166.2 | 228.065 |
| C | 8.659 | 8.301 | 4.196 | 166.1 | 228.090 |

Timing varied, particularly on the first pass. The four wall times per
build were A (13.85, 9.53, 9.07, 9.65), B (14.93, 8.55, 8.38, 8.78)
and C (11.81, 8.49, 8.47, 8.83). Treat these as local measurements.

## File-level comparison

The [paired harness](parser11_pair.py) warms each language then alternates
ABBA and BAAB by file using the same bytes and Python process. It loads
only the previous parser against the current shared modules. CPU seconds
are normalized to one parse per file. The [parity harness](parser11.py)
separately compares complete parsed objects, including scopes and bindings.

| Root | Files | Symbols | References | Paired CPU s | Equal parsed objects |
| --- | ---: | ---: | ---: | ---: | ---: |
| Pinned Synapse | 174 | 3,779 | 12,766 | 0.661 → 0.622 | 174 |
| VS Code base and editor | 1,447 | 45,087 | 158,484 | 4.860 → 4.108 | 1,447 |
| Full VS Code | 16,734 | 508,244 | 2,115,353 | unpaired | 16,734 |

The full archive comparison ran alongside unrelated work. Its individual
CPU samples were 82.45 and 86.88 s, with different contention. No claim
of a speedup on the full archive follows from the smaller paired run.

For each frozen root use a separate empty, trusted local directory for
snapshots. Set BASE to the cycle 10 archive and run from the integrated
tree. Only load pickle files created locally by this benchmark.

```sh
PYTHONPATH="$BASE/src:." python -m research.engine.parser11 "$ROOT" --snapshots "$OUT"
PYTHONPATH=src:. python -m research.engine.parser11 "$ROOT" --snapshots "$OUT" --verify
PYTHONPATH=src:. python -m research.engine.parser11_pair "$ROOT" "$BASE/src/synapse/core/indexing/parser.py"
```

## Where the remaining work goes

A separate cProfile pass used the integrated parser on each root. The
percentages below divide cumulative time for each operation by cumulative
`parse_source` time. Instrumentation particularly affects Python callbacks.
Use these samples to choose experiments. The build measurements above are
more suitable for assessing performance.

| Phase | Base and editor | Pinned Synapse |
| --- | ---: | ---: |
| Tree construction | 22% | 11% |
| Joint pattern matching | 11% | 7% |
| Symbol projection | 11% | 5% |
| Reference projection | 17% | 11% |
| File scope | <1% | 63% |
| TypeScript module bindings | 35% | 0% |

On the TypeScript-heavy root, module query capture and binding collection
each accounted for about 17% of parser time. On Python, `_walk` accounted
for roughly half of `_build_file_scope`. Next compare a cursor traversal
with the recursive generator and check scope bindings as well as graph
digests. For TypeScript, measure the cost of collecting binding captures
before attempting to combine a third pattern set.

```sh
PYTHONPATH=src:. python -m cProfile -o "$OUT/parser.prof" -m research.engine.parser11 "$ROOT"
python -m pstats "$OUT/parser.prof"
```
