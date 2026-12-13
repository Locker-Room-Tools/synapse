# Cycle 47 · Warm metadata reads and dependent files

On the full VS Code index, loading metadata on demand saved a median
40.2 ms of process CPU per paired edit. Most of the cost on the two
smaller projects came from parsing dependent files after a declaration
change. A trial that skipped those parses also exposed a stale Python
call, so both incremental writers now recheck competing class names.

## File metadata

The watcher used to construct a mapping of every file on every edit.
Small batches that can reuse map inputs now share a transaction-local
view. It reads a count, looks up individual paths through the existing
index and caches absent paths as well. If the next distinct lookup
would exceed 1,024 paths or the file count, it loads the full mapping
once. Removals, larger batches and multi-file batches with additions
start with the full mapping. Enumerating keys still visits all paths.
Go checks the directory before reading metadata. Distinct languages
still require a scan in SQLite.

Compare `c505d1f` with `515f4a8` on macOS arm64 with Python 3.14.4.
Use a separate process and APFS clone of the same closed 16,734-file
index for each build. Repeat the [cycle 46 sequence](MAP46.md) in
`src/vs/platform/agentHost/node/copilot/copilotAgentSession.ts`.
Replace the first `new Error` with `new TypeError`, append one export,
remove it and restore the original body. Time `WatchWorker.apply_batch`
after writing the bytes. Discard one sequence, then alternate workers
at each step in AB, BA, BA, AB, BA, AB, AB, BA order. Each cell gives
the two medians in milliseconds. Host load varied between cycles.

| Edits | Pairs | Wall | Process CPU |
| --- | ---: | ---: | ---: |
| Body and restore | 16 | 613.6 → 569.5 | 562.0 → 522.0 |
| Add and remove export | 16 | 515.2 → 508.0 | 472.7 → 432.7 |
| All | 32 | 559.5 → 538.7 | 502.0 → 458.2 |

Wall time improved in 22/32 pairs and CPU in 25/32. The median paired
wall saving was 35.7 ms. The two overall medians fell by 3.7% and 8.7%.

The tradeoff was 596 distinct point queries per edit. Replay those
paths on a warm read-only connection with count and language queries.
Check results for equality. After one warm pair, repeat ABBA six
times. Median wall time for this step fell from 52.51 to 5.52 ms,
CPU from 44.26 to 5.08 ms. Peak Python allocations measured separately
with `tracemalloc` fell from 12,958,530 to 136,848 bytes. These figures
cover the metadata step alone and exclude native SQLite allocations.

Recomputing the map after each edit agreed with the stored map.
Selected graph and import witnesses, dependency checks and four ranked
FTS probes agreed with cycle 46. After restoration, 508,305 symbols,
2,499,731 relations, 80,453 facts, 16,734 files apart from indexing
timestamps and index metadata agreed with the original build.
Foreign keys and FTS integrity passed.

## Dapper and pytest by edit type

Use the [eight-project replay](multi45.py) with the two projects from
[cycle 45](MULTI45.md). Run `6e804b2`, `c505d1f` and `515f4a8` in
independent workers with a fixed hash seed. After a warm sequence,
run each of the six worker permutations once, switching workers at each
edit. Each triple gives median milliseconds for cycles 45, 46 and 47
in that order over six samples each. These comparisons precede the
Python correctness fix. Count additional parses in a separate trace.

| Project | Edit | Wall | CPU | Additional parses on each build |
| --- | --- | ---: | ---: | ---: |
| Dapper | Body | 256.8 / 234.6 / 239.9 | 245.0 / 222.5 / 225.4 | 0 |
| Dapper | Add | 1,163.3 / 1,231.3 / 1,156.9 | 1,104.7 / 1,097.6 / 1,063.7 | 87 |
| Dapper | Remove | 978.1 / 1,009.2 / 1,003.7 | 907.8 / 930.0 / 953.4 | 87 |
| Dapper | Restore | 253.1 / 220.1 / 226.8 | 233.6 / 205.5 / 203.3 | 0 |
| pytest | Body | 61.7 / 57.7 / 58.9 | 58.3 / 54.8 / 55.6 | 0 |
| pytest | Add | 405.0 / 441.7 / 460.9 | 393.0 / 415.6 / 433.7 | 37 |
| pytest | Remove | 466.6 / 449.4 / 440.6 | 435.8 / 419.5 / 411.0 | 37 |
| pytest | Restore | 67.3 / 60.9 / 55.7 | 61.0 / 57.0 / 51.4 | 0 |

Across 24 paired edits per project, cycle 46 used a median 23.1 ms
less CPU on Dapper and 2.5 ms less on pytest than cycle 45. The
metadata change added 3.8 and 0.8 ms respectively. The earlier
slowdown did not recur consistently. Small samples and variation
between edits preclude a general speed claim on these projects.

## Why keep the dependent parses?

For untracked scopes a declaration change can invalidate names from
the entire file. A local trial restricted invalidation to differences
in binding identity, spelling, kind, qualified name and C# method
signature. That eliminated the extra parses and matched all eight
clean states in the two projects. Across four separate warm samples,
median add and remove wall times were 270 and 308 ms on Dapper and
81 and 86 ms on pytest. These exploratory samples were unpaired.

A counterexample rules out that shortcut. Let `source.py` define
`Sink.save` and `client.py` contain `def run(s: Sink): s.save()`.
Adding another `Sink` can weaken the call from `exact` to
`unique-name` without changing the name `save`. The shortcut missed
a competing class in the same file. Adding it in a third file also
left stale evidence on the original writer, since the annotation
has no stored reference site.

Writer 35 looks up surviving Python classes by name and follows
their containment edges using existing indexes. Both incremental
writers recheck callers of those member names. The regression test
compares addition and removal to clean builds. Schema 8 is unchanged.
The writer fingerprint triggers a one-time rebuild on upgrade.

In a separate pytest replay with the same six permutations, compare
`c505d1f`, `e3b5820` and `e00d74c`. The last pair isolates writer 35.
Median paired CPU changed by +1.2 ms overall and +31.2 ms on additions.
A separate warm trace still showed 37 extra parses on addition and
removal and zero on body edits and restoration. The new lookup took
1.18 and 1.33 ms CPU in that trace. The addition timing is noisy and
needs more samples. Other projects may invalidate more callers.

Replaying all 32 multilingual states with writer 35 matched clean builds
and the earlier results apart from the intentional fingerprint change.
Next measure explicit dependencies between receivers and class names.
Require parity on competitors added in the same file and in other files
before reducing the number of callers rechecked.
