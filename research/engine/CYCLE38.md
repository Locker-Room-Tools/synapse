# Cycle 38 · Idle reconciliation and single-file updates

Tests ran on macOS arm64 with Python 3.14.4, local stores and the cycle 37
source-only VS Code copy. The clean baseline contained 16,734 files and
508,305 symbols. `d5abebe` is the reference. Measurements below separate
the event and map branches so the Python extraction change does not
force a database rebuild between trials.

## A · Idle work

A profile of a warm walk showed 20,595 calls to Path.relative_to and
over 140,000 parent lookups. The crawler now produces the POSIX key
and language with the source path, and a sweep reads two SQLite columns
instead of materializing all SourceFile objects. POSIX stamp reuse still
requires an unchanged indexed hash and the same filesystem identity.

Compare `093c33f` with the baseline on the same idle index, in ABBA
order. Each fresh process warmed PollingSweep(600) once, then timed
five unchanged polls, for ten samples per build. All batches were empty.

| Median per sweep | Baseline | Cycle 38 |
| --- | ---: | ---: |
| Process CPU | 507 ms | 289 ms |
| Elapsed | 514 ms | 291 ms |

This saving also applies to ordinary polling. In addition, an automatic
native watcher using the default interval now increases the safety
delay from 5 to 10, 20 and at most 30 seconds after unchanged sweeps.
A changed batch or notification failure resets the delay. The full
hash deadline limits backoff. Explicit interval arguments, non-default
poll intervals, polling-only watchers and manual sessions keep fixed
scheduling. A missed notification during backoff can delay discovery
by up to 30 seconds plus queue and scan time.

A dedicated event daemon ran for 70 seconds after readiness in each
build. psutil sampled process user and system time as percent of one
logical CPU. The baseline completed 11 safety sweeps at 12.57% CPU.
The new daemon completed four at 3.35%. Other benchmark processes
were active, particularly during the baseline. This is one short
comparison. Use the paired sweep timings to isolate the scan change.

After each idle period, toggle the comparison in animatedValue.ts
four times as in [cycle 37](CYCLE37.md) and wait for each indexed
hash. Under backoff we observed a sweep start in 55–91 ms and the
correct hash in 447–650 ms. All four edits arrived before the timer.
The merged [burst replay](event_bursts.py) also matched its clean
index after two checkouts, a rebase and generated changes.

## B · Repository map on the full copy

See [isolated update conditions and repeated subset trials](MAP38.md).
For the full trial, use separate APFS copies of the same workspace and
closed database. Retarget the files table to each copied root. Write
`def trialMarker1a0(): pass` in a new root probe.py, then rename it by
replacing the last digit with 1 and 2. Time WatchWorker.apply_batch with
that single path, outside watcher scheduling and discovery.

| Worker latency | Baseline | 54e54bc |
| --- | ---: | ---: |
| Add one file | 19.417 s | 0.487 s |
| Rename 1 | 6.309 s | 0.107 s |
| Rename 2 | 9.439 s | 0.182 s |

All six serialized map digests matched. A separate development run
checked the stored map against complete recomputation after addition
and the second rename. The first run preceded the final import query
optimization. The full trial ran the baseline first, once per edit.
Cache warmth and system load can affect the sizes of these differences.
No claim extends to files with callers, changed imports, a changed
partition or other cases requiring a full refresh.

## Agent navigation

- [Python package submodules, shadowing and incremental checks](../navigation/IMPORTS38.md)
- [Git review results, evidence groups, holdout and larger patch](../navigation/DIFF38.md)
