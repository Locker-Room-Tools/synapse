# Cycle 44 · SQLite work on a full VS Code checkout

On a warm edit of the [cycle 43 caller](MAP43.md), median wall time
fell from 875 to 727 ms. Appending and removing an export left every
relation unchanged and benefited most. A body edit shifted many byte
offsets and still required most of the writes.

## Changes

- [Watch](../../src/synapse/core/watch/worker.py) reads previous hashes
  only for paths being reindexed. Both writers take the current file
  listing after the last removal and upsert, and share it with reference
  reconciliation, map refresh and language metadata. A mixed rename and
  removal test exposed a second listing inside map recomputation. The
  refreshed map now accepts the same snapshot. Incremental workspace
  crawls still need the old file set to discover deletions.
- [Sparse resolution](../../src/synapse/core/indexing/references.py)
  loads buckets for names in edited files in groups of up to 500. It
  retains the exceptional-spelling query and on-demand lookup for
  additional names. Target IDs outside the loaded buckets are checked
  in bulk for TypeScript calls. The eager path is unchanged.
- [Relation writes](WRITES44.md) preserve matching structural rows and
  the common prefix of reference rows. Unchanged rows avoid both index
  maintenance and table writes. No change to schema or persisted evidence.

## Replay

CPython 3.14.4, macOS arm64, tree-sitter 0.27.0 and language pack 1.28.1.
Use all 16,734 source files from the same local VS Code archive as
[cycle 42](MAP42.md). Force a clean build with A (`0da1d5f`), then
clone the closed SQLite store on APFS for each block. Use a new process
per block without an active watcher. Compare ABBA with B at `94e0b63`.
The worker applies one path per transaction.

1. In `src/vs/platform/agentHost/node/copilot/copilotAgentSession.ts`,
   change the first `new Error` to `new TypeError` on the same line.
2. Append a unique exported function.
3. Remove the export.
4. Restore the original bytes.

Use the first sequence per block to warm caches, count operations and
check results. Time two further sequences per block with counters disabled.
Time only `WatchWorker.apply_batch`. Values are medians, with wall ranges
in parentheses. Host load varied and observations overlap.

| Edit | Samples per build | Wall ms A | Wall ms B | Process CPU ms A / B |
| --- | ---: | ---: | ---: | ---: |
| Body and restoration | 8 | 898 (782–1,432) | 857 (711–1,260) | 853 / 799 |
| Export addition and removal | 8 | 860 (800–1,105) | 582 (486–778) | 810 / 550 |
| All four edits | 16 | 875 (782–1,432) | 727 (486–1,260) | 823 / 675 |

This sample shows a 16.9% lower combined median and a 32.4% lower
median for the export edits. The smaller body difference is less clear.
These are warm worker measurements on one file. They do not measure
filesystem notification delays, cold indexing or end-to-end MCP latency.

## Where the statements went

Count Python SQLite connection calls during the export addition.
Separate runs enabled file sharing first, then batched resolution,
then relation retention. The changes to map recomputation do not enter
this edit's isolated map path.

| Variant | execute | Full file listings | Simple name queries | Relation rows deleted / inserted |
| --- | ---: | ---: | ---: | ---: |
| A | 1,437 | 3 | 1,053 | 6,272 / 6,272 |
| Shared listing | 1,436 | 1 | 1,053 | 6,272 / 6,272 |
| Also batch lookups | 170 | 1 | 3 | 6,272 / 6,272 |
| B | 70 | 1 | 3 | 0 / 0 |

All four variants also issued four executemany calls. One execute can
write multiple rows. The body edit still deleted and inserted 5,079
relations per side in B. Its execute count fell from 1,432 to 149.

## Verification and next step

After each of the four instrumented states the serialized map and ordered
symbol, relation and import rows for the caller, direct importer and 107
dependency paths matched across all variants. After the final restoration
in the second B block, compare the **entire** index to the original clean
build. Digests matched on all 508,305 symbols, 2,499,731 relations,
80,453 import facts, 16,734 file records excluding indexing timestamps,
and all index metadata including the stored repository map. Both foreign
key checks passed. The comparison uses stable IDs and excludes physical
rowids, FTS internals and cache sidecars. Capped cross-file samples can
still vary with edit history.

The local harness and logs are under `.ai/` in the cycle 44 worktree
(`prep.py`, `bench.py`, `summarize.py`, `parity.py` and the matching
logs). Next measure symbol replacement and FTS maintenance when declaration
identities survive a body edit. Account for changed locations, handles,
search rankings and the cost of checking for unchanged data.
