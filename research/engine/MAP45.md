# Cycle 45 · Retaining declarations on warm edits

The integrated writer reduced median worker wall time by 38.7% and
process CPU by 36.3% on four warm edits of one large TypeScript file.
The [four-language replay](MULTI45.md) checks other edit shapes and
project sizes. These measurements cover the SQLite worker after startup.
They exclude filesystem event delivery, the first rebuild and MCP calls.

## What survives a write

[Transactional reconciliation](../../src/synapse/core/index/writes.py)
matches declarations in file order. It retains a prefix with equal IDs,
handles and metadata, updating ranges and signatures only where needed.
A mismatch replaces the rest in order. This removes stale rows on
deletion and keeps the existing uniqueness checks on insert. A failed
insert rolls back the transaction. Direct replacement outside this path
still replaces the full set.

[Schema 8](../../src/synapse/core/index/schema.py) limits the external
FTS5 update trigger to changes in rowid, name, qualified name or file
path. Existing version 6 and 7 stores replace the old trigger on
migration. The [writer contract](../../src/synapse/core/index/contract.py)
moves to 34. Navigation readiness retires older writers and the changed
fingerprint triggers one full rebuild of older indexes. Deferred cold
builds still populate FTS from the final table.

| Edit | Cycle 44 symbol deletes / inserts | Cycle 45 deletes / inserts | Cycle 45 updates |
| --- | ---: | ---: | ---: |
| Body change | 1,253 / 1,253 | 0 / 0 | 995 |
| Append an export | 1,253 / 1,254 | 0 / 1 | 0 |
| Remove the export | 1,254 / 1,253 | 1 / 0 | 0 |
| Restore the body | 1,253 / 1,253 | 0 / 0 | 995 |

The body change moved byte ranges. SQLite counted exactly 995 changes
during the symbol updates, with no additional FTS changes. The same
edit shifted [5,079 references](OFFSETS45.md). The integrated writer
updated all 5,079 in place. A conflict or incompatible suffix takes
the ordered replacement path.

## Three-way comparison

Use CPython 3.14.4 on macOS arm64, a clean cycle 44 build of the
[16,734-file VS Code archive](MAP44.md) and a separate APFS clone of
the closed SQLite database for each worker. Compare A (`a012d22`),
B (declaration and FTS changes from `b4932e8`) and C (B plus reference
updates from `703c0fe`, integrated at `6398e33`). These letters are local
to this comparison. Instantiate the workers directly to start from the
same rows and exclude lifecycle rebuilds. Only one worker runs at a time.

In `src/vs/platform/agentHost/node/copilot/copilotAgentSession.ts`,
replace the first `new Error` with `new TypeError`. Append the line
`export function uniqueArrayTrial39(): number { return 39; }` with
a leading and trailing newline. Remove it, then restore the file.
For each step write the same bytes before calling each worker. Measure
only `WatchWorker.apply_batch` on this path. Discard one warmup sequence
in ABC order. Run six sequences with the worker order ABC, BCA, CAB,
CBA, ACB and BAC. Values are medians in milliseconds.

| Edit | Samples per worker | Wall A / B / C | Process CPU A / B / C |
| --- | ---: | ---: | ---: |
| Body and restoration | 12 | 1,366 / 1,109 / 792 | 1,247 / 969 / 698 |
| Export addition and removal | 12 | 927 / 605 / 617 | 859 / 585 / 572 |
| All four edits | 24 | 1,150 / 962 / 705 | 983 / 730 / 626 |

Host load varied. Wall times ranged from 794 to 3,449 ms for A,
496 to 2,478 for B and 512 to 2,616 for C. Export edits did not shift
references. The small difference between B and C there is inconclusive.
A separate ABBA replay with two measured sequences after warmup per
block gave 972 / 673 ms for A / B and 902 / 640 ms of CPU. Compare
variants within the same replay.

## Validation and limits

During separate instrumented runs, compare the serialized map and
ordered symbol, relation and import rows for the caller, its direct
importer and 107 dependency paths at every step. Include the top 100
FTS IDs and ranks ordered by rank and stable ID for `copilotAgentSession`,
`uniqueArrayTrial39`, `handleRequest` and `submit`.
All four digests agreed across A, B and C. Recomputing the full map
after the export addition in C also matched the stored map.

After restoration, the second B clone and the interleaved C clone
matched the clean store on all 508,305 symbols, 2,499,731 relations,
80,453 import facts, 16,734 file records excluding indexing timestamps
and all index metadata. Foreign keys and the rank 1 FTS5 external-content
integrity check passed. The table comparison excludes physical rowids
and FTS internals.

The same graph can yield [different incoming samples](OFFSETS45.md)
when traversal caps rows across files. Measure recovery of known paths
through popular targets before changing that query. The next write
experiment should isolate export edits that change relation counts.
The paired runs, counters and digests are recorded in the local cycle
45 worktree under `.ai/` (`triad.py`, `bench.py`, `check45.py` and
`parity.py` with their logs).
