# Cycle 39 B · Repository maps after edits to files with imports and calls

A one-line TypeScript edit can shift every byte offset below it. On a
profiled restore of `codiconsUtil.ts`, refreshing the map took 121 of 151 ms
on `6304047`. The bridge cache hit, but ranking trusted targets still took
44 ms and fallback anchors took 32 ms.

The watch transaction now compares the evidence the map uses in the two
file snapshots. Each import, containment count and exact or scoped target
must survive, including reference multiplicity, resolution and example
lines. Unresolved calls and byte offsets can change. Changed declarations
must have no trusted incoming references, own no containment edges and
stay outside the fallback pool. The worker refreshes counts and selects
entrypoints again. The existing dependent, partition and new-file import
checks still apply.

A trial exposed a tie at the 200th fallback declaration. Reordering two
classes with identically named methods on one line changed which method
SQLite returned. The shortcut now declines ties on kind, name, path and
line. A regression test reproduces this case. No schema or map format
change.

## Worker replay

Apple M4, 16 GiB, macOS arm64, CPython 3.14.4, tree-sitter 0.27.0 and
tree-sitter-language-pack 1.28.1. Use a disposable copy of
`src/vs/{base,editor}` from the [VS Code archive](../context/DI9.md),
with its own store and no daemon. The initial forced index had 1,447
files and 45,087 symbols. Both files below are in `src/vs/base/common`.
The first imports two modules and calls `isString` in `types.ts`. The
second imports four and calls `findFirstIdxMonotonousOrArrLen` in
`arraysFind.ts`. Both calls resolved as scoped.

1. Replace the first `new Error` with `new TypeError` on the same line.
2. Append a newline, `export function uniqueArrayTrial39(): number { return 39; }`
   and a newline.
3. Remove the suffix.
4. Restore the original text.

For each file use ABBA order, A at `6304047` and B with this change.
Three sequences per process, one process per block, shared warm index,
no cache flush. Time only `WatchWorker.apply_batch` for the one path.
Check the stored map against complete recomputation after each step
outside the timer. These times exclude filesystem discovery and scheduling.

| Median ms, six batches per cell | Change error | Add export | Remove export | Restore |
| --- | ---: | ---: | ---: | ---: |
| codiconsUtil.ts A | 98.62 | 157.92 | 148.07 | 91.64 |
| codiconsUtil.ts B | 21.36 | 75.63 | 73.55 | 17.95 |
| arrays.ts A | 505.38 | 934.12 | 912.56 | 502.46 |
| arrays.ts B | 419.55 | 814.27 | 803.69 | 407.42 |

Separate parity runs matched SHA-256 digests of the serialized map and
all ordered symbol, relation and import fact rows against forced builds
of the three distinct states of each file.

The host ran concurrent workloads. A preliminary replay before the tie
guard saw 220 versus 35 ms for the first edit and slightly slower export
changes in `arrays.ts` with the candidate. Six observations do not establish tail
latency or how often edits qualify. Reconciliation remains expensive in
`arrays.ts`. Adding the export took 175 parser calls versus 14 in
`codiconsUtil.ts` in separate profiles. Next profile invalidation of
importers when an unrelated export changes.

## Full checkout check

Repeat the four edits on `codiconsUtil.ts` in the full VS Code source
fixture (16,734 files, 508,305 symbols). Use a separate APFS clone of
the same closed index for each run, the same source path and no daemon.
Compare the stored serialized map and ordered symbols and relations of
the edited file by SHA-256 after each operation. All four pairs matched.

| Worker seconds | Change error | Add export | Remove export | Restore |
| --- | ---: | ---: | ---: | ---: |
| `6304047` | 13.789 | 11.947 | 10.975 | 8.839 |
| `444db2c` | 0.679 | 0.968 | 0.279 | 0.145 |

One sequence per build, baseline first, with a preliminary candidate
between builds. OS caches and competing loads can affect these timings.
The full fixture comparison used the cycle 38 resolver throughout.
The forced rebuild checks above cover the smaller fixture.
