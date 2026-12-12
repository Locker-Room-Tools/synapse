# Cycle 31 · Concurrent wake and watcher memory

Compared cycle 30 (`9a8bd63`) with this change on Apple M4, macOS
27.0.1 arm64, CPython 3.14.4, RC2 dependencies and local grammars.
The [startup change](../../docs/architecture.md#concurrent-watcher-startup)
uses the existing workspace handoff lock. Schema, writer contract,
MCP output and watcher process isolation are unchanged.

## Concurrent navigation

Run `python -m research.engine.watch_wake` with assertions enabled in
each checkout. The [harness](watch_wake.py) creates isolated indexes,
synchronizes client threads and times the first orientation with no
running watcher. Every response must find the current function and
omit the old name. The shared workspace has one file. Separate roots
have a definition and 12 importing callers. Edits retarget every caller
before the request. The launch count observes subprocess creation in the
parent. Measurements exclude fixture preparation and shutdown.

Median request wall time in ms for each burst, in baseline, candidate,
candidate, baseline order. Two bursts per version limit precision.

| Clients | Workspaces | Offline edit | Baseline 1 | Candidate 1 | Candidate 2 | Baseline 2 | Launches before → after |
| ---: | ---: | --- | ---: | ---: | ---: | ---: | --- |
| 1 | 1 | yes | 117.4 | 115.6 | 165.9 | 118.3 | 1 → 1 |
| 8 | 1 | yes | 263.4 | 160.7 | 144.7 | 212.4 | 8 → 1 |
| 16 | 1 | yes | 373.0 | 214.3 | 211.6 | 458.7 | 16 → 1 |
| 23 | 23 | no | 584.0 | 567.8 | 493.5 | 538.5 | 23 → 23 |
| 23 | 23 | yes | 735.3 | 670.3 | 592.3 | 734.3 | 23 → 23 |

A separate run synchronized eight independent Python clients on one
root. One launched a watcher, all eight observed the same PID and
returned the updated definition. No reliable single-client speedup
was observed. The parent still checks child status at 50 ms intervals.

## Cost breakdown

In a separate instrumented burst of 23 edited roots, median time from
returning from spawn to the child's start timestamp was 418 and 383 ms
in two candidate runs. From that timestamp to the first sweep took
3 and 4 ms, including lock acquisition. The sweeps took 93 and 114 ms.
These intervals use wall-clock timestamps across processes and include
scheduling delays. Profiling Python imports alone misses that contention.

With one warm workspace, median CPU time across 120 readiness checks
fell from 1.448 and 1.650 ms to 1.092 and 1.329 ms. Orientation took
2.753 and 3.139 ms before, 2.394 and 2.954 ms after. Responses were
stable within each run. Deferring the language pack saved about
1–2 MiB RSS on an unchanged root and shifted the import to the first
edit. The experiment was discarded.

## Shared process experiment

Ran 24 independent 13-file workspaces with a three-second poll. Each
had its own lock, status, database and supervisor. The experimental
process ran one foreground supervisor thread per root with a shared
stop event. Each workspace returned only its own renamed symbol after
a simultaneous edit.

| Layout | RSS at readiness | RSS after edit |
| --- | ---: | ---: |
| 24 detached watchers, sum | 785.8 MiB | 869.2 MiB |
| One process, 24 supervisors | 44.9 MiB | 45.5 MiB |

One run per layout. The shared process already used 39 MiB before
starting its threads. Summed RSS can count shared pages multiple times.
Measure private memory on larger repositories before estimating savings.
A PID currently identifies a stop target. Sharing that PID would make
stopping one workspace affect every sibling. A prototype needs separate
stop requests, independent lock release, stale-client checks and crash
recovery before rollout.

## Native events

A macOS FSEvents stream with file events and 100 ms latency signalled
one normal reconciliation after a burst of deletes, moves, edits,
ignore changes and creation of a nested directory and file. The probe
saw 103 events and converged in 255 ms including a 180 ms quiet period.
There were no events in three idle seconds. Discarding a subsequent
notification left the old symbol visible until a forced content sweep.
Both reconciliations matched clean builds using the cycle 30 checks.

On Linux arm64 in Docker, paused a BusyBox inotifyd consumer with a
16,384-event queue while creating 16,484 files on tmpfs. The consumer
reported an overflow and only 5,462 distinct paths. A directory walk
found all 16,484. Use events as wake hints, force a full check after
overflow and retain periodic checks. Windows notifications and a
long-running event backend remain untested. Production still polls.
