# Parallel optimization work

Use [the roadmap](ROADMAP.md) for priorities and [the baseline](benchmarks/BASELINE.md)
for comparisons. The first cycle started from v0.7.0. The
integration branch name is provisional. No publication is scheduled.

| Branch | First assignment | Owned changes |
| --- | --- | --- |
| `perf/engine` | E1 and E2 | Profile inspection and budget enforcement. Keep output stable. Use `research/engine/` for the replay and findings. |
| `perf/context` | C1 | Measure sibling selection, including imports and recovery. Keep the pilot in `research/context/`. |
| `feat/navigation` | N1 | Compare direct line access with continuation windows. Keep the pilot in `research/navigation/`. |
| `integration/0.8.0` | Review and validation | Cross-track replay, shared docs and integration tests. |

## Second cycle

All three cycle 2 branches started at `4db7cc9`. Selected commits were
cherry-picked into `integration/0.8.0`, which also owns the newer-writer
guard, schema descriptions, source-coordinate fixes and known-site replay.

| Branch | Local tip | Work |
| --- | --- | --- |
| `perf/engine-cycle-2` | `de8b23a` | Cold profile and scratch SQLite comparison |
| `perf/context-cycle-2` | `b9de4d4` | Four sibling strategies and import recovery |
| `feat/navigation-cycle-2` | `6956465` | Single-symbol line inspection |

Use the integration checkpoint for subsequent branches. Individual branch
tips lack the integration fixes and the other tracks.

## Third cycle

All tracks started at `56e9c72`. Integration owns inspection focus, the
default compatibility checks and the comparison of index deferral after
batching. Use `checkpoint/optimization-cycle-3` as the next common base.

| Branch | Local tip | Work |
| --- | --- | --- |
| `perf/engine-cycle-3` | `082ce36` | Batched writes and isolated rebuild comparisons |
| `perf/context-cycle-3` | `82f262b` | Import recovery, handle codecs and token estimates |
| `feat/navigation-cycle-3` | `8977e3a` | Python snippets and bounded graph experiments |

## Fourth cycle

The three worktrees started from `checkpoint/optimization-cycle-3` (`61bed23`).
Integration owns bounded path inspection, the snippet MCP entry point,
publication locking and cross-track replay. Use `checkpoint/optimization-cycle-4`
for further comparisons.

| Branch | Local tip | Worktree | Work |
| --- | --- | --- | --- |
| `perf/engine-cycle-4` | `0a43db4` | `synapse-engine` | Bounded SQL shapes, staged index creation and recovery |
| `perf/context-cycle-4` | `ea5420e` | `synapse-context` | Numeric handle replay across sessions |
| `feat/navigation-cycle-4` | `0f1dfb1` | `synapse-navigation` | AST call snippets and hand-labeled recovery |

## Fifth cycle

These worktrees started from `checkpoint/optimization-cycle-4` (`a018c8e`).
The coordinator integrated the commits, measured the two SQL changes,
added the MCP column selector, bidirectional traversal and 64 source-labeled
questions. The branch tips are local. Use `checkpoint/optimization-cycle-5`
for further comparisons.

| Branch | Local tip | Worktree | Work |
| --- | --- | --- | --- |
| `perf/engine-cycle-5` | `80490d2` | `synapse-engine` | Engine comparison, parse and key probes, file-scoped peers |
| `perf/context-cycle-5` | `e537d74` | `synapse-context` | Snippet columns and session-bound selectors |
| `feat/navigation-cycle-5` | `801b8d8` | `synapse-navigation` | Module bindings, reverse search tests and unresolved lookup index |

## Sixth cycle

Started from `checkpoint/optimization-cycle-5` (`83a67ea`). Integration owns
cross-track invalidation, the blind agent trial, direct performance comparison
and verification against forced rebuilds. Local checkpoint
`checkpoint/optimization-cycle-6` includes the following work.

| Branch | Local tip | Worktree | Work |
| --- | --- | --- | --- |
| `perf/engine-cycle-6` | `067d8c7` | `synapse-engine` | Incremental scans, writes and offline integer endpoint replay |
| `perf/context-cycle-6` | `10b14d8` | `synapse-context` | Compiler validation of VS Code DI bindings |
| `feat/navigation-cycle-6` | `fed831a` | `synapse-navigation` | Module functions, named imports and method audit |

## Seventh cycle

Started from `checkpoint/optimization-cycle-6` (`105fa8b`). Integration owns
the expanded compiler audit, deeper parameter shadow fix, MCP schema budget,
blinded trials and final validation. Use `checkpoint/optimization-cycle-7`
for further comparisons.

| Branch | Local tip | Worktree | Work |
| --- | --- | --- | --- |
| `perf/engine-cycle-7` | `61eb33f` | `synapse-engine` | Resolution reads and conditional watch map refresh |
| `perf/context-cycle-7` | `ede6a01` | `synapse-context` | Caller excerpts and 64-question comparison |
| `feat/navigation-cycle-7` | `b1024b4` | `synapse-navigation` | Nested helpers and method labels |

