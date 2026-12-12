# Cycle 25 · Worktree reuse after incremental edits

The implementation in `84fa022` records enough evidence to update the
checksum after watch batches and incremental indexing. The linked checkout
still owns its database and daemon. See [validation and publication](../../docs/architecture.md#git-worktree-snapshots)
and [operational limits](../../docs/installation.md#reusing-a-worktree-index).

## First use with matching files

After ten edits in the main checkout, the linked checkout received the
same final contents. Each row gives median process CPU milliseconds for
two forced builds and two fresh copies in forced, copy, copy, forced order.
All ten copies skipped every source file. Each matched the corresponding
forced builds and the edited main checkout on all comparison digests.

| Snapshot | Files | Forced | Verified copy | CPU saved |
| --- | ---: | ---: | ---: | ---: |
| Synapse · Python | 174 | 3742.8 | 412.5 | 89.0% |
| Prometheus client · Go | 166 | 1704.9 | 481.3 | 71.8% |
| Tokio · Rust | 813 | 5744.7 | 1375.4 | 76.1% |
| MediatR · C# | 160 | 1287.7 | 335.4 | 74.0% |
| VS Code base · TypeScript | 520 | 6076.2 | 1340.3 | 77.9% |

Timing covers the full call to `index_workspace`. Git setup, provisioning
a private cache, checking results and starting a watcher are outside it.
The host ran concurrent workloads. These CPU measurements cannot be
compared directly to [cycle 24](CYCLE24.md) elapsed times for clean donors.

## Cost in the main checkout

The first column measures the initial logical checksum alone during one
full build. The next two columns measure median CPU milliseconds per
`WatchWorker.apply_batch` call with worktree reuse disabled and enabled.
Each pair used separate databases and alternated order for ten edits.
The workload alternated one and two extra newlines in the median-sized
indexed file. It excludes process startup and file discovery.

| Snapshot | Initial checksum | Reuse disabled | Reuse enabled | Difference | Files hashed per batch | Preparation |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Synapse | 112.1 | 32.6 | 36.7 | +4.16 | 1 | 3.75 |
| Prometheus client | 106.8 | 47.8 | 51.8 | +4.02 | 1 | 3.84 |
| Tokio | 286.1 | 78.6 | 87.1 | +8.44 | 1 | 3.12 |
| MediatR | 100.1 | 58.9 | 66.8 | +7.90 | 1 | 3.20 |
| VS Code base | 393.8 | 1096.5 | 1143.0 | +46.51 | 1 | 4.48 |

Differences are computed before rounding. These paired medians include
parsing and reconciliation. The harness also times checksum preparation
alone so scheduling noise in those stages does not obscure its cost.

### Avoiding unnecessary hashing

In the first implementation, editing `browser/ui/list/rangeMap.ts`
caused a checksum update for all 41 files visited by reference resolution.
A separate five-edit probe measured a median of 137.31 ms inside
`prepare_seed_stamp`. Using the existing relation comparison and
checking TypeScript import facts reduced the set to one file and the
median to 5.71 ms. This measures only the preparation step. Resolution
still visits all 41 files. Renaming an exported function in the regression
test still includes its caller in the checksum when the binding changes.

## Divergent target

After the same ten edits, the target moved a file with many incoming
references and added a declaration to a second file. Each copy skipped
all but two source files. Reconciliation can still revisit many callers.
One copy and one subsequent forced rebuild per project produced the
following CPU milliseconds. Treat these single pairs as diagnostic.

| Snapshot | Forced | Copy and reconcile | CPU saved |
| --- | ---: | ---: | ---: |
| Synapse | 3400.9 | 1328.0 | 61.0% |
| Prometheus client | 1636.4 | 1759.6 | −7.5% |
| Tokio | 5853.0 | 4978.5 | 14.9% |
| MediatR | 1558.1 | 2117.4 | −35.9% |
| VS Code base | 5715.5 | 6325.0 | −10.7% |

Before adding a threshold for choosing a clean build, measure how well
the number of affected callers predicts reconciliation cost across more
edits. The current early sample only checks for overlapping file content.

## Correctness

All 30 target builds passed the [cycle 23 comparison](CYCLE23.md#what-the-comparison-covers)
of inputs, graph, repository map, import facts, sampled ranked searches,
workspace identity, SQLite consistency, foreign keys and FTS integrity.

- Tests cover changed dependencies, removal, rollback, failed checksum
  publication, legacy checksums and previously damaged rows. Damage in
  committed WAL pages caused a clean build. Uncommitted changes remained
  invisible. The incremental copy regenerated a deliberately emptied FTS index.
- A separate live run used 101 Python files, a detached main watcher and
  six concurrent clients across three linked worktrees. After a watch edit,
  the four distinct watchers became ready, no target parsed files, and
  graph digests matched.
- Only a clean build can establish the baseline. A missed checksum update
  can cost a future cache hit. The checks assume a trusted local cache.

## Reproduce

Use the [cycle 24 inputs](CYCLE24.md#reproduce) with Python 3.14.4,
SQLite 3.50.4, Git and installed grammars. The harness creates disposable
repositories and caches. Times in the JSON lines are seconds.

```sh
python -m pytest -q tests/core/indexing/test_worktrees.py tests/core/indexing/test_incremental_seed.py
python -m research.engine.incremental_seed \
  "$SYNAPSE_ROOT" "$PROMETHEUS_ROOT" "$TOKIO_ROOT" "$MEDIATR_ROOT" "$VSCODE_BASE" \
  > cycle25.jsonl
```
