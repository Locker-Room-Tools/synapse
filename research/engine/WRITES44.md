# Cycle 44 · Incremental relation writes

Appending or removing one export from an isolated copy of
`copilotAgentSession.ts` left all 6,272 relations unchanged. Each edit
previously deleted and inserted all 6,272 rows. Keeping these rows reduced
median watch time from 576 to 389 ms in this experiment.

## What changes during reconciliation

The [watch worker](../../src/synapse/core/watch/worker.py) and
[indexer](../../src/synapse/core/indexing/pipeline.py) opt into reuse only
when replacing an existing file ahead of reference reconciliation. Both
steps run in the same write transaction. Direct symbol replacement still
clears old references by default.

The [writer](../../src/synapse/core/index/writes.py) compares the ordered
structural edges with the new declarations. If anything changes, it
rebuilds the whole file's relations so that structural edges still precede
references. Otherwise, it keeps both groups until reference resolution.
The old references can put this file in the set of affected files. Every
edited file is already in that set, even when it now contains zero uses.
The resolver works from updated symbols, imports and parsed sites.

When refreshing references, compare all 15 persisted columns in rowid
order and replace the suffix starting at the first difference. This also
applies to dependents. A shorter sequence deletes stale rows and an append
only inserts new rows. A duplicate ID in the suffix still replaces an
earlier occurrence. This preserves order within a file for bounded reads.
Global rowid order across files depends on edit history. A capped sample
across files can therefore differ from a fresh build. Storage, writer
contract and reference semantics are unchanged.

[Writer tests](../../tests/core/index/test_symbol_index.py) check mutation
counts, duplicate IDs, changed metadata and direct replacement.
[Incremental tests](../../tests/core/watch/test_relation_edits.py) reject
unexpected writes with SQLite triggers, then compare symbols, relations
in per-file order, import facts and the repository map against forced builds
after each edit. They cover both incremental entry points, mixed Python
and TypeScript edits, moved calls, disappearing uses, structural changes,
a rename and a removal.

## Isolated measurement

Copy just `src/vs/platform/agentHost/node/copilot/copilotAgentSession.ts`
from the [cycle 43 checkout](MAP43.md), preserving its relative path.
Use CPython 3.14.4 on macOS arm64. Force an initial build and time only
`WatchWorker.apply_batch`. Replace the first `new Error` with
`new TypeError`, append a unique exported function, remove it and restore
the original bytes. Warm with one full block, then repeat in ABBA order
on one store in one process. A uses the two relation writers from
`0da1d5f`. B uses the new writers. The digest of symbols, relations in
rowid order, import facts and repository map matched across blocks for
each edit. Timings exclude the separate SQLite trigger experiment.

| Edits | Observations per writer | Median wall ms A / B | Median CPU ms A / B | Rows deleted and reinserted per edit A / B |
| --- | ---: | ---: | ---: | ---: |
| Body edit and restore | 4 | 552 / 560 | 536 / 539 | 6,272 / 5,079 |
| Export append and removal | 4 | 576 / 389 | 560 / 380 | 6,272 / 0 |
| All | 8 | 572 / 464 | 557 / 450 | |

The body change shifted byte offsets in most reference IDs. Only 1,120
structural relations and 73 leading references matched. These few samples
show no speedup for that case. The isolated file omits import resolution
against the full checkout and cannot predict whole-workspace latency.
Local scripts and output are in `.ai/{count.py,pair.py,pair.log}` in the
cycle 44 relation worktree. Next, measure the cost of rewriting symbols
and updating their full-text search index on edits with stable declarations.
