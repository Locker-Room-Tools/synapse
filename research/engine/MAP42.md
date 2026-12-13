# Cycle 42 B · Full VS Code TypeScript edits

The complete checkout had no missing-module facts. The [cycle 41
shortcut](MAP41.md) for missing imports had no work here. The earlier
export fingerprint check still avoided 417 caller parses on both export
edits. The next cost to attack is parsing an edited file's own imports.

## Setup

Copy all 16,734 source files from the local [VS Code archive](../context/DI9.md)
using `iter_source_files`. Force an index on `f9cabd8` with the cycle 41
environment. The crawl and copy took 5.5 seconds, the build 258.3 seconds
with 508,305 symbols and zero failed files. Clone the closed SQLite store
on APFS before each block. No live daemon. Time one `WatchWorker.apply_batch`
per edit and count the edited file plus calls to `references.parse_source`.
These are individual measurements under varying host and filesystem load.
The first edit on a clone is especially sensitive to I/O.

Use the [four edits](MAP39.md#worker-replay) on `src/vs/base/common/arrays.ts`.
There were 417 distinct files with a dependency on this path. Compare
the same engine against two controls, keeping the writer and schema fixed.

- Reject reuse when any caller signature starts with `missing:`.
- In a separate block return an empty string from `_prior_signature`,
  disabling reuse across export fingerprint changes.

| Edit | Current wall / CPU s | Reject absence wall s | No prior signature wall s | Parses current / reject absence / no prior |
| --- | ---: | ---: | ---: | ---: |
| Error type | 6.98 / 1.23 | 2.79 | 2.09 | 2 / 2 / 2 |
| Add export | 0.86 / 0.74 | 1.30 | 19.91 | 2 / 2 / 1,195 |
| Remove export | 1.69 / 1.05 | 1.41 | 13.93 | 2 / 2 / 1,195 |
| Restore | 0.99 / 0.89 | 1.00 | 0.58 | 2 / 2 / 2 |

The high counts include 777 imported targets, 417 callers and the edit.
At each step all three runs matched on the serialized repository map and
ordered symbol, relation and import-fact rows for the edited file and
its 417 dependents. After adding the export the current materialized map
also matched a full map recomputation. This checks selected rows against
controls, without claiming full clean-build parity on every edit.

## High fan-out in the other direction

Choose the non-test file under `src/vs` with the most distinct recorded
dependency paths, `platform/agentHost/node/copilot/copilotAgentSession.ts`.
It has one direct importer and 107 dependencies. The same edits took
4.79, 3.33, 1.94 and 2.37 seconds wall time. Every step parsed the file
and 107 imported targets. The two identical intermediate states matched
on the stored map and selected rows.

Next prototype reuse of a target's verified exports across caller edits.
Measure retained bytes and invalidation on content changes, ambiguous
paths, symlinks, deletions and new files. Compare to clean builds before
changing persisted facts. The isolated harnesses and logs remain under
`.ai/` in the cycle 42 worktree.
