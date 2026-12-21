# 0.9 cycle 1 · Git review during a burst of edits

Keep Git review in research. On Linux without reflinks, trying the live
index first reduced median time to the final checkout in all ten
size and edit combinations. Every trial with edits needed a second worker.
Under continuous writes,
all four first captures failed after about 4 MiB each. All four retries
verified after the writer stopped. The fast retry explains the advantage
in this case. A successful copy alone cannot keep a review current.

## Linux without reflinks

Local Docker Desktop, Linux 6.12.54-linuxkit arm64, overlayfs, Python
3.14.11 and SQLite 3.46.1. A direct FICLONE between temporary files on
the test filesystem returned EOPNOTSUPP (95). The worker reported zero
clones. The initial [cycle 58 probe](test_review58.py) verified 1/24 candidates
during sustained writes and 6/6 in quiet controls. That probe times
capture alone.

The paired test below times the first answer for the final checkout.
A tries reuse and falls back to a private rebuild. B rebuilds directly.
Each latency is the median of two trials in milliseconds. First hits
count verified seeds on the first attempt. Retries include early
summaries that became invalid before the last edit.

| MiB | Edits | A ms | B ms | A first hits | A retries | B retries |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 26.2 | Quiet | 872 | 1263 | 2/2 | 0/2 | 0/2 |
| 26.2 | 1,000 ms | 1594 | 2170 | 2/2 | 2/2 | 2/2 |
| 26.2 | 250 ms | 1543 | 2162 | 2/2 | 2/2 | 2/2 |
| 26.2 | 50 ms | 1505 | 2262 | 1/2 | 2/2 | 2/2 |
| 26.2 | Continuous | 1631 | 2382 | 0/2 | 2/2 | 2/2 |
| 78.3 | Quiet | 592 | 2540 | 2/2 | 0/2 | 0/2 |
| 78.3 | 1,000 ms | 1717 | 5181 | 2/2 | 2/2 | 2/2 |
| 78.3 | 250 ms | 2908 | 5698 | 1/2 | 2/2 | 2/2 |
| 78.3 | 50 ms | 2514 | 5317 | 1/2 | 2/2 | 2/2 |
| 78.3 | Continuous | 3331 | 5185 | 0/2 | 2/2 | 2/2 |

Of 36 attempts in A, 29 yielded a private candidate and all 29
verified. First attempts verified in 4/4 quiet, 4/4 one-second,
3/4 quarter-second, 2/4 50 ms and 0/4 continuous trials. Six initial
summaries were superseded and ten requests rejected drift before
returning a summary. All 16 retries verified. In B all 16 active first
requests rejected drift. Results cannot locate a reliable cutoff between
edit rates.

### Resource use and writer delay

Per size and arm, latency percentiles and median CPU use ten trials
across the five conditions. Nearest-rank p95 is the maximum at this
sample size. RSS is the largest worker peak. Staging is cumulative.
Writer-only controls ran once per active condition. Continuous bursts
dominate pooled write counts.

| MiB | Arm | p50 ms | p95 ms | CPU ms | RSS MiB | Staged MiB | Writes | Write p50 ms | p95 ms | Max ms |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 26.2 | A | 1541 | 1642 | 851 | 89.7 | 405.1 | 714 | 2.9 | 4.8 | 23.0 |
| 26.2 | B | 2180 | 2410 | 2038 | 89.7 | 0.0 | 638 | 3.1 | 6.1 | 22.1 |
| 26.2 | Writer | – | – | – | – | – | 358 | 2.8 | 11.5 | 18.5 |
| 78.3 | A | 1746 | 4040 | 1084 | 104.9 | 1132.2 | 712 | 2.9 | 4.7 | 37.8 |
| 78.3 | B | 5226 | 5748 | 5014 | 104.9 | 0.0 | 647 | 3.3 | 4.9 | 9.4 |
| 78.3 | Writer | – | – | – | – | – | 389 | 2.7 | 9.5 | 21.9 |

