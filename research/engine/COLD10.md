# Cycle 10 · Cold build and full-text search

Forced builds now populate SQLite FTS5 once from the completed symbol
table. In the integrated comparison on 1,447 VS Code base + editor files,
median elapsed time fell **21.6%** and process CPU **23.0%**.

## Profile and decision

The [cycle 9 sample](CYCLE9.md#cold-builds) had shown higher CPU time.
A new cProfile run attributed about 3.6 s of a 19.6 s instrumented build
to symbol insertion through `executemany`. A separate SQLite probe replayed
45,087 symbols from the same seed. CPU including commit was 2.40–2.93 s
with individual inserts and the FTS trigger, 0.91–0.92 s in groups of 32,
and 0.42–0.44 s with a single FTS rebuild. These two observations per
method isolated the write path. They exclude parsing and reference writes.

Only a private, initially empty staging database omits the three FTS
triggers. It still enforces the symbol constraints and unique handles.
Inside the bulk transaction, FTS5 rebuilds external content, then Synapse
installs all three triggers and the secondary indexes before computing
the map. A failure discards staging and preserves the published database.
The schema catalog after publication matches an eager build. In-place
initialization, migrations and watch updates keep eager FTS maintenance.

## Paired observations

First isolate FTS with the same graph logic (`b81ec61` and `f70ab48`).
Two fresh processes per arm ran in A B B A order. Median wall time fell
from 15.85 to 12.63 s. Median CPU for symbol replacement fell from 3.69
to 0.91 s, while finishing the indexes rose from 0.86 to 1.00 s.
All four graphs, repository maps and ranked FTS samples matched.

Then compare cycle 9 with the integrated build, including the additional
[inherited calls](../navigation/TYPESCRIPT10.md). Four fresh processes
per arm ran in A C C A C A A C order.

| Integrated observation | Cycle 9 | Cycle 10 |
| --- | ---: | ---: |
| Wall seconds in run order | 17.18, 15.05, 13.82, 16.04 | 11.12, 12.93, 12.78, 11.59 |
| Median wall seconds | 15.548 | 12.187 |
| Median process CPU seconds | 14.619 | 11.255 |
| Median process peak RSS, decimal MB | 178.3 | 175.5 |
| Database size, decimal MB | 228.045 | 228.065 |

| CPU seconds per stage, median | Cycle 9 | Cycle 10 |
| --- | ---: | ---: |
| Parse sources | 6.385 | 6.183 |
| Replace symbols and initial relations | 3.359 | 0.889 |
| Reconcile references, including relation writes | 2.521 | 2.171 |
| Finish secondary indexes, including deferred FTS | 0.928 | 0.832 |
| Refresh repository map | 0.214 | 0.227 |

Stage medians exclude uninstrumented work and cannot be summed into the
overall median. The graph and map were stable within each arm and changed
across arms with TypeScript resolution. All eight search digests matched.
Each run passed SQLite quick checks, foreign-key checks and FTS integrity
against the symbol table. The workload used a fresh data directory. OS
file caches and host load were uncontrolled. Compare paired runs within
this experiment. Earlier cycles had different host load.

## Reproduce

Use the [frozen base + editor tree](CYCLE8.md#reproduce) and a checkout
of this revision for the [harness](cold10.py). Set `ROOT` to that tree and
`BASE` to an archive of `b81ec61`. Use the same Python environment with
installed grammars for both revisions. The harness measures indexing
before opening the database for digests and integrity checks.

```sh
for arm in A C C A C A A C
do
  src=src
  if [ "$arm" = A ]; then src="$BASE/src"; fi
  PYTHONPATH="$src:." python -m research.engine.cold10 "$ROOT"
done
```
