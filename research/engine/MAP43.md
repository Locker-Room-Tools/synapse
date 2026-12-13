# Cycle 43 B · Reusing TypeScript export evidence on caller edits

Editing a caller with 107 dependencies repeatedly costs one parse after the
first pass. A fresh process still needs 108 parses. The median for a warm
edit fell from 1.279 to 1.145 seconds in a same-store comparison.

## Scope of reuse

[Reference reconciliation](../../src/synapse/core/indexing/references.py)
checks import resolution, competitors, canonical path and content hash before
consulting a process-local LRU. The key contains the workspace root, indexed
relative path and verified content hash. Each lookup still reads the file.
The cache keeps exported function IDs and class method bindings, including
blocked slots and the parent needed by inherited methods. A parse with no
module evidence can also be reused. It never keeps caller sites, import
tables, file contents or tree-sitter objects. A miss parses outside the lock.

Bound the cache at 256 entries across workspaces. Skip insertion for
sources over 512 KiB. These limits do not bound the Python heap to a fixed
byte count. The first caller edit in each new process populated 107 entries
from 1,832,650 source bytes. A recursive, identity-deduplicated
`sys.getsizeof` walk over containers and dataclass fields gave about
412 KiB. This estimate excludes allocator overhead and path internals.
No new persisted facts or changes to the writer contract.

## Full VS Code checkout

Use the [cycle 42 protocol](MAP42.md) and the same
`copilotAgentSession.ts` with 107 dependencies and one direct importer.
The local copy had 16,734 files and 508,305 symbols. CPython 3.14.4 on
macOS arm64, tree-sitter 0.27.0, tree-sitter-language-pack 1.28.1. A
forced build took 242.3 seconds after copying sources. Time only
`WatchWorker.apply_batch` and count the edit plus imported parses.

Start a fresh process with a clone of the closed database for each block.
A = `5c769bd`, B = cache enabled. Run ABBA. Replace the first `new Error`
with `new TypeError`, append a unique export, remove it and restore the
original file. The first edit includes cold filesystem effects. Across all
four blocks, the serialized repository map and ordered symbols, relations
and import facts of the caller, its importer and its dependency paths
matched for each edit. This comparison checks the affected subset.

| Observations per build | Parses A / B | Median wall s A / B | Median process CPU s A / B |
| --- | ---: | ---: | ---: |
| Two first edits | 108 / 108 | 7.266 / 4.961 | 2.352 / 2.730 |
| Six subsequent edits | 108 / 1 | 1.994 / 1.549 | 1.886 / 1.356 |

Host load varied. To reduce cold I/O bias, repeat in one process on the
same store after a full four-edit warmup. Run ABBA again, clearing the cache
before every A edit and allowing B to reuse entries. Each block contains
the entire sequence. Across eight observations per condition, median wall
time fell 10.5% and median CPU time fell 13.6%.

| Condition | Wall s median (range) | CPU s median |
| --- | ---: | ---: |
| Clear before each edit | 1.279 (1.228–1.953) | 1.213 |
| Reuse | 1.145 (1.022–1.536) | 1.048 |

[Tests](../../tests/core/indexing/test_typescript_calls.py) compare both
writers with forced builds on exported function and inherited method
changes. Pending edits, removals, symlinks and competing paths cannot
revalidate a cached target. Separate tests check workspace isolation and
eviction. Local scripts and results are in the cycle 43 worktree under
`.ai/own.py`, `.ai/paired.py`, `.ai/{old,new}{1,2}.txt` and `.ai/paired.log`.

## Next measurement

A profiled warm export edit took 1.242 seconds. Three full indexed-file
list reads took 120 ms combined. SQLite spent 364 ms in 1,437 execute
calls, 131 ms in four executemany calls and 110 ms leaving a transaction.
These costs overlap the higher-level reads and writes. Measure how much
of the list can be shared inside one write transaction and how many
unchanged relation rows are rewritten. Check clean-build parity on
renames, removals, line shifts and mixed-language updates.
