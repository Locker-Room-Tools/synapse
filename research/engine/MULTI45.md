# Cycle 45 · Warm SQLite edits in four languages

Compare A (`0da1d5f`), B (`a012d22`, [cycle 44](MAP44.md)) and
C (`b4932e8`, declaration retention). Also check D (`6398e33`, including
`703c0fe` for shifted reference updates) for parity, write counts and a separate paired timing run.
Eight projects cover 734 indexed files, 24,064 symbols and 98,514 relations before editing.

## What changed on disk

Count rows affected by SQLite insert, delete and update triggers on
`symbols` and `relations` during one sequence per project. These totals
cover 32 edits per writer. Physical pages, FTS internal writes, import
facts and metadata are outside the counts.

| Writer | Relations deleted / inserted | Relations updated | Symbols deleted / inserted | Symbols updated |
| --- | ---: | ---: | ---: | ---: |
| A | 37,975 / 37,975 | 0 | 9,292 / 9,292 | 0 |
| B | 19,331 / 19,331 | 0 | 9,292 / 9,292 | 0 |
| C | 19,331 / 19,331 | 0 | 8 / 8 | 3,636 |
| D | 4,015 / 4,015 | 15,316 | 8 / 8 | 3,636 |

The eight inserted symbols in C are the eight new declarations.
Removing them accounts for all eight deletions. The remaining symbol
writes update existing rows. The equal-width Cobra call change left
all 225 symbols untouched, but replaced 536 relations in each direction.
The ripgrep body edit shifted offsets and updated 1,035 of 1,049 symbols.

Appending a declaration changed the relation count by one in Gin, Cobra
and MediatR. Each edit there still replaced the file's relations in B,
C and D. The other five projects kept every relation on append and
removal. For the body edits and restorations, D updated the affected
references in place in all projects except Cobra.

## Warm edit latency

Each project contributes 16 observations per writer, four per edit.
The table reports median milliseconds. The last three rows pool edits
across projects. Host load varied between blocks.

| Project or edit | Wall A / B / C | Process CPU A / B / C |
| --- | ---: | ---: |
| Click | 151.6 / 148.4 / 153.6 | 148.7 / 142.7 / 151.4 |
| pytest internals | 248.7 / 229.2 / 270.9 | 239.5 / 216.3 / 247.8 |
| Gin | 65.2 / 60.8 / 59.4 | 62.8 / 57.9 / 53.9 |
| Cobra | 75.1 / 61.5 / 73.3 | 71.8 / 59.9 / 61.4 |
| serde_json | 143.0 / 131.5 / 175.4 | 137.9 / 122.8 / 132.4 |
| ripgrep | 309.9 / 341.9 / 318.7 | 293.0 / 332.1 / 288.8 |
| Dapper | 570.7 / 544.4 / 658.1 | 517.7 / 517.0 / 619.5 |
| MediatR | 123.5 / 159.4 / 196.6 | 114.3 / 155.5 / 180.8 |
| Body and restoration | 97.1 / 86.1 / 99.0 | 93.9 / 84.5 / 83.9 |
| Declaration addition and removal | 264.0 / 288.7 / 326.7 | 247.1 / 282.9 / 294.0 |
| All edits | 151.6 / 138.4 / 167.0 | 148.7 / 136.9 / 151.4 |

The pooled median for C was higher than both earlier builds. The second
block was also slower for every writer. Median wall times by block rose
from 127 to 193 ms for A, 115 to 198 ms for B and 133 to 252 ms for C.
This run demonstrates fewer row writes. It cannot separate a latency
regression from load variation.

## Paired follow-up with the combined writer

Run the same eight projects with B and D in separate persistent processes
and independent temporary directories. Warm each project once per writer.
Synchronize the two workers before each timed edit. Alternate the order
of the workers across four sequences (BD, DB, DB, BD), running the
second worker only after the first has completed each edit. Keep the
synchronization outside the timer. The local driver and raw timing log
are in the cycle 45 worktree under `.ai/paired.py` and `.ai/paired.jsonl`.

