# Cycle 9 · Watch lookups by name

Median synchronous watch time fell from **275 to 148 ms** for a one-file
body edit and **305 to 178 ms** for four files together. This compares
`db15689` with the isolated engine at `5f9c821` on VS Code base + editor.
The workload preserves the graph. The shared machine had variable load,
including a noticeable difference in parsing times for unchanged code.

## Two SQL costs

Of 192,639 relations, 158,484 were references. With three or seven affected
names, SQLite chose the kind index and visited every reference to find
two or five referring files, respectively. For up to eight names, `likely(kind = ?)` tells the
planner that the kind filter has low selectivity. SQLite used the existing
name index instead. Larger sets retain the original query.

To stress the hint, rank non-null referenced names by descending count
then spelling. Compare the same distinct file IDs with and without the
hint, alternating A B B A B A on one seed connection. Medians in process
CPU ms include fetching results. The 16–500 rows show an offline probe
extending the hint beyond the shipped limit.

| Most frequent names | Files | Without hint | With hint |
| ---: | ---: | ---: | ---: |
| 2 | 447 | 51.3 | 18.2 |
| 4 | 692 | 53.8 | 31.9 |
| 8 | 1,031 | 57.1 | 40.8 |
| 16 | 1,159 | 60.4 | 59.4 |
| 32 | 1,231 | 66.2 | 73.9 |
| 500 | 1,314 | 70.0 | 145.9 |

The resolution query scanned 45,087 symbols to find **zero** exceptional
spellings. SQLite now maintains a partial index using the same predicate
as the read. The query also works without that index. The watch lock
protects installation on populated databases. Forced builds defer creation
until the bulk load finishes. Schema 7 and writer 19 suffice for this
engine change. No graph rows or extraction rules changed.

Adding the index to the seed took 17 ms CPU in one run and grew the
database from 228,052,992 to 228,057,088 bytes. To isolate write costs,
copy `name, kind, qualified_name, id` from all symbols into a scratch
in-memory table with no other indexes. Time `INSERT INTO symbols SELECT *
FROM src` with and without the partial index. For the unindexed arm,
fetch the exception rows, create the index, fetch again and compare
sorted results. Drop the index and clear the table between samples.
Repeat A B B A B A A B twice. The synthetic variant replaces all dots in
qualified names with `::`. These CPU medians isolate SQL on a reduced
table and exclude the rest of the indexer.

| Scratch input | Exceptions | Insert ms, A → B | Fetch ms, A → B | Create ms | Added bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original | 0 | 6.3 → 30.3 | 19.9 → 0.04 | 19.7 | 4,096 |
| Synthetic | 21,749 | 4.6 → 38.6 | 34.2 → 20.4 | 23.6 | 307,200 |

## Watch replay

The [cycle 8 replay](burst.py) used 1,447 files. Each fresh process
restored a copy of the same seed, upgraded before timing for B. Each
applied a single edit and revert, then four edits and their revert.
Medians pool eight correlated observations per size and build. Timing
excludes event delivery, file writes, setup and digest checks. The
process high-water RSS through the last step includes earlier checks.
All 32 graph and loaded-map digests matched the seed. A separate
candidate replay matched a fresh forced rebuild after each of four steps.
SQLite `quick_check` passed on the upgraded seed.

| Median per batch | One file A → B | Four files A → B |
| --- | ---: | ---: |
| Wall ms | 274.6 → 147.5 | 305.2 → 178.0 |
| CPU ms | 249.6 → 138.5 | 276.7 → 167.0 |
| Replace symbols CPU ms | 7.0 → 6.0 | 24.2 → 22.0 |
| Reconciliation CPU ms, inclusive | 179.9 → 86.7 | 205.1 → 105.6 |
| Find referring files CPU ms | 48.7 → 0.1 | 53.1 → 0.2 |
| Parse dependents and exports CPU ms | 83.6 → 70.5 | 88.1 → 78.2 |
| Peak RSS, decimal MB | 51.2 → 57.1 | 51.2 → 57.2 |

