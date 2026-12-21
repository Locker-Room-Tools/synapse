# 0.9 cycle 2 · When to start Git review

A 150 ms quiet period helped during one-second bursts of frequent edits.
It delayed every quiet start and often expired before a spaced edit.
Keep this scheduling experiment offline.

In [0.9 cycle 1](DIFF81.md) the test knew when edits ended and could retry
at that point. This time the worker sees no such signal. A launches
**immediately**. B **waits** for 150 ms without an observed file change,
up to 1.5 s. Both can launch a second worker immediately after a drift
rejection. Neither retries after a successful summary.

In each table, **F/S/E** counts final answers, superseded answers and
exhausted retries. Each cell covers two trials. Request and edit times
are median milliseconds to a final summary from the initial request
and the last file write, respectively. A dash means no such measurement.
Compare success counts first. A low latency may represent just one
successful trial.

Resource tables include unsuccessful attempts. CPU sums worker and
reaped child process time through first replies. It excludes parent
polling. Staged MiB sum logical lengths, including rejected copies
and clones. The last three columns measure writer time per edit.
Continuous edits account for most samples, so these pooled percentiles
do not establish a bound on writer delay.

## Linux without reflinks

Linux 6.12.54-linuxkit arm64 in local Docker Desktop, overlayfs, Python
3.14.11 and SQLite 3.46.1. A direct FICLONE returned EOPNOTSUPP.
The worker recorded zero successful clones.

| Strategy | Final | Superseded | Exhausted | Retries |
| --- | ---: | ---: | ---: | ---: |
| Immediate | 11/24 | 5 | 8 | 15 |
| Wait | 16/24 | 5 | 3 | 8 |

| MiB | Edits | A F/S/E | A retries | A request | A edit | B F/S/E | B retries | B request | B edit |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 26.2 | Quiet | 2/0/0 | 0 | 450 | – | 2/0/0 | 0 | 588 | – |
| 26.2 | 1,000 ms | 0/2/0 | 0 | – | – | 0/2/0 | 0 | – | – |
| 26.2 | 250 ms | 1/1/0 | 1 | 1521 | 516 | 0/1/1 | 2 | – | – |
| 26.2 | 50 ms | 1/0/1 | 2 | 1511 | 505 | 2/0/0 | 0 | 1609 | 607 |
| 26.2 | Continuous | 2/0/0 | 2 | 1542 | 541 | 2/0/0 | 0 | 1563 | 561 |
| 26.2 | 50 ms for 3 s | 0/0/2 | 2 | – | – | 0/0/2 | 2 | – | – |
| 78.3 | Quiet | 2/0/0 | 0 | 605 | – | 2/0/0 | 0 | 769 | – |
| 78.3 | 1,000 ms | 0/2/0 | 0 | – | – | 0/2/0 | 0 | – | – |
| 78.3 | 250 ms | 1/0/1 | 2 | 3375 | 2372 | 2/0/0 | 2 | 1400 | 398 |
| 78.3 | 50 ms | 0/0/2 | 2 | – | – | 2/0/0 | 0 | 1751 | 750 |
| 78.3 | Continuous | 2/0/0 | 2 | 3511 | 2510 | 2/0/0 | 0 | 1798 | 796 |
| 78.3 | 50 ms for 3 s | 0/0/2 | 2 | – | – | 2/0/0 | 2 | 4857 | 1853 |

| Arm | Attempts | Reused | CPU ms | Staged MiB | Writes | p50 ms | p95 ms | Max ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Immediate | 39 | 30 | 28485 | 1782.1 | 1600 | 3.1 | 13.5 | 61.5 |
| Wait | 32 | 29 | 19558 | 1545.4 | 1737 | 2.9 | 13.2 | 31.4 |
| Writer only | – | – | – | – | 848 | 2.9 | 14.2 | 66.0 |

For one-second bursts at 50 ms intervals or continuous writes, waiting
gave 8/8 final answers on the first attempt. Immediate startup gave 5/8
final answers, all on the second attempt. At 78.3 MiB under continuous
writes this reduced median delay after the last edit from 2,510 to
796 ms. At 26.2 MiB the same comparison went from 541 to 561 ms.

The two successful delayed starts in three-second bursts both missed
reuse on the first attempt. Their first rejections came after the last
edit, leaving a quiet retry. The smaller fixture exhausted both tries.
This result depends on build duration and gives no guarantee of progress
during a long burst.

## APFS control

On the same arm64 Mac with Python 3.14.4 and SQLite 3.50.4, the worker
recorded 258 successful file clones. The environments differ in more
than clone support.

| Strategy | Final | Superseded | Exhausted | Retries |
| --- | ---: | ---: | ---: | ---: |
| Immediate | 12/24 | 4 | 8 | 16 |
| Wait | 18/24 | 2 | 4 | 10 |

