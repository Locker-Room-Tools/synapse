# Cycle 40 B · TypeScript callers after an unrelated export edit

Adding or removing an unused function in VS Code's `arrays.ts` took 175
parses on `87df9f0`. One parsed the edit, 86 revisited callers and 88
loaded import targets during reconciliation. No reference named the new
function. The whole module fingerprint changed for every caller with
complete proofs.

## Reusing calls

Both incremental writers first queue every file with a reference to a
changed declaration name. This includes unresolved calls. The TypeScript
resolver looks up a function export by the same name recorded in the
reference row. Aliased imports and forwarding exports gain no new proof.

For the remaining callers, try reconstructing the previous module
fingerprint by replacing just those names in the new exports with the old
top-level function IDs. Reuse requires an exact match to the stored
SHA-256 digest, including the path, every other function and all class
bindings. A wrong guess about which functions were public fails this
check. An unchanged fingerprint still works as before.

Check every dependency, competing path and unchanged source hash before
updating the caller's fingerprints in the same transaction. Include the
caller in the worktree checksum update. Keep the existing fallback for
missing proofs or any failed check. The schema, writer contract and
resolution rules stay unchanged.

## Replay

Repeat the [cycle 39 worker replay](MAP39.md#worker-replay) on
`src/vs/base/common/arrays.ts` with the same VS Code subset, Apple M4,
CPython 3.14.4, tree-sitter 0.27.0 and tree-sitter-language-pack 1.28.1.
The initial index held 1,447 files and 45,087 symbols. Use one process
per block in ABBA order, three four-edit sequences per block and a shared
warm index with no daemon. A is `87df9f0` and B includes this change.
Time only `WatchWorker.apply_batch` for one path. Count the edited file
plus calls to `references.parse_source`, separated by calling function.

| Edit | Parses A → B | Median wall ms A → B | Median process CPU ms A → B |
| --- | ---: | ---: | ---: |
| Change error type | 76 → 76 | 609 → 663 | 587 → 583 |
| Add export | 175 → 76 | 1,351 → 662 | 1,261 → 628 |
| Remove export | 175 → 76 | 1,495 → 825 | 1,293 → 685 |
| Restore error type | 76 → 76 | 776 → 659 | 690 → 618 |

Outside the timer, all 48 stored maps matched full recomputation.
For the first sequence of each block, compare each state to the
corresponding forced build with
[`worktree_seed.verify`](worktree_seed.py). All 16 checks matched on
indexed inputs, ordered symbol and relation rows, the map, import facts
and sampled ranked searches. SQLite quick checks, foreign keys and FTS
integrity passed. A final four-edit replay after a small refactor also
matched the forced builds and parse counts.

Six samples per cell on a busy host give no reliable tail estimate.
The change saved 65 caller parses and 34 target parses on both export
edits. The remaining 21 callers had no complete set of module signatures.
Their 54 target loads also occur on body edits. Next profile those missing
proofs and the cost of loading unchanged targets. These timings exclude
event discovery and scheduling and still exceed the 100–300 ms goal.
