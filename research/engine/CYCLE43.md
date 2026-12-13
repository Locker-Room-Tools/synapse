# Cycle 43 D · Native resumption across server processes

## Race and scope

The [cycle 42 lock](CYCLE42.md) coordinates threads inside one process.
A second server could observe a fresh last-used marker before the first
server finished waiting for the writer. Independent clients reproduced
this after dropping a real event.

[Navigation](../../src/synapse/core/lifecycle.py) now holds a best-effort
[lock on the existing marker](../../src/synapse/core/workspace.py) across
the marker update and possible wait. Native event clients use nonblocking
flock on POSIX and a one-byte lock on Windows. The OS releases the lock on
close or process exit. Retry contention every 5 ms for up to 300 ms.
This is a separate bound from the writer wait. Unsupported locking,
missing or nonregular markers and timeouts preserve normal readiness.
There is no extra marker or SQLite write. Polling clients bypass this path.
Other workspace roots do not share the lock.

## Four independent clients

Repeat the [missed-notification workload](CYCLE42.md#missed-notification-under-load)
on macOS arm64 with Python 3.14.4. Use a shared native host, six busy
roots and one small project. Start four separate Python interpreters
that import the MCP tools and signal readiness. At second 36 write a
unique new function to the small root and send its name through four
pipes. Each interpreter issues one real `synapse_orient` request.
Suppress the one native notification batch for that file in each run.
Stop the load at second 45, check final markers and verify against clean
builds. Compare `5c769bd` to the new lock.

| Metric | Process-local only | Shared marker lock |
| --- | ---: | ---: |
| Correct first replies | 3/4 | 4/4 |
| Successful replies, ms | 81, 87, 89 | 145, 160, 161, 161 |
| Empty reply, ms | 24 | none |
| SQLite visibility probe, ms | 82 | 132 |
| Ignored writes / source replacements | 9,906 / 996 | 9,414 / 942 |
| Host CPU, one core = 100% | 91.8% | 98.0% |
| Clean rebuild parity | 7/7 | 7/7 |

Each column covers one burst. Variable load and sweep phase make the
times and CPU figures unsuitable for estimating the lock's cost. The
[regression test](../../tests/core/watch/test_idle.py) holds the marker
in a child process until another client encounters contention. A separate
POSIX test advances a synthetic clock past the contention deadline.

## Large unchanged project

Run one dedicated native watcher per build concurrently over 2,000 Python
files with one function each. Discard 150 orientations, measure 1,000,
pause 36 seconds and issue one more request. This project exceeds the
64-file fast check and still waits for the writer.

| Measurement | Cycle 42 | Cycle 43 |
| --- | ---: | ---: |
| Warm p50 / p95, ms | 9.18 / 12.71 | 9.40 / 13.19 |
| Watcher CPU, warm loop plus pause, ms | 221 | 222 |
| First reply after pause, ms | 242 | 189 |

The slight warm increase deserves a quieter repeat. The single idle
sample does not establish a speedup. Windows locking was not exercised
on this host. Local harnesses and logs remain under `.ai/loss/`,
`.ai/{baseline,candidate}.log`, `.ai/warm-large.py` and `.ai/warm-{old,new}`.

## Isolated marker cost

Run `_record_navigation` on a fresh marker without a writer in four
processes sequentially in ABBA order. After 500 warmup calls measure
eight batches of 1,000 per process. Median batch averages were 31.0
and 29.7 microseconds per call without interprocess locking and 73.8
and 72.8 with locking. This includes the extra file metadata check,
opening and closing the descriptor. Local harness is `.ai/lock_cost.py`.

Next vary burst size and root size, and test whether a safely identified
warm interval can skip the extra open. The timeout still permits stale
responses on a heavily loaded host.
