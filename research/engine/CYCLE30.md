# Cycle 30 · Watch polling, wake and upgrades

Measured on Apple M4, macOS 27.0.1 arm64, CPython 3.14.4 and the RC2
lockfile. The [watch design](../../docs/architecture.md#polling-and-upgrades)
keeps the existing poll interval, schema, writer contract and MCP surface.

## CPU per unchanged sweep

Median process CPU milliseconds across 12 rotations after one warm-up
on the same source-only snapshots as [cycle 25](CYCLE25.md). The baseline
runs the full `reconcile_workspace` path used by RC2. Both daemon paths
include the new local distribution check. Fresh starts with empty file
hints. Warm reuses them. Both skip the unused summary. The timer excludes
branch probes, status publication, process launch, waiting and verification.

| Snapshot | Files | RC2 path | Fresh | Warm | Warm CPU saved |
| --- | ---: | ---: | ---: | ---: | ---: |
| Synapse · Python | 174 | 22.23 | 17.49 | 11.15 | 49.8% |
| VS Code base · TypeScript | 520 | 47.91 | 44.43 | 23.68 | 50.6% |
| Prometheus client · Go | 166 | 21.70 | 17.94 | 11.26 | 48.1% |
| MediatR · C# | 160 | 24.51 | 19.37 | 13.89 | 43.3% |
| Tokio · Rust | 813 | 78.27 | 72.23 | 41.54 | 46.9% |

Run `python -m research.engine.watch_poll SNAPSHOT [SNAPSHOT ...]` with
local grammars and assertions enabled. The [harness](watch_poll.py)
copies discovered sources into temporary workspaces, prints input digests
and compares graph, map, import facts, FTS samples and SQLite integrity
before and after. All five matched. The percentages describe the sweep
only. A periodic full hash still costs roughly a fresh pass.

## Concurrent wake, edits and cleanup

Started 24 detached watchers in a private store with a one-second poll.
Each workspace contained a Python definition and 16 importing callers.
After warm-up, deleted four callers, moved four, edited eight and added
one untracked file per workspace. Aged each usage marker to exercise
real idle exits. Renamed the definition and retargeted the remaining
callers while asleep. The first orientation in every workspace found
the new definition and rejected the obsolete term. All 24 matched
forced builds in separate stores after the burst and again after wake,
using the same checks as above.

In the final run one isolated wake took 294 ms. The other 23 launched
together took a median 2,388 ms and a maximum 2,414 ms, including process
startup. These are small synthetic projects and a single burst. Profile
interpreter imports and lock waits before changing concurrency limits.

Removed 23 temporary roots with artificially expired usage markers, left
the last watcher live and ran enabled cleanup. Inventory dropped from
24 databases (3,735,552 bytes) to one (155,648 bytes). Host caches were
outside the experiment.

## Version changes and native events

A detached automatic watcher with idle expiry disabled observed a
simulated RC2 to RC3 distribution metadata replacement. It released
its lock, left reconciliation pending and the replacement saw the
offline edit. This test substituted local distribution metadata only.
Older running binaries lack this exit path. Manual watchers retain
their existing lifetime.

A macOS FSEvents probe with file events and 100 ms latency received
100 paths for 300 writes to 100 files, with no drop flags. Linux arm64
in Docker using BusyBox inotifyd on one directory reported all 100
paths. Creating a subdirectory and immediately writing inside it
reported the new directory alone. Neither probe changes production.
Test recursive registration, overflow recovery, rename storms and
Windows ReadDirectoryChangesW before reducing polling frequency.