## Eighth cycle

Started from `checkpoint/optimization-cycle-7` (`53ce918`). Integration owns
the DI probe and compiler comparison, blind sessions, integrated engine replay
and final checks. Use `checkpoint/optimization-cycle-8` for the next comparison.

| Branch | Local tip | Worktree | Work |
| --- | --- | --- | --- |
| `perf/engine-cycle-8` | `8a8c4cd` | `synapse-engine` | Incremental symbol buckets and batched map reuse |
| `perf/context-cycle-8` | `76df3da` | `synapse-context` | Six conditional questions and blind scoring key |
| `feat/navigation-cycle-8` | `57390cc` | `synapse-navigation` | Local TypeScript base methods and invocation audit |

## Ninth cycle

Started from `checkpoint/optimization-cycle-8` (`db15689`). Integration owns
the expanded archive and compiler audit, descriptor navigation, watch site
filtering, blind trials and final validation. Use `checkpoint/optimization-cycle-9`
for future comparisons.

| Branch | Local tip | Worktree | Work |
| --- | --- | --- | --- |
| `perf/engine-cycle-9` | `1b9d6bc` | `synapse-engine` | Partial spelling index and referring-file lookup |
| `perf/context-cycle-9` | `56fe51d` | `synapse-context` | Selective caller excerpts and recovery costs |
| `feat/navigation-cycle-9` | `8447dd6` | `synapse-navigation` | Imported TypeScript bases and mutation guards |

## Tenth cycle

Started from `checkpoint/optimization-cycle-9` (`b81ec61`). Integration owns
the FTS rebuild, cold comparison, service refinements, blind trials and
integrated validation. Use `checkpoint/optimization-cycle-10` for comparisons.

| Branch | Local tip | Worktree | Work |
| --- | --- | --- | --- |
| `perf/engine-cycle-10` | `38ea241` | `synapse-engine` | Bridge reuse and declaration replay |
| `perf/context-cycle-10` | `028af26` | `synapse-context` | Alternative paths and blind key |
| `feat/navigation-cycle-10` | `e1869ae` | `synapse-navigation` | Inherited TypeScript methods and import dependencies |

## Eleventh cycle

Started from `checkpoint/optimization-cycle-10` (`0e5a95f`). Integration owns
parser changes, DI lookup, the full-archive comparison, blind sessions
and cross-track validation. Use `checkpoint/optimization-cycle-11` for comparisons.

| Branch | Local tip | Worktree | Work |
| --- | --- | --- | --- |
| `perf/engine-cycle-11` | `b9725e3` | `synapse-engine` | Bridge evidence and cross-file replay |
| `perf/context-cycle-11` | `94e56fe` | `synapse-context` | Explicit intermediates and named token export validation |
| `feat/navigation-cycle-11` | `d6192c6` | `synapse-navigation` | TypeScript base fingerprints and invalidation |

## Worktree setup

Use a separate worktree, virtual environment and absolute `SYNAPSE_DATA_DIR`
per branch. Start commands in the intended worktree. Check `git status -sb`
before editing. In the local setup, source `.ai/env.sh` from the worktree root
to select the environment. To recreate it in a fresh worktree, use the commands
below from that worktree's root. Keep machine-specific artifacts under `.ai/`.

```sh
uv sync --locked --extra dev
mkdir -p .ai
cat > .ai/env.sh <<'ENV'
export SYNAPSE_DATA_DIR="$PWD/.ai/workspaces-data"
export VIRTUAL_ENV="$PWD/.venv"
export PATH="$VIRTUAL_ENV/bin:$PATH"
ENV
. .ai/env.sh
synapse --version
```

Install any missing grammars explicitly. For an MCP client, select the absolute
path to that worktree's `.venv/bin/synapse`, pass `serve --workspace` and the
absolute worktree path, and provide its own absolute `SYNAPSE_DATA_DIR` in the
server environment. Stop the corresponding watcher from the same environment
after a test. Keep shell activation local to one worktree.

Record what changed, how to rerun it, results, limitations and the next decision
in each track's `STATUS.md`. Commit only the files for the track. Hand the commit
ID to the coordinator. Coordinate shared changes to inspection, MCP descriptions,
schema and writer contracts before editing. The coordinator updates the roadmap.
Keep benchmark results from overlapping jobs clearly labeled. Reserve a quiet
run for latency comparisons. Do not mix a semantic change into a speed comparison.

## Cycle 11 verification

On Python 3.12 and 3.14, 2,191 tests passed and 20 skipped per run.
Python 3.14 coverage reached 94.06%. Ruff and strict mypy passed. The
offline wheel matched 228 source, query and documentation files. Stdio
checks covered DI re-exports and a constrained call path with both caller
excerpts. The concurrent rebuild and deferred-index recovery probes passed.
The default profile still exposes two tools.