[Watch tests](../../tests/core/watch/test_incremental_facts.py) compare
a Python caller, C++ member and renamed TypeScript export with a forced
rebuild. They also compare lazy and eager candidates for dotted simple
names, different separators and an embedded NUL, with and without the
partial index. A [two-process test](../../tests/core/test_multiprocess_rebuild.py)
checks that competing navigations converge on the upgraded index under
the watch lock and preserve file timestamps.

## Reproduce

Use the [cycle 8 archive instructions](CYCLE8.md#reproduce) with
`db15689` for A and `5f9c821` for B. This run used an Apple M4 on macOS
with Python 3.14.4, SQLite 3.50.4, tree-sitter 0.27.0 and language pack
1.28.1. Use the same environment and local cached grammars for both.

```sh
PYTHONPATH="$d/A/src" python -m research.engine.burst "$root" "$d/A.db"
cp "$d/A.db" "$d/B.db"
PYTHONPATH="$d/B/src" python - "$d/B.db" <<'PY'
import sys
from pathlib import Path
from synapse.core.index import install_relation_index
install_relation_index(Path(sys.argv[1]))
PY
for arm in A B B A B A A B; do
  PYTHONPATH="$d/$arm/src" python -m research.engine.burst "$root" "$d/$arm.db"
done
PYTHONPATH="$d/B/src" python -m research.engine.burst "$root" "$d/B.db" --verify
```

Next profile reparsing of dependent files and exports on large checkouts.
Measure mixed-separator repositories separately because each lazy batch
still reads every exception. Repeat the dense-name probe before extending
the hint to larger sets.

## Integrated watch and cold comparison

The first integration of imported base methods revisited ordinary method
calls with a matching name and import. On the four-file burst this drove
median watch wall time from 307 to 1,528 ms, largely in parsing. The fix
records the `super.name` spelling in the existing qualified-name column
for calls through a direct imported base. It includes pending targets,
so a method becoming eligible can still repair the graph. The additional
invalidation query now checks this spelling before considering imports.
Ordinary affected-name reconciliation is unchanged.

We repeated the [cycle 8 replay](CYCLE8.md#integrated-comparison) on
VS Code base + editor (1,447 files) using the cycle 8 seed for A and
a fresh integrated cycle 9 seed for B. Four processes per arm ran in
A B B A B A A B order. Each measured one edit and revert and one four-file
edit and revert. Rows pool eight correlated timings per arm and size.
The machine was shared. Compare within each pair of arms only.

| Integrated medians | One file A → B | Four files A → B |
| --- | ---: | ---: |
| Wall, ms | 196.5 → 157.3 | 208.9 → 155.1 |
| CPU, ms | 168.8 → 139.4 | 200.3 → 148.9 |
| Peak RSS, decimal MB | 56.9 → 57.2 | 57.5 → 57.8 |

All 32 graph and map digests matched their respective seed. A separate
four-step `--verify` run matched a fresh build after each step. The two
seeds differ because the TypeScript graph gained new targets.

### Cold builds

After other benchmark and test processes finished, we forced indexing in
eight separate processes and empty data directories on the same files,
again in A B B A B A A B order. No OS page-cache flush was attempted.
Each digest matched its arm's seed.

| Arm | Wall seconds, in order within arm | Median wall | Median CPU | Median peak RSS |
| --- | --- | ---: | ---: | ---: |
| Cycle 8 | 8.26, 9.81, 9.52, 9.36 | 9.439 s | 9.073 s | 175.2 MB |
| Cycle 9 | 8.69, 9.72, 10.15, 10.93 | 9.936 s | 9.679 s | 178.6 MB |

Median wall time rose 5.3% and CPU rose 6.7%. Four observations per arm
with overlapping times do not establish the size or cause of a regression.
Next, isolate class member collection, mutation detection and index creation.
These samples cover the integrated engine before the DI-only path lookup
hint. They do not measure first use of a full VS Code checkout.
