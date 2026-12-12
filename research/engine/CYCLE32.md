# Cycle 32 · One process for multiple workspace watchers

The [prototype](shared_watch.py) runs in a private child of one
controller. CLI and MCP still launch one detached watcher per workspace.
No change to the index format, writer contract or installation is required.

## Ownership and recovery

The controller passes commands over an inherited multiprocessing pipe.
It accepts direct children of a disposable `trees` directory and uses
the adjacent `data` directory for the private store. Each active root
has its own supervisor thread, stop event, opaque session token, watch
lock, journal, status and SQLite database. Repeated starts join a live
session. A stop must match both the root and token. An expired token
cannot stop a replacement, including a replacement in the same process.

The supervisor accepts an optional semaphore shared across roots. It
covers maintenance, startup journal recovery, polling and branch
reconciliation. A queued watcher checks for cancellation every 200 ms.
An active sweep finishes before releasing its slot. Sleeping watchers
hold no slots. The limit covers watcher work only. Explicit cold builds
and the number of supervisor threads are outside it.

After a child crash the controller starts a new process on the next
start request. Each requested root reclaims its stale lock and completes
startup reconciliation before reporting readiness. Other roots stay
inactive. During a simulated package replacement, automatic watchers
released their locks even with idle expiry disabled. The old controller
rejected new starts until restart.

Run the deterministic checks with local Python grammars installed.

```sh
python -m pytest -q tests/core/watch/test_work_slots.py research/engine/test_shared_watch.py
```

These cover bounded scans, cancellation while queued, permit release
on error, independent stop and expiry, offline edits, stale commands,
failure isolation, upgrade and crash recovery. A broken source link
failed one supervisor while a sibling continued indexing.

### Interrupted write probe

In three disposable roots with one Python definition each, started
three watchers with two slots. Created 600 importing callers in each
of two roots. Waited for an unfinished journal intent and a refused
zero-timeout SQLite `BEGIN IMMEDIATE` on the first database. Killed
only the private child and joined it. Both busy roots had unfinished
intents. Renamed the definition in one and deleted a caller in the
other while offline. Reopened each through the controller, checked
journal recovery, stopped all watchers and compared each result with
a forced rebuild. All three matched on [the verification checks](worktree_seed.py)
for inputs, graph, repository map, Python imports and sampled FTS results.
SQLite quick check, foreign keys and FTS integrity passed.

## Private memory

Apple M4, macOS 27 arm64, CPython 3.14.4, cycle 31 baseline `660390e`.
Each watcher process sampled its own unique set size (USS) with psutil
7.2.2 in a temporary measurement environment. The sampler ran in both
layouts. The parent and multiprocessing resource tracker are excluded.
These are watcher measurements. They omit shared pages, system cache
and client memory. The sampler is not a Synapse dependency.

The large set contained 18,702 source files and 564,120 symbols in six
independent indexes. The local VS Code snapshot contained 16,734 files
and 508,305 symbols. The other roots were the CPython subset (655),
Tokio (813), Prometheus Go client (166), MediatR (160) and Synapse
(174). The smaller set substituted the VS Code base and editor subset
(1,447 files) for the full snapshot.

| Set and stage | Separate processes, MiB | Shared, two slots, MiB | Reduction |
| --- | ---: | ---: | ---: |
| Large, ready | 170.14 | 60.64 | 64.4% |
| Large, after edits | 200.67 | 77.24 | 61.5% |
| Smaller, ready | 138.54 | 27.78 | 80.0% |
| Smaller, after edits | 182.20 | 54.23 | 70.2% |

Medians across four runs per layout for the large set and two for the
smaller one. Reused prebuilt indexes and fresh processes. After all
roots became ready, toggled trailing whitespace on the first source
file by path in each root and waited for each stored content hash to
match. Sampled 400 ms after readiness and again 400 ms after convergence.
The first large comparison alternated separate, shared, shared, separate
with 250 ms samples. The second used the sequence below with 100 ms
samples. Large post-edit USS ranged from 181.62 to 207.80 MiB for
separate processes and 64.28 to 80.22 MiB for two slots.

## Sweep concurrency

Elapsed seconds per run for all six large roots. The second interval
includes the two-second polling cadence. Run order was separate, two,
one, six, six, one, two, separate. The first run included cold startup
costs. Two samples per row do not establish an optimal default.

| Layout | Start to ready | Edits to matching hashes |
| --- | --- | --- |
| Separate | 3.331 / 1.187 | 2.480 / 2.388 |
| One slot | 1.258 / 1.218 | 2.694 / 2.622 |
| Two slots | 1.176 / 1.165 | 2.264 / 2.269 |
| Six slots | 3.476 / 2.858 | 2.672 / 2.277 |

## Remaining release gates

Keep this experiment in a disposable store. A legacy client can send
SIGTERM to a PID and stop every sibling. The private pipe only supports
one controller. Before enabling shared operation, test separate MCP
clients, authenticated local control, launcher election and coexistence
with older installations. Establish safe handling for a client that
disconnects mid-command and for the final idle workspace. The prototype
keeps the host alive until the controller closes it. A native crash still
interrupts every sibling. Measure long sessions, large semantic edits,
thread growth, queue fairness and private memory on Linux and Windows.