At 78.3 MiB the longest A write took 37.8 ms during the **one-second**
case. The writer-only maximum for that size was 21.9 ms. Across sizes,
continuous write p95 was 3.9 ms with A, 4.6 ms with B and 3.7 ms
alone. A had only four writes at the one-second interval. Scheduling,
load and time spent idle differ between arms. The measurements do
not establish a bound on writer delay.

The first 26.2 MiB quiet pair overlapped the tail of a discarded pilot.
Both quiet captures in that block were slow (170–174 ms).
A separate repeat of the 26.2 MiB block used the pytest selector
`research/navigation/test_review81.py::test_review_burst[40]`. Quiet
capture took 12–14 ms. Median quiet reply times were 485 ms for A and
1,270 ms for B. Across the four active schedules in table order, the
median pairs in ms were 1,573/2,754, 1,638/2,882, 2,023/3,148 and
2,135/3,043. First hit and retry counts matched the original block.
The tables exclude these 20 additional trials because machine load varied.

## APFS control

On the same arm64 Mac with Python 3.14.4 and SQLite 3.50.4, 120 file
clones succeeded across 36 A attempts. Of those attempts, 33 verified
a seed. All spaced first attempts verified. One of four continuous
first attempts verified. Two early answers were superseded. Both
strategies still needed a retry in every active trial. The native
and virtualized environments differ in more than clone support.

| MiB | Edits | A ms | B ms | A first hits | A retries | B retries |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 26.2 | Quiet | 676 | 1241 | 2/2 | 0/2 | 0/2 |
| 26.2 | 1,000 ms | 1793 | 2506 | 2/2 | 2/2 | 2/2 |
| 26.2 | 250 ms | 1784 | 2477 | 2/2 | 2/2 | 2/2 |
| 26.2 | 50 ms | 1868 | 2561 | 2/2 | 2/2 | 2/2 |
| 26.2 | Continuous | 2185 | 2779 | 0/2 | 2/2 | 2/2 |
| 78.3 | Quiet | 1072 | 2709 | 2/2 | 0/2 | 0/2 |
| 78.3 | 1,000 ms | 2123 | 5491 | 2/2 | 2/2 | 2/2 |
| 78.3 | 250 ms | 2098 | 5563 | 2/2 | 2/2 | 2/2 |
| 78.3 | 50 ms | 2216 | 6017 | 2/2 | 2/2 | 2/2 |
| 78.3 | Continuous | 3286 | 6219 | 1/2 | 2/2 | 2/2 |

| MiB | Arm | p50 ms | p95 ms | CPU ms | RSS MiB | Staged MiB | Writes | Write p50 ms | p95 ms | Max ms |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 26.2 | A | 1799 | 2251 | 1215 | 97.4 | 471.8 | 702 | 2.9 | 5.0 | 25.9 |
| 26.2 | B | 2506 | 2792 | 2362 | 97.7 | 0.0 | 711 | 2.8 | 4.6 | 13.6 |
| 26.2 | Writer | – | – | – | – | – | 395 | 2.6 | 4.5 | 15.0 |
| 78.3 | A | 2135 | 4273 | 1681 | 116.3 | 1409.6 | 610 | 3.5 | 5.0 | 11.3 |
| 78.3 | B | 5623 | 6238 | 5343 | 116.1 | 0.0 | 567 | 3.7 | 5.3 | 18.6 |
| 78.3 | Writer | – | – | – | – | – | 343 | 3.1 | 4.2 | 11.6 |

## Verification

Across the two main series and the repeat, all 50 A trials matched
both clean-build replies byte for byte. All 100 final summaries and
source replies passed the known witness and line checks. All 80 active
trials required one retry. Worker directories were empty after close,
and every host passed the WAL, hash, next-edit and quick checks.

