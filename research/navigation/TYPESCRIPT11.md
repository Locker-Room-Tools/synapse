# Cycle 11 · TypeScript base edits

A comment or body edit in VS Code's `browser/ui/widget.ts` went from
**eight extra files parsed to zero**. Changing its base still parsed all
eight. The graph and consulted paths matched cycle 10 at each checkpoint.

## What the writer can reuse

A caller now stores one SHA-256 digest per consulted base path alongside
its existing `dep:path` rows. The digest includes the path and the module's
sorted exported class names, static and instance method slots, target IDs,
blocking slots, and local parent slots or imported parent specifier and
name. Only a complete set permits reuse. A pending caller loses its
fingerprints and keeps its dependency paths for future invalidation.
Writer 22 updates both sets in one transaction. Schema 7 stays unchanged.

The fast path applies only to callers selected by path alone. The edited
module must have the same digest, other consulted modules and the caller
must still match their indexed content hashes, and no competing sibling
may be present. Changed names still invalidate independently. The
[tests](../../tests/core/indexing/test_typescript_super.py) cover missing
fingerprints, simultaneous edits, re-exports, pending changes, path
competition and switching away from and back into an import cycle.

## Watch replay

Use the [cycle 10 fixture](TYPESCRIPT10.md#reproduction) at VS Code
`3677fc95`, directory `src/vs/base`, with 520 files including 513 TypeScript
files. These adjacent runs compare `0e5a95f` and `1a1f2f1` on a shared Apple
M4 with Python 3.14.4 and tree-sitter-language-pack 1.28.1. Times are
medians in milliseconds for two edits and two reverts per row.

| Edit | Extra files parsed | Wall ms | CPU ms |
| --- | ---: | ---: | ---: |
| Widget comment | 8 → 0 | 200.5 → 27 | 131 → 23 |
| Widget body | 8 → 0 | 260.5 → 105 | 190 → 83.5 |
| `common/lifecycle.ts` comment | 197 → 197 | 3,154.5 → 2,715.5 | 2,723.5 → 2,479.5 |
| `browser/ui/list/listWidget.ts` comment | 18 → 18 | 757 → 793.5 | 642.5 → 689 |
| `common/actions.ts` comment | 25 → 25 | 353 → 338.5 | 328.5 → 291.5 |
| Widget parent | 8 → 8 | 213 → 190.5 | 203.5 → 182.5 |

Start each process with a forced build in a separate data directory.
Time synchronous `WatchWorker.apply_batch` calls and count distinct paths
passed to `references.parse_source`, excluding the initial parse. Append
a comment, wrap `Gesture.ignoreTarget(domNode)` in parentheses, or replace
`extends Disposable` with `extends IDisposable`. After the build and each
row's first edit and final revert, run SQLite `quick_check` and hash all
relation columns ordered by ID plus `dep:path` caller and path pairs
ordered by both columns. All 13 paired checks matched. An earlier
prototype and baseline also matched on all 13 checks.

## Cold cost and limits

The forced builds took 7.86 → 8.03 s wall and 6.55 → 6.37 s CPU.
Peak RSS was 92.1 → 94.4 MB. The database grew by 4 KiB for 42
fingerprints across ten distinct modules. A separate in-memory SQLite
replay hashed the ten parsed modules once each and replaced all 513
fingerprint sets in 2.44 ms of CPU (median of 31 passes, excluding
parsing, foreign key checks and disk commits). Shared host load and
small samples preclude a general timing claim. The other three files
still trigger name invalidation. Next, measure exported function changes
separately before narrowing that path.
