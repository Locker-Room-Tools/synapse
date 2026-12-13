# Cycle 44 D · Native workspace checks

## Resolve the marker once

A native request used to resolve the workspace and data root twice,
once to lock `last-used` and again to update it. Both calls normalize
the paths and compute the workspace ID. [Navigation](../../src/synapse/core/lifecycle.py)
now uses [one context manager](../../src/synapse/core/workspace.py)
to resolve the path, lock the file and record use. It reads the age
**after** locking, then holds the lock through the writer wait. Another
client can refresh the timestamp before its wait finishes, so freshness
alone cannot authorize skipping the lock. The
[regression test](../../tests/core/watch/test_idle.py) simulates a
refresh while acquiring the lock and counts path resolutions.

The [cycle 43](CYCLE43.md) deadlines and polling behavior are unchanged.
Unavailable locking or a timeout still permits stale responses.
Windows locking remains untested on this macOS host.

## Cost on a warm workspace

Compare `0da1d5f` (A) with `5ae119d` (B) on Apple M4, Darwin 27 arm64,
Python 3.14.4, tree-sitter 0.27.0, language pack 1.28.1 and watchfiles
1.3.0. Use the same native event configuration for each build.

Run the [isolated marker workload](CYCLE43.md#isolated-marker-cost)
in ABBA order after the load tests finish. Each process warms up for
500 calls, then times eight batches of 1,000. Median batch averages
fell from 77.6 and 78.8 µs per call to 55.4 and 48.7 µs. Averaging
the two medians per build gives a reduction of 26 µs (33%).

Run the clients in ABBA and BAAB order. Each sequence shares an
unchanged 2,000-file Python project and one native writer. Each process issues 150 warmup
orientations and 1,000 measured orientations for `initial`. Hash one
inspection of the first match and the 1,000 measured responses.
All eight digests matched. Process medians ranged from 2.56 to 3.04 ms
for A and 2.40 to 4.49 ms for B.

To reduce the effect of load changes, keep one process per build
and alternate which process goes first in each pair of ten-request
bursts. Discard 30 pairs and measure 200. All ten-response digests
matched. Over 2,000 requests per build, warm p50/p95 were 3.37/4.92 ms
for A and 3.28/4.65 ms for B. Given the variation between runs, only
the isolated marker check supports a speedup claim.

## First use after a missed event

Repeat the [cycle 43 experiment](CYCLE43.md#four-independent-clients)
on B with six busy roots. Drop the native event batch for the new
function at second 36 and query it simultaneously from independent
interpreters. The larger target exceeds the 64-file check.

| Target files before edit | First replies with new symbol | Reply range, ms | SQLite visibility, ms | Ignored writes / source replacements | Clean rebuild parity |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2 | 4/4 | 112–121 | 84 | 10,674 / 1,068 | 7/7 |
| 256 | 8/8 | 86–103 | 82 | 10,710 / 1,074 | 7/7 |

Each row covers one burst. Load varied, so the times do not establish
a scaling trend. Next verify native resumption and contention on Windows.

Local harnesses and logs remain under `.ai/` (`lock_cost.py`,
`clean-scalar.log`, `replay.py`, `reverse.py`, `interleave.py`, `loss/`,
`candidate.log` and `burst.log`).
