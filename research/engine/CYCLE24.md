# Cycle 24 · Verified worktree snapshots

The implementation in `a77cfef` can seed a missing linked worktree index
from the main checkout. Existing databases and explicit forced rebuilds
bypass reuse. See [operating the feature](../../docs/installation.md#reusing-a-worktree-index)
and [publication and validation](../../docs/architecture.md#git-worktree-snapshots).

## Paired runs

Elapsed milliseconds, four cold/seeded pairs per row. The reduction
compares medians. A win means a lower elapsed time in that pair.

| Snapshot | Files | Branch | Cold | Seeded | Reduction | Wins |
| --- | ---: | --- | ---: | ---: | ---: | ---: |
| Synapse · Python | 174 | Same | 1197.5 | 60.3 | 95.0% | 4/4 |
| Synapse · Python | 174 | Edited | 1271.7 | 419.6 | 67.0% | 4/4 |
| Prometheus client · Go | 166 | Same | 618.0 | 60.6 | 90.2% | 4/4 |
| Prometheus client · Go | 166 | Edited | 647.4 | 561.7 | 13.2% | 4/4 |
| Tokio · Rust | 813 | Same | 3666.8 | 269.8 | 92.6% | 4/4 |
| Tokio · Rust | 813 | Edited | 4201.2 | 3466.1 | 17.5% | 3/4 |
| MediatR · C# | 160 | Same | 3652.8 | 261.8 | 92.8% | 4/4 |
| MediatR · C# | 160 | Edited | 2526.3 | 2268.3 | 10.2% | 3/4 |
| VS Code base · TypeScript | 520 | Same | 27649.2 | 1871.0 | 93.2% | 4/4 |
| VS Code base · TypeScript | 520 | Edited | 17668.7 | 9511.7 | 46.2% | 2/4 |

Across 80 target builds, all ten project and branch combinations had
exactly one set of verified digests. Seeding won 20 of 20 identical pairs
and 16 of 20 edited pairs. A source change can invalidate many references,
so a small diff does not guarantee a large speedup.

Timing covers the call to `index_workspace` including eligibility checks,
backup, checksum, reconciliation, publication and target metadata. The
donor was already built. Git setup, provisioning an isolated copy of that
closed donor cache per trial, subsequent verification and watcher startup
are outside the timer. Each checkout still needs a full database on disk.
The shared host had variable load. One edited Tokio pair took 4.73 s cold
and 5.91 s seeded. The TypeScript trials overlapped other builds and part
of the test suite. Only half the edited TypeScript pairs improved. Repeat
on a quiet host before extrapolating these timings.

The [cycle 23 method](CYCLE23.md#what-the-comparison-covers) alternates
AB, BA, BA, AB. Each edited branch moves a file with many incoming links
and extends another. Every seeded run must skip all unchanged files and
match forced indexing on inputs, graph, repository map, Python import
facts, and sampled ranked full-text results. Verification also checks SQLite
integrity, foreign keys, full-text consistency and workspace identity.

## Failure cases and limits

- An injected deletion of relations, including a committed WAL-only edit,
  no longer passes validation with an otherwise current fingerprint. Tests
  also cover malformed metadata, broken Git links, a changed grammar or
  extraction fingerprint, linked storage, a failed backup and a failed
  publication. Failure to copy or verify triggers clean indexing. Failure to
  publish leaves no usable partial target.
- Six concurrent navigation processes opened three linked checkouts of a
  disposable Git repository with 101 Python files while the main watcher
  was active. The test rejected any parse in the clients. All six found the
  expected symbol, all four databases matched and four distinct watchers
  remained ready. Each watcher was stopped after verification.
- In a divergence probe, appending one newline to every indexed file made
  unconditional reuse slower. Two runs each took 1.57–1.62 s on Synapse
  and 1.02–1.26 s on Prometheus. The preflight now rejects those copies.
  Two follow-up runs took 1.15–1.18 s and 0.53–0.60 s respectively.
  The first 16 eligible files are a cheap heuristic. Changes elsewhere can
  still make incremental work slower. Every accepted copy gets a full scan.
- A modified main database loses eligibility until a successful fresh build.
  This favors rejecting a useful donor over inheriting an incomplete graph.
  The checksum establishes equality with a completed build. It cannot
  detect extraction bugs shared by both builds or authenticate a local
  attacker who can rewrite the database and checksum together.

## Watcher startup under load

With the benchmark and unrelated builds running, two Python 3.14 tests hit
the five-second deadline for launching a watcher. An import profile of the
old child entry point spent 4.75 seconds importing the CLI, including
3.72 seconds in the doctor dependency tree. Detached children now run the
watch package directly, keeping the same deadline and supervisor.

Four interleaved pairs of fresh processes ran `python -m synapse watch start
--help` and `python -P -m synapse.core.watch --help` on the same host. This
isolates process initialization from parsing and reconciliation. Median
elapsed time fell from 2.108 to 0.403 seconds, and median child CPU time
from 1.198 to 0.289 seconds. The 40 watcher and multiprocess tests passed
on rerun. These figures do not include the initial filesystem sweep.

## Reproduce

Use Python 3.14.4, SQLite 3.50.4, Git, installed grammars and regular-file
snapshots. The first four inputs use the [cycle 17 panel](CYCLE17.md).
Use the VS Code `src/vs/base` snapshot for the TypeScript input. The
harness creates disposable Git repositories and keeps no user indexes.

```sh
python -m pytest -q tests/core/indexing/test_worktrees.py
SYNAPSE_NO_IGNORE_BOOTSTRAP=1 python -m research.engine.worktree_seed --production \
  "$SYNAPSE_ROOT" "$PROMETHEUS_ROOT" "$TOKIO_ROOT" "$MEDIATR_ROOT" "$VSCODE_BASE" \
  > cycle24.jsonl
```
