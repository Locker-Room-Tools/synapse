# Cycle 41 B · TypeScript calls with missing imports

## Why 76 parses remained

On `f8b8f3f`, 65 of the 86 callers of VS Code's `arrays.ts` had a complete
set of module fingerprints. Each of the remaining 21 imported one to three
targets outside the [cycle 40 fixture](MAP40.md). Of 12 distinct missing
targets, ten were under `src/vs/platform`. The others were `amdX.ts` and
`nls.ts`. Ten callers needed `nls.ts` alone or alongside another missing
target. One missing import discarded all the caller's fingerprints.
Reconciliation parsed the edit, those 21 callers and 54 import targets.

For callers with at least one valid fingerprint, the writer can now complete
the set with a `missing:<path>` entry in `ts:module`. It keeps the original
`dep:path` dependency. Both recording and reuse require absence from the
index and a failed lookup with `FileNotFoundError` for the target and
each competing suffix. A pending file, dangling symlink or other lookup
error blocks reuse. The existing source hash checks and binding comparisons
still apply. Missing targets cannot supply call evidence. At the original
fixture state, the only import fact changes were 663 additional
`ts:module` rows for 134 files, including 183 absence markers.

## Worker replay

Use the [cycle 39 edits](MAP39.md#worker-replay) on `arrays.ts` with
`src/vs/{base,editor}` from the [pinned archive](../context/DI9.md).
Apple M4, CPython 3.14.4, tree-sitter 0.27.0, tree-sitter-language-pack
1.28.1. The original index held 1,447 files and 45,087 symbols. Compare
A at `f8b8f3f` with B including the new markers, in ABBA order. Use
separate warm indexes and one process per block with three four-edit
sequences. Time only `WatchWorker.apply_batch` for the edited path,
without a daemon. Count the edited file plus calls to
`references.parse_source` grouped by calling function.

| Edit | Parses A → B | Median wall ms A → B | Median CPU ms A → B |
| --- | ---: | ---: | ---: |
| Change error type | 76 → 2 | 808 → 204 | 732 → 171 |
| Add export | 76 → 2 | 706 → 186 | 628 → 170 |
| Remove export | 76 → 2 | 784 → 180 | 733 → 163 |
| Restore error type | 76 → 2 | 836 → 170 | 767 → 146 |

Only `arrays.ts` and its own import `arraysFind.ts` needed parsing.
Outside the timer, all 48 stored maps matched full recomputation.
For each block's first sequence, [verify](worktree_seed.py) matched
the corresponding forced build on inputs, ordered graph, map, import
facts and sampled ranked searches. SQLite quick checks, foreign keys
and FTS integrity passed. Across revisions the three forced states
matched on everything except import facts. After tightening the guard
to reject a stored absence whenever the target is indexed, one more
B block passed the same checks and retained two parses per edit.

Add `src/vs/nls.ts` and repeat one block per revision, A first.
Fourteen callers still lacked other targets. Parses fell from 59 to 2.
Across all 12 edits per revision, median wall time went from 1,381 to
200 ms and CPU from 877 to 174 ms. First sequences matched A's forced
builds on graph, map, inputs and sampled searches. All maps matched
recomputation.

Concurrent workloads varied substantially. The slowest B batch in the
main replay took 502 ms. Six samples per cell cannot establish tail
latency or end-to-end freshness. These gains depend on missing imports.
Next measure complete checkouts and edits to a module with many imports
of its own, where the edited file still has to load its targets.
