# Cycle 34 · Shared watcher contention, lifetime and migration

The [cycle 33 host](CYCLE33.md) remains opt-in. The change in this cycle
lets a workspace waiting for its first scan borrow a single extra permit.
The index format, writer contract and MCP responses are unchanged.

## Navigation under load

Run `python research/engine/watch_queue.py` with the Python grammar
installed. The [probe](watch_queue.py) creates four disposable roots with
160 Python files each. It renames one function per file and rewrites 20
callers of each function, then waits for all four supervisors to report
unfinished sweeps. This includes queued supervisors. It wakes a stopped
one-file root with an offline change and verifies the new name, then
checks every large root for the expected number of new names and absence
of the previous generation. Restarting the watchers together for each
trial prevents drift in their two-second polling schedules.

Six trials per build and platform, using cycle 33 commit `c743484` as
the baseline. Times are medians from the start of the wake request.
The second measure includes checking and stopping the small watcher and
waiting for the four background sweeps to finish.

| Platform | Wake before | Wake after | All before | All after |
| --- | ---: | ---: | ---: | ---: |
| macOS arm64 | 2,030 ms | 182 ms | 2,089 ms | 1,971 ms |
| Linux arm64, Docker | 1,801 ms | 181 ms | 1,857 ms | 1,812 ms |

Both used Python 3.14 on the same Mac. The Linux container used an
unprivileged user, read-only source mounts and disabled networking.
The macOS runs overlapped the lifetime probe. A separate Linux run
under variable host load gave 2,515 to 181 ms for wake and 2,581 to
2,917 ms for all work. The table uses sequential Linux runs without
the competing indexing experiment. The consistent gain is latency
for a small wake. Background throughput remains workload dependent.

Two regular permits remain available for polling. Both startup recovery
and the first sweep try a regular permit for 50 ms before trying the
one shared reserve. A stable successful sweep ends eligibility.
The [concurrency tests](../../tests/core/watch/test_work_slots.py)
exercise cancellation, permit release and the return to normal polling.
Three large scans can now overlap briefly, increasing peak memory.
There is no strict ordering guarantee for multiple simultaneous wakes.

## Process lifetime

Two separate macOS probes sampled the watcher's own private memory
(USS), thread count and open descriptors every 500 ms with psutil
7.2.2. The sampling thread and its log descriptor are included.

- The original cycle 33 host ran the six smaller snapshots from cycle
  33 in one process. Every round replaced a declaration in one probe
  file per root, using TypeScript, Python, Rust, Go and C#. Every other
  round stopped and restarted one rotating workspace before verification.
  All 220 rounds completed in 248 seconds with 1,320 checked changes
  and 110 restarts. Queries found the new symbol and rejected the old
  one. Median USS for seconds 10–60, 60–120, 120–180 and 180–240
  was 38.55, 41.12, 37.06 and 40.66 MiB. The sampled peak was 50.95
  MiB. With five watchers stopped, the median dropped to 24.77 MiB.
- With the new permit policy, one workspace kept the host alive while
  five clients each started, verified and stopped a one-file workspace
  200 times. All 1,000 session IDs were distinct on the original PID.
  After each 100 stops the process returned to three threads and seven
  descriptors. At these checkpoints USS ranged from 22.19 to 26.33 MiB
  and ended at 22.64 MiB.

These runs did not show continuing resource growth. They cover minutes
of activity and rapid session turnover. They cannot exclude slow leaks
during all-day use.

## Can one index serve both generations?

The installed 0.8.0rc2 CLI indexed a disposable copy of the VS Code
subset with one extra TypeScript declaration. With all clients closed
and both watch locks absent, a same-filesystem directory rename into
the shared store preserved the inode of the 228,974,592-byte database.
The new watcher picked up an offline rename, dropped the old declaration
and passed SQLite quick_check. Rename plus first reconciliation took
777 ms in a single trial.

Two checks rule out a transparent default switch today.

1. Giving RC2 a view of that same directory in the isolated test exposed
   the shared PID through its read-only watch status. Its stop operation
   sends SIGTERM to that PID. The probe did not send the signal.
2. With the directories isolated again, running RC2 index created another
   228,974,592-byte database for the same checkout.

Keep separate stores and avoid automatic moves. Absence of lock files in
a controlled experiment cannot prevent a concurrent legacy launch or
protect open SQLite readers. A future transition needs a coordinated
handoff or retirement of PID-only clients. Next measure simultaneous
large wakeups, including peak USS, before changing concurrency again.