| MiB | Edits | A F/S/E | A retries | A request | A edit | B F/S/E | B retries | B request | B edit |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 26.2 | Quiet | 2/0/0 | 0 | 732 | – | 2/0/0 | 0 | 929 | – |
| 26.2 | 1,000 ms | 0/2/0 | 0 | – | – | 0/2/0 | 0 | – | – |
| 26.2 | 250 ms | 0/0/2 | 2 | – | – | 2/0/0 | 2 | 1435 | 430 |
| 26.2 | 50 ms | 0/0/2 | 2 | – | – | 2/0/0 | 0 | 1872 | 866 |
| 26.2 | Continuous | 2/0/0 | 2 | 1884 | 882 | 2/0/0 | 0 | 1821 | 819 |
| 26.2 | 50 ms for 3 s | 0/0/2 | 2 | – | – | 0/0/2 | 2 | – | – |
| 78.3 | Quiet | 2/0/0 | 0 | 974 | – | 2/0/0 | 0 | 1132 | – |
| 78.3 | 1,000 ms | 0/2/0 | 0 | – | – | 2/0/0 | 2 | 2082 | 1079 |
| 78.3 | 250 ms | 2/0/0 | 2 | 1946 | 943 | 2/0/0 | 2 | 2040 | 1036 |
| 78.3 | 50 ms | 2/0/0 | 2 | 2331 | 1327 | 2/0/0 | 0 | 2302 | 1298 |
| 78.3 | Continuous | 2/0/0 | 2 | 4815 | 3812 | 2/0/0 | 0 | 2298 | 1297 |
| 78.3 | 50 ms for 3 s | 0/0/2 | 2 | – | – | 0/0/2 | 2 | – | – |

| Arm | Attempts | Reused | CPU ms | Staged MiB | Writes | p50 ms | p95 ms | Max ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Immediate | 40 | 34 | 33742 | 2090.5 | 1731 | 2.9 | 6.3 | 15.9 |
| Wait | 34 | 34 | 23347 | 1829.0 | 1569 | 3.0 | 10.2 | 48.8 |
| Writer only | – | – | – | – | 841 | 2.8 | 12.4 | 186.3 |

The wait arm again produced 8/8 first-attempt final answers during
the short 50 ms and continuous bursts. Immediate startup produced
6/8, all on retry. Both arms exhausted both attempts in every
three-second burst. The 1.5 s cap limited the wait, with actual
launches at 1,501–1,511 ms across both platforms.

Write p95 was higher with waiting on APFS. The largest single delay
(186.3 ms) occurred in the isolated writer control during a three-second
burst. These runs on a shared machine cannot establish causation.
Maximum worker RSS was 117.4 MiB for A and 90.3 MiB for B on macOS,
and 104.9 and 105.0 MiB on Linux.

## Decision and checks

Keep immediate startup in the prototype. Across the two platforms,
waiting reduced retries from 31 to 18 and increased final answers
from 23/48 to 34/48. Quiet median latency increased by 138–197 ms.
The benefit depended on the relationship between burst length and
worker startup time. The 150 ms setting was a single experimental
choice. Only one known edited path was sampled. These generated
fixtures cannot establish an optimal delay, recall on other projects
or behavior on Windows.

All 57 final answers matched clean builds, including changed lines
and both test paths. All 16 superseded summaries rejected revalidation.
The other 23 trials produced two drift rejections. Neither arm reached
the request deadline. No host integrity, next-edit or cleanup check
failed. The targeted suite passed 121 tests on each platform with
one AnyIO pytest deprecation warning. The checks include cancellation
before worker launch, cancellation of a pinned worker, and simulated
clock tests for quiet, timer reset and continuous edits.

For 0.9 cycle 3, move the same bounded wait to the retry after an explicit
checkout change. Compare against waiting before the first launch.
Keep both policies unaware of future edits and measure the cost on
quiet requests separately.

## Protocol

The [0.9 cycle 2 test](test_review82.py) uses the [0.9 cycle 1 fixture and
worker instrumentation](test_review81.py) on the v0.8.0 production code
at `235d87a`. Run from the 0.9 worktree on POSIX with Git and Python
3.12 or later. Keep the fixture, data and temporary files local.

```sh
uv sync --locked --extra dev --extra events
export SYNAPSE_DATA_DIR="$PWD/.ai/cycle82-data"
.venv/bin/synapse grammars install
SYNAPSE_REVIEW82_PAIRS=2 .venv/bin/python -u -m pytest -qs research/navigation/test_review82.py
.venv/bin/python -m pytest -qs research/navigation/test_review*.py \
  research/navigation/test_change_impact.py tests/core/watch/test_shared.py
```

With the variable unset, the test exercises a small quiet checkout, a
one-second burst, a short writer-only control and cancellation. The full
run uses 26.2 and 78.3 MiB donors. Every schedule runs in AB then BA
order. A launches immediately. B samples the modification time of the
one edited file every 10 ms until it observes 150 ms of quiet or reaches
1.5 s. Both arms use the same reuse-capable worker and retry immediately
once on explicit checkout drift. The 12 s deadline includes waiting and
both attempts. A timeout fails the test.

The writer begins at the first scheduled interval, or immediately for
continuous edits. Each schedule lasts one second except for the quiet
control and the three-second burst. No end signal or future edit time
enters either launch or retry decision. The separate scorer waits for
the writer only after the policy returns. This differs from
[0.9 cycle 1](DIFF81.md), which could delay the retry until the last write.

- **Final** means a summary still valid after all edits. Require the
  same bytes on revalidation, open the old and new lines, check the
  direct and indirect test sites and compare both replies byte for
  byte with a clean build for that snapshot.
- **Superseded** means an answer that subsequently returned an explicit
  checkout-change rejection on revalidation. A user could have used
  the earlier snapshot. The scorer cannot request a replacement.
- **Exhausted** means two explicit checkout-change rejections. These
  requests returned no usable summary.
- Time from request includes the wait, worker startup, any failed
  attempt and the retry. Time from edit starts when the last file
  write returns, before watcher reconciliation. Both stop at receipt
  of the final summary and exclude scoring. Only final answers enter
  latency medians. A single success gives one observation.

A separate run replays each active schedule with only the writer.
Write duration includes changing the file, applying the watcher batch
and alternating PASSIVE and TRUNCATE checkpoints. Check WAL mode,
integrity, indexed content, Git status and a subsequent edit after each
trial. Check worker directory cleanup on every exit.