| Project or edit | Median wall ms B / D | Median CPU ms B / D | Pairs with lower wall time in D |
| --- | ---: | ---: | ---: |
| Click | 184.5 / 153.0 | 178.1 / 141.4 | 15/16 |
| pytest internals | 251.3 / 209.4 | 233.1 / 206.3 | 14/16 |
| Gin | 77.6 / 48.0 | 66.9 / 45.0 | 16/16 |
| Cobra | 64.2 / 44.3 | 62.1 / 42.7 | 16/16 |
| serde_json | 124.4 / 94.9 | 120.6 / 93.3 | 15/16 |
| ripgrep | 275.0 / 168.0 | 269.7 / 165.7 | 16/16 |
| Dapper | 422.2 / 365.2 | 399.1 / 360.1 | 14/16 |
| MediatR | 112.5 / 106.2 | 110.7 / 104.8 | 13/16 |
| Body and restoration | 87.7 / 53.3 | 81.6 / 50.9 | 64/64 |
| Declaration addition and removal | 214.4 / 208.6 | 209.7 / 202.5 | 55/64 |
| All edits | 158.4 / 114.7 | 152.9 / 112.0 | 119/128 |

Median wall time across these edits fell by 27.6%. Process CPU was lower
in 118/128 pairs. The largest gains came from changing and restoring a
function body. Adding and removing a declaration still took a similar
amount of time. This follow-up compares the combined changes with cycle
44. It does not isolate the effect of declaration retention alone.

## Correctness checks

After every edit, rebuild from the same source tree in a separate,
empty data directory. Compare SHA-256 digests of all symbol and relation
columns in per-file rowid order, import facts, file records, the serialized
repository map and other metadata. Verify the absolute project root
separately and omit indexing timestamps. Check foreign keys and run
the FTS5 external-content integrity check with rank 1 on each database.
Compare the complete list of stable IDs and scores for a quoted filename
OR `Cycle45Probe` search ordered by rank and stable ID.

All 128 incremental states matched their own clean builds. The 32 state
digests also matched across the four writers after excluding the
reference fingerprint. That field matched the clean build for each writer
and changed between B and C with the writer contract.

## Reproduce

Use the [local replay](multi45.py) with Python 3.14.4, SQLite 3.50.4,
tree-sitter 0.27.0, language pack 1.28.1 and tree-sitter-c-sharp 0.24.0.
The measurements ran on Apple M4, Darwin 27 arm64. Sync the locked dev
and events extras and use already installed grammars. Supply local PAX
archives named `owner_repository.tgz` at the [pinned commits](../benchmarks/projects.tsv)
for Gin, Cobra, serde_json, ripgrep, Dapper and MediatR. The harness
verifies the commit comment, strips the top directory and copies regular
files of the relevant language. For Python it copies the installed
`click` (8.4.1) and `_pytest` (9.2.0) package directories' Python files.

1. In a temporary root, force an initial build and create a watch worker.
2. Apply the first body substitution in `EDITS`, append one top-level
   declaration, remove it and restore the original bytes. Each batch
   contains only the edited path.
3. For validation, run once per writer without `--repeat`. For timing,
   use a separate invocation per writer in ABCBAC order. Each invocation
   warms up with one sequence per project and times two more. Record only
   `WatchWorker.apply_batch` without triggers or validation in that
   process. An extra block after the first C loaded the integrated writer.
   Exclude it and rerun C from its Git archive at the end. The integrated
   parity run overlapped parts of the second B and A blocks.

```sh
export PYTHONHASHSEED=0
export PYTHONPATH="$writer/src"
python research/engine/multi45.py "$archives"
python research/engine/multi45.py "$archives" --repeat 2
```

These controlled edits use real source files. They cover one file per
project, with no background watcher, compiler check, filesystem event
delay, migration or MCP request. The search check covers one query per
state. Global rowid order and tied results without a stable tie breaker
can still differ across histories.
