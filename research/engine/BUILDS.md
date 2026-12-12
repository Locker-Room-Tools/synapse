# E3/E5/E6 · Fresh SQLite builds · 2026-12-12

The two comparisons use the [cycle 2 snapshots and host](SQL.md#inputs)
with engine baseline `56e9c72`. VS Code here means only `src/vs/base`
(520 files, 14,080 symbols, 70,567 relations). Synapse has 174 files,
3,779 symbols and 14,551 relations. The runs shared the machine with other
work. Two observations per arm show direction and variability. They do
not establish tail latency or whole-repository speedups.

## Protocol

[defer_indexes.py](defer_indexes.py) uses a new process and empty data
directory per arm, and the same temporary source copy within each pair.
Time covers the forced core rebuild through publication, excluding source
copying, process startup and verification. The OS page cache stays warm.
Peak RSS is the process high-water mark immediately after the build.
Each row lists observations in execution order for that arm, in decimal MB
and seconds except for edits in milliseconds. Each comparison ran AB then
BA, with one candidate per comparison.

Both arms then append a function that calls itself to `browser/animatedValue.ts`
or `src/synapse/__init__.py` and incrementally reindex the workspace.
The harness checks for the new declaration and reference. Each edit indexed
one file and added one symbol and one relation. This measures a synchronous
edit path. It excludes watch event delivery.

For each phase the harness compares ordered SHA-256 digests and row counts
for files (excluding indexing time), symbols, relations, Python import facts,
index metadata and SQL schema. It checks index presence, SQLite integrity,
foreign keys and FTS consistency with the content table. The scratch path
belongs to the file data so compare digests within a pair. Do not compare
database bytes for equality across different page layouts.

## Deferring nine indexes

A maintains all indexes during writes. B defers four symbol and five
relation lookup indexes until just before repository-map refresh, including
the cost of creating them in the transaction. Both retain the file-key
indexes used by deletes, unique handle enforcement, FTS and Python import
indexes. Both use the baseline relation writer.

| Corpus / arm | Fresh s | Peak RSS MB | DB bytes | Edit ms |
| --- | ---: | ---: | ---: | ---: |
| VS Code A | 4.866, 5.278 | 98.6, 93.1 | 57,384,960 | 185, 188 |
| VS Code B | 3.030, 3.751 | 103.3, 96.9 | 55,844,864 | 186, 242 |
| Synapse A | 2.036, 2.047 | 68.2, 68.0 | 18,186,240 | 976, 950 |
| Synapse B | 1.572, 1.561 | 70.4, 70.5 | 17,756,160 | 1,010, 972 |

All checks passed. Creating the indexes took 118 and 144 ms on VS Code
and 25 ms twice on Synapse. The smaller database came with higher peak
memory in both pairs. Keep deferral offline until a comparison measures
its additional value with batched writes and exercises failed publication
and concurrent readers.

## Parse reuse probe

A separate local probe ran two consecutive forced rebuilds in each process.
The second build rereads unchanged sources. The cache arm wrapped
`parse_source` in `functools.cache` in both `pipeline` and `references`
before the first build. Arguments include the absolute path, language,
source bytes and workspace root. All second-pass lookups hit (520 and
174). Ordered symbols and relations matched the control on both passes
and SQLite integrity checks passed.

| Corpus / arm | First s | Second s | Peak RSS after second MB |
| --- | ---: | ---: | ---: |
| VS Code control | 4.999 | 5.135 | 95.1 |
| VS Code cache | 5.163 | 4.337 | 107.2 |
| Synapse control | 2.230 | 2.081 | 63.4 |
| Synapse cache | 2.203 | 1.472 | 66.5 |

This is one ideal reuse case per corpus with the original writer, observed
once in control-then-cache order. The cache retains source and parsed
objects without a bound. It cannot reuse another worktree's absolute paths.
Ordinary unchanged indexing already skips unchanged files. Keep this probe
offline. A useful follow-up would measure bounded reuse on dependent-file
reparsing after edits, including invalidation for parser, query and grammar
changes.

## Batched relation writes

A uses one-row `executemany` SQL on the prepared relation rows. The
harness omits the original writer's redundant list copy. B runs the
[writer](../../src/synapse/core/index/writes.py) from `00bc64d`. It
groups up to 64 rows per `INSERT OR REPLACE` in the same transaction,
reducing the batch size when the live connection limits SQL parameters.
Both maintain every index from the start. In the separate probe, grouping
by 64 within each relation write required 1,785 statements for 70,567 VS
Code rows and 450 for 14,551 Synapse rows.

| Corpus / arm | Fresh s | Peak RSS MB | DB bytes | Edit ms |
| --- | ---: | ---: | ---: | ---: |
| VS Code A | 5.039, 5.944 | 100.0, 93.3 | 57,384,960 | 279, 202 |
| VS Code B | 3.856, 3.811 | 104.8, 105.3 | 57,384,960 | 209, 199 |
| Synapse A | 2.414, 2.296 | 68.6, 68.7 | 18,186,240 | 1,169, 985 |
| Synapse B | 1.862, 1.544 | 72.9, 72.8 | 18,186,240 | 1,138, 850 |

All checks passed. Fresh wall time summed across both runs dropped by
30% on VS Code and 28% on Synapse. Peak RSS increased by 4–12 MB.
The edit samples cover only one synthetic change per corpus. Advance
batching for integration review and repeat with a memory budget on a
larger graph. The experiments have different controls and both reduce
write cost, so their savings cannot be added.

## Integration repeat

Another AB / BA pair on the same host used integrated writer `3c0c498`.
The repeat again passed cold and edited logical parity. Results varied
under shared load, including one slower batched Synapse run.

| Corpus | Additional A times (s) | Additional B times (s) | Median A → B across all four observations (s) |
| --- | ---: | ---: | ---: |
| VS Code base | 7.084, 5.585 | 2.762, 4.385 | 5.764 → 3.833 |
| Synapse | 2.018, 2.112 | 3.464, 1.695 | 2.204 → 1.778 |

The median reductions were 33.5% and 19.3% respectively. Summed times
fell 37.4% and 3.1%. Keep batching and revisit statement cache memory on
larger workspaces. Treat these small samples as diagnostics.

The independent `--after-bulk` comparison keeps batching in both arms
and defers secondary indexes in B alone. All cold and edited parity
checks passed. The two samples disagree on the Synapse build gain and
show variable edit costs. Keep deferral offline pending a larger corpus,
failure recovery and watch tests.

| Corpus / arm | Fresh s | Peak RSS MB | Edit ms |
| --- | ---: | ---: | ---: |
| VS Code A | 2.921, 4.973 | 107.8, 102.1 | 156, 389 |
| VS Code B | 2.567, 2.338 | 103.4, 107.6 | 207, 298 |
| Synapse A | 1.535, 1.841 | 72.8, 73.0 | 653, 766 |
| Synapse B | 1.389, 1.910 | 74.5, 74.5 | 732, 1,086 |

## Reproduce

Use the [worktree setup](../COORDINATION.md#worktree-setup) and the two
archive commands in [SQL.md](SQL.md#reproduce). Use the runtime with
batched writes installed. The harness emulates the original SQL in A
and for the deferral experiment. Run in a normal Python interpreter with
assertions enabled and FTS5 available.

```sh
export SYNAPSE_NO_IGNORE_BOOTSTRAP=1
for mode in '' --bulk --after-bulk
do
  for order in '' --reverse
  do
    for root in .ai/vscode-pin/src/vs/base .ai/pinned-synapse
    do
      .venv/bin/python research/engine/defer_indexes.py "$root" $mode $order
    done
  done
done
```

## Cycle 4 · Bounded relation inserts

Keep the seven statement sizes in `b5b0146`. The control reproduces the
`61bed23` writer, which can generate a different SQL string for every
batch length from 1 through 64. The new writer consumes the largest
power of two allowed by the remaining rows and the connection's variable
limit, up to 64. A tail of 63 rows now takes six statements. The table
measures the cost of the whole build, including those extra calls.

The [protocol](#protocol) and [host and inputs](SQL.md#inputs) are unchanged.
The larger workspace combines just the pinned `base` and `editor` directories
under a shared root (1,447 files, 45,087 symbols, 192,639 relations). Its
edit targets `base/browser/animatedValue.ts`. The order column shows execution
order. Values within each cell are always **control → candidate**.

| Corpus | Order | Fresh s | Peak RSS MB | Edit ms |
| --- | --- | ---: | ---: | ---: |
| VS Code base | AB | 2.886 → 2.797 | 104.9 → 103.8 | 200 → 158 |
| VS Code base | BA | 2.621 → 2.733 | 108.2 → 101.0 | 153 → 156 |
| Synapse | AB | 1.598 → 1.567 | 73.1 → 69.0 | 683 → 698 |
| Synapse | BA | 1.546 → 1.523 | 72.8 → 69.0 | 675 → 648 |
| VS Code base + editor | AB | 9.417 → 8.826 | 193.2 → 188.9 | 1,506 → 1,440 |
| VS Code base + editor | BA | 9.845 → 9.008 | 193.6 → 189.7 | 1,615 → 1,467 |

All six pairs passed cold and edited logical parity and had identical
database sizes within each pair. The peak RSS reduction ranged from 1.1
to 7.3 MB using unrounded observations. This measures the whole process.
It does not isolate SQLite cache allocations. One base rebuild took
112 ms longer, and edit times moved in both directions.

### Secondary indexes with the bounded writer

In a separate comparison on base + editor, A builds every index from the
start and B defers the same nine indexes as in [cycle 3](#deferring-nine-indexes).
Both use the new writer. Both pairs passed cold and edited logical parity.
Deferred creation took 388 and 382 ms, included in the fresh times. The
fresh database shrank from 212,598,784 to 207,003,648 bytes.

| Order | Fresh s | Peak RSS MB | Edit ms |
| --- | ---: | ---: | ---: |
| AB | 10.076 → 7.036 | 187.9 → 189.8 | 1,608 → 1,442 |
| BA | 9.521 → 7.385 | 186.7 → 185.6 | 1,521 → 1,472 |

[Recovery checks](check_deferred.py) on a disposable Python workspace
failed the second index creation with an invalid column. The first build
left no published database. Repeating with a previous index preserved
its logical snapshot. Injecting an OS error at replacement also kept
the old index. Each failure cleaned up temporary database files. On
retry, a read-only transaction opened at replacement kept the old view
through the POSIX rename. A new connection saw the edit. Reverting the
edit via `WatchWorker.apply_batch` restored the original snapshot, and
a normal forced rebuild of the edited file matched the deferred result.

The initial probe covered a single overlapping reader and one synchronous
worker batch. The production candidate below supersedes that experiment.

### Production candidate for isolated forced rebuilds

The implementation in `e22b0c5` defers the nine lookup indexes only for
forced builds on a new temporary file. It executes each DDL statement
in the write transaction before computing the repository map. In-place
initialization and incremental updates still use the full schema. The
constructor checks the empty file before opening it. The schema initializer
also checks the version and catalog before migration.

The repeat uses `--after-bulk` with the bounded writer throughout. Arm A
forces normal eager initialization and verifies all nine indexes are
present before map refresh. Arm B checks that all nine are absent before
timing production index creation. The writer-only comparisons still use
eager initialization in both arms. Values below are **eager → deferred**.

| Corpus | Order | Fresh s | Peak RSS MB | Edit ms |
| --- | --- | ---: | ---: | ---: |
| VS Code base | AB | 2.744 → 2.409 | 103.9 → 104.2 | 158 → 175 |
| VS Code base | BA | 2.822 → 2.327 | 100.7 → 103.9 | 181 → 159 |
| Synapse | AB | 1.643 → 1.538 | 69.0 → 70.9 | 677 → 700 |
| Synapse | BA | 1.595 → 1.433 | 68.9 → 71.0 | 711 → 690 |
| VS Code base + editor | AB | 9.100 → 7.137 | 187.4 → 190.6 | 1,451 → 1,428 |
| VS Code base + editor | BA | 9.542 → 7.334 | 189.7 → 186.5 | 1,585 → 1,415 |

All six pairs passed cold and edited logical parity. On base + editor
the summed build times fell 22.4%. Peak RSS rose in five pairs and
fell in one. Each change was within 3.3 MB. A separate comparison of
the 31 ordered SQL catalog entries and user version 7 from `11fd3d0`
matched after reopening the existing schema, eager initialization and
deferred creation. The production candidate passed the same recovery
checks as the experiment. Keep deferral limited to isolated forced builds.

### Concurrent publication and recovery

A live watcher and two concurrent readers reproduced a busy journal mode
switch even with eager indexes. After the publication fix, run
`python -m research.engine.concurrent_rebuild` with local grammars. On POSIX
the watcher restarted after each of three forced replacements. Both readers
saw complete catalogs across 432 snapshots of the 120-symbol fixture.
This run does not cover Windows file replacement.

In a separate disposable workspace, a child exited abruptly after the
first deferred index creation and, in a second run, after the staging
checkpoint before replacement. In both cases the published index remained
readable and the next rebuild succeeded. Abrupt termination can leave
temporary database and journal files behind. Test safe cleanup separately
with a concurrent builder before adopting automatic removal.

### Reproduce cycle 4

Prepare the two pinned inputs above. Create a fresh directory for the
combined corpus. Run from the engine worktree with its environment active
and Python assertions enabled.

```sh
export SYNAPSE_NO_IGNORE_BOOTSTRAP=1
combined=$(mktemp -d .ai/vs-combined-XXXXXX)
git -C "$VSCODE_REPO" archive 3677fc95d0132b38fd8e8b64b8946d4709499eca src/vs/base src/vs/editor | tar -xf - -C "$combined"
for order in '' --reverse
do
  for root in .ai/vscode-pin/src/vs/base .ai/pinned-synapse "$combined/src/vs"
  do
    python research/engine/defer_indexes.py "$root" --bounded $order
  done
done
for order in '' --reverse
do
  for root in "$combined/src/vs" .ai/vscode-pin/src/vs/base .ai/pinned-synapse
  do
    python research/engine/defer_indexes.py "$root" --after-bulk $order
  done
done
python -m research.engine.check_deferred
```
