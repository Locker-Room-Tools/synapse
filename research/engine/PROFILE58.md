# Cycle 58 · Count scoped terms in one SQLite scan

Use one aggregate row per orientation, with a population count and a
conditional count per distinct nonblank term. Apply the same scope,
import exclusion, literal escaping and null handling as individual
queries. Reuse the totals to select page limits inside the same read
snapshot. Independent search calls still count their own results.
The bound is 12 input terms. This needs no persistent index or cache.

## Measurements

Replay the [162 warm requests](ORIENT57.md) in separate processes,
six paired runs using the same two prepared roots. In 44 orientations
the previous engine issued 195 name counts and 44 population counts.
The new one issued 44 combined queries. Each literal still requires
comparison against the scoped declarations. Only table scans and
shared filtering work are reduced.

| Per pass | Cycle 57 median ms | Cycle 58 median ms | Median paired change |
| --- | ---: | ---: | ---: |
| All handlers, elapsed | 1,044.0 | 816.6 | −12.04% |
| Process CPU | 1,010.8 | 793.0 | −13.24% |
| Orientation, elapsed | 677.2 | 484.3 | −19.95% |

Each pair favored cycle 58. Individual orientation reductions ranged
from 15.37% to 52.65% on a shared Apple M4 with concurrent test jobs.
Compute percentages within pairs before taking the median. The ratio
of column medians gives a different number. All reply strings matched
the original ordered digest from [cycle 57](ORIENT57.md). These are
handler measurements excluding MCP transport, model work and indexing.

The first prototype used an aggregate FILTER. We switched to
COUNT(CASE WHEN ... THEN 1 END) to avoid adding a newer SQLite syntax
requirement. The table covers the final variant on Python 3.14.4 and
SQLite 3.50.4. No older SQLite library was tested. The historical
count-reuse experiment now only intercepts scalar count statements.
Its previous cursor substitute discarded extra columns in batch rows.

## What remains expensive

In a separate instrumented pass, declaration pages consumed about 61%
of orientation handler time. The 118 inspection handlers together used
roughly as much time as the 44 orientations. Budget enforcement across
both tools consumed about 18% of combined handler time and workspace
readiness about 22%. Inclusive timings overlap. Avoid adding them or
comparing absolute profiled times across runs.

Next, separate inspection projection costs from path misses. For engine
work, profile readiness substeps and compare byte-preserving changes
on the same fixture. Keep replacement, stale writer, missing grammar
and uncommitted edit checks intact.

## Reproduce

Use the [cycle 56 setup](PROFILE56.md#reproduce) through the two index
commands. Keep the cycle 58 harness at the root and run the following
inside its dev and events environment.

```sh
export PYTHONHASHSEED=0
mkdir "$d/baseline"
git archive 353c166 src | tar -xf - -C "$d/baseline"
for arm in a b b a b a a b a b b a; do
  src="$PWD/src"
  if [ "$arm" = a ]; then src="$d/baseline/src"; fi
  PYTHONPATH="$src:$PWD" python -m research.engine.profile56 "$d/py" "$ts" --once
done
python -m research.engine.profile56 "$d/py" "$ts"
python -m synapse watch stop --workspace "$d/py"
python -m synapse watch stop --workspace "$ts"
```
