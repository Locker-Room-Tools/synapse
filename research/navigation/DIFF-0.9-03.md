# 0.9 cycle 3 · Wait before launch or only after drift?

**Keep both policies offline.** Waiting only on retry improved median
quiet latency by about 160–195 ms across the four platform and size
combinations. It also took 32 retries instead of 18, used more worker
CPU on both platforms and produced fewer answers valid for the final
checkout. This comparison does not select a shipping policy.

| Platform | Wait before | Final | Superseded | Exhausted | Retries |
| --- | --- | ---: | ---: | ---: | ---: |
| Linux | First launch | 16/24 | 4 | 4 | 8 |
| Linux | Retry | 14/24 | 6 | 4 | 14 |
| APFS | First launch | 20/24 | 2 | 2 | 10 |
| APFS | Retry | 19/24 | 2 | 3 | 18 |

Both arms reached the final checkout on all 16 short, frequent bursts
per arm (50 ms intervals or continuous edits for one second). **All 16**
needed a second worker in the retry-wait arm. None did in the initial-wait
arm. On Linux with 78.3 MiB and continuous edits, moving the wait raised
median delay from the last edit from 835 to 2,717 ms. In three-second
bursts, the initial wait produced 4/8 final answers and waiting on retry
produced 1/8. Worker speed affects whether an attempt spans the final edit.

## Method