The [first writer test](test_review56.py) switched to WAL while a
private backup was paused. Opening took 11 ms on Linux and 4 ms on
macOS. The deliberately pinned direct-reader control timed out after
10,388 and 10,368 ms respectively. The stopped child was killed and
its directory removed on cancellation. The [growth test](test_review58.py)
bounded a simulated growing WAL, rejected the copy and rebuilt privately.
A second Linux checkpoint probe verified 2/24 during sustained writes and
6/6 in quiet controls. These regression runs were separate from the
timed pairs. The targeted suite passed all 115 tests on each
platform with one AnyIO pytest deprecation warning.

## Decision

Keep the existing capture limit and verification in the offline worker.
There is no measured edit interval here at which switching to an
unconditional rebuild improved median time to the final checkout.
The samples are small, both repositories are generated and both sizes
are under the 128 MiB ordinary-copy limit. The benchmark checks final
answers and revalidation. It cannot certify every transient snapshot,
Windows cleanup, test recall on other projects or the latency of the
shared watch daemon.

For 0.9 cycle 2, compare starting immediately with waiting briefly for
quiet. Use the same retry limit, no knowledge of the last edit and a
deadline for long bursts. Report time from both request and final edit,
including the penalty on quiet requests. Repeat the isolated writer
control and keep cancellation and drift checks.

## Protocol

Use the [0.9 cycle 1 probe](test_review81.py) on the `235d87a` baseline
with the probe added. Its production code matches v0.8.0 (`99a123c`). Use a private checkout and data directory.
On Linux run inside a local container with its own writable layer and
no host bind mounts for the temporary files. Install Git first.

```sh
uv sync --locked --extra dev --extra events
export SYNAPSE_DATA_DIR="$PWD/.ai/session-data"
.venv/bin/synapse grammars install
.venv/bin/python -m pytest -qs research/navigation/test_review*.py \
  research/navigation/test_change_impact.py tests/core/watch/test_shared.py
SYNAPSE_REVIEW81_PAIRS=2 .venv/bin/python -u -m pytest -qs research/navigation/test_review81.py
```

Without the environment variable the test uses a small fixture and a
quiet and a 50 ms case. The full run uses 4,000 and 12,000 padding
functions from [cycle 56](test_review56.py). It stages an intermediate
version of `lib.py`, changes it again on disk and adds a visible untracked
`new.py`. The current checkout is compared with HEAD.

- A starts the existing [worker](review_worker.py) with the live donor.
  SQLite sees only a private candidate. Verification failure forces a
  rebuild. B passes no donor and disables reuse **in the child only**.
  Both arms leave the watcher's seed certification enabled. A pilot that
  disabled it in the parent was discarded.
- Run quiet first, then edits every 1,000, 250 and 50 ms, then back to
  back. Within each condition run AB then BA. Timed edits start after
  one interval. The last edit at one second sets the same final bytes
  in both arms. The continuous loop runs until one second elapses and
  then applies the same final edit. A separate writer-only burst precedes
  each active condition. Alternate PASSIVE and TRUNCATE checkpoints.
- Time from launching the trial to receipt of the first summary valid
  for the **final checkout**. After the burst, revalidate an early answer.
  A rejection during indexing or on revalidation requires a new worker.
  Count one retry including the wait for edits to end. Record latency
  at receipt, excluding later validation and opening the changed lines.
  The harness knows when writes end. An interactive client may not.
- CPU sums worker and reaped child CPU through each first reply across
  attempts. Peak RSS covers the worker only (Linux VmHWM, macOS
  ru_maxrss). Both arms include the test module imports and instrumentation.
  Staging sums logical file lengths before verification, including
  partial copies and retries. APFS clones share storage. These figures
  cannot establish physical I/O. Writer time covers the file write,
  WatchWorker batch and checkpoint, excluding sleep and scheduling lag.
- Require the expected old and new lines, the new file, direct
  `test_f → f` and indirect `test_chain → helper → f` sites. Compare
  both replies from A byte for byte with a fresh private build on the
  same unchanged checkout, including the snapshot identifier. Check
  cleanup after closing each worker, Git status, WAL mode, host
  `quick_check` and the indexed hash. Apply another edit and check
  again. These checks cover known witnesses only. Missing paths
  cannot establish that no other test is affected.