The [paired test](test_review82.py) extends [0.9 cycle 2](DIFF82.md#protocol)
on unchanged v0.8.0 production sources at `235d87a`. Only the position
of the quiet check changes. A waits before starting. B starts immediately
and waits only if the first request explicitly rejects checkout drift.
Both observe the same file every 10 ms until 150 ms of quiet or a 1.5 s
cap. They have one retry and a 12 s overall request deadline. Neither
knows the future write schedule. An early answer found stale by the
scorer is superseded and cannot trigger another try.

Use Git, the dev and events extras and installed grammars on POSIX.
Run sequentially on each local filesystem with an isolated data directory.

```sh
export SYNAPSE_DATA_DIR="$PWD/.ai/cycle03-data"
SYNAPSE_REVIEW_090_03_PAIRS=2 .venv/bin/python -u -m pytest -qs research/navigation/test_review82.py
.venv/bin/python -m pytest -qs research/navigation/test_review*.py \
  research/navigation/test_change_impact.py tests/core/watch/test_shared.py
```

The previous `SYNAPSE_REVIEW82_PAIRS` setting still reproduces cycle 2
when the new variable is unset. Read `wait_on` and per-attempt
`launch_ms` in the logs. Each size and schedule runs AB then BA. The
writer-only controls repeat all active schedules separately.

F/S/E counts final, superseded and exhausted trials. Request and edit
columns give median milliseconds to a final summary from the request
and the last file write respectively. A dash means no observation.
There are only two trials per arm per condition, sometimes only one
success. CPU includes the worker and reaped children through each first
reply, excluding parent polling. Staging sums logical bytes across all
attempts, including partial copies and clones. The last three columns
of each resource table cover write, batch and checkpoint duration.

## Linux without reflinks

Local Docker Desktop, Linux 6.12.54-linuxkit arm64, overlayfs, Python
3.14.11 and SQLite 3.46.1. FICLONE returned EOPNOTSUPP and no clones
succeeded. Peak worker RSS was 104.9 MiB in both arms.

| MiB | Edits | A F/S/E | A retries | A request | A edit | B F/S/E | B retries | B request | B edit |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 26.2 | Quiet | 2/0/0 | 0 | 640 | – | 2/0/0 | 0 | 467 | – |
| 26.2 | 1,000 ms | 0/2/0 | 0 | – | – | 0/2/0 | 0 | – | – |
| 26.2 | 250 ms | 0/0/2 | 2 | – | – | 0/2/0 | 0 | – | – |
| 26.2 | 50 ms | 2/0/0 | 0 | 1611 | 608 | 2/0/0 | 2 | 1607 | 604 |
| 26.2 | Continuous | 2/0/0 | 0 | 1592 | 592 | 2/0/0 | 2 | 1851 | 849 |
| 26.2 | 50 ms for 3 s | 1/0/1 | 2 | 3229 | 224 | 0/0/2 | 2 | – | – |
| 78.3 | Quiet | 2/0/0 | 0 | 856 | – | 2/0/0 | 0 | 661 | – |
| 78.3 | 1,000 ms | 0/2/0 | 0 | – | – | 0/2/0 | 0 | – | – |
| 78.3 | 250 ms | 2/0/0 | 2 | 1511 | 508 | 2/0/0 | 2 | 1583 | 580 |
| 78.3 | 50 ms | 2/0/0 | 0 | 1853 | 851 | 2/0/0 | 2 | 1806 | 803 |
| 78.3 | Continuous | 2/0/0 | 0 | 1836 | 835 | 2/0/0 | 2 | 3719 | 2717 |
| 78.3 | 50 ms for 3 s | 1/0/1 | 2 | 4903 | 1897 | 0/0/2 | 2 | – | – |

| Arm | Attempts | Reused | CPU ms | Staged MiB | Writes | p50 ms | p95 ms | Max ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Initial | 32 | 30 | 18809 | 1595.7 | 1622 | 3.2 | 12.2 | 29.4 |
| Retry | 38 | 34 | 24516 | 1844.9 | 1492 | 3.5 | 11.6 | 97.4 |
| Writer only | – | – | – | – | 745 | 3.5 | 13.0 | 30.4 |

## APFS control

Native arm64 macOS, Python 3.14.4 and SQLite 3.50.4. The worker
recorded 113 file clones in A and 146 in B. Peak RSS was 96.8 and
112.2 MiB respectively. The environments differ beyond clone support.

| MiB | Edits | A F/S/E | A retries | A request | A edit | B F/S/E | B retries | B request | B edit |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 26.2 | Quiet | 2/0/0 | 0 | 892 | – | 2/0/0 | 0 | 703 | – |
| 26.2 | 1,000 ms | 0/2/0 | 0 | – | – | 0/2/0 | 0 | – | – |
| 26.2 | 250 ms | 2/0/0 | 2 | 1553 | 548 | 2/0/0 | 2 | 1656 | 652 |
| 26.2 | 50 ms | 2/0/0 | 0 | 2138 | 1134 | 2/0/0 | 2 | 1882 | 878 |
| 26.2 | Continuous | 2/0/0 | 0 | 1921 | 919 | 2/0/0 | 2 | 2261 | 1260 |
| 26.2 | 50 ms for 3 s | 1/0/1 | 2 | 3449 | 444 | 0/0/2 | 2 | – | – |
| 78.3 | Quiet | 2/0/0 | 0 | 1226 | – | 2/0/0 | 0 | 1063 | – |
| 78.3 | 1,000 ms | 2/0/0 | 2 | 2208 | 1204 | 2/0/0 | 2 | 2392 | 1390 |
| 78.3 | 250 ms | 2/0/0 | 2 | 2141 | 1139 | 2/0/0 | 2 | 2237 | 1232 |
| 78.3 | 50 ms | 2/0/0 | 0 | 2472 | 1469 | 2/0/0 | 2 | 2189 | 1184 |
| 78.3 | Continuous | 2/0/0 | 0 | 2288 | 1287 | 2/0/0 | 2 | 3691 | 2677 |
| 78.3 | 50 ms for 3 s | 1/0/1 | 2 | 3868 | 863 | 1/0/1 | 2 | 3791 | 786 |

| Arm | Attempts | Reused | CPU ms | Staged MiB | Writes | p50 ms | p95 ms | Max ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Initial | 34 | 33 | 26110 | 1828.9 | 1736 | 2.8 | 10.3 | 33.3 |
| Retry | 42 | 39 | 33918 | 2247.2 | 1434 | 3.1 | 11.0 | 83.9 |
| Writer only | – | – | – | – | 915 | 2.7 | 11.6 | 31.1 |

## Checks and next decision

All 69 final answers matched clean builds byte for byte, including
the old and new lines and direct and indirect test witnesses. All 14
superseded summaries rejected revalidation. The remaining 13 trials
rejected both requests. No deadline, host integrity, next-edit or worker
cleanup check failed. A simulated drift test cancels the retry wait
after the first worker closes and checks that no replacement launches.
The targeted review, impact and shared watcher suite passed 122 tests
on Linux. The macOS run included the adapter, installation, managed
workflow and update suites, with 513 passes and 16 unsupported adapter
cases skipped. Both reported the existing AnyIO pytest deprecation warning.

The maximum writer delay in B reached 97.4 ms on Linux and 83.9 ms on
APFS. Pooled p95 includes many continuous edits. No causal bound on
writer interference follows from this sample. Retain the initial-wait
control for future comparisons. Before revisiting scheduling, replay
actual edit traces on independent repositories and measure the cost of
an outdated early answer. Windows cleanup and test recall remain open.
The next planned cycle addresses [guidance delivery](../AGENT_GUIDANCE.md).
