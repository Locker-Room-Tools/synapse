# Cycle 37 D · Native events and periodic recovery

The optional `events` extra and `SYNAPSE_WATCH_EVENTS=1` enable native
wakeups. [Setup and fallback](../../docs/installation.md#native-file-events-experimental)
apply to both dedicated and shared watchers. Keep the option off by
default pending cross-platform and sustained-load tests. The supervisor
uses the same discovery, ignore, hash, lock and transaction policies for
every wake. A hint can reduce the time before a sweep starts. It cannot
avoid the cost of the sweep itself.

## Measurements

macOS arm64, CPython 3.14.4, watchfiles 1.3.0, local disposable stores.
The scale trials used the event implementation in `89a5756` with the
cycle 36 Python extractor. The Git replay was repeated on the merged
cycle 37 engine. CPU is the daemon's user plus system time divided by
wall time, in percent of one logical CPU. psutil 7.2.2 sampled the
process externally. Navigation clients were excluded.

### Twenty workspaces

One real shared process per trial, 20 roots, 100 small Python files
per root, five-second polling. After all sessions were ready the client
waited one second, then measured 15.7 s of idle time. ABBA order with
fresh roots. Each edit wave wrote a single marker function per root and
checked for its name through read-only symbol searches in a loop with a
10 ms pause. Reported latencies include the client loop.

| Mode | Idle CPU | RSS MiB | Per-wave median edit visibility, ms | Slowest, ms |
| --- | ---: | ---: | --- | ---: |
| Poll | 1.92% | 26.5 | 3,213 | 3,357 |
| Events | 2.53% | 30.4 | 134, 147, 130, 133 | 231 |
| Events | 3.07% | 29.8 | 192, 223, 217, 204 | 340 |
| Poll | 2.37% | 27.7 | 3,186 | 3,333 |

Mean idle CPU rose from 2.15% to 2.80% of one core (+0.65 percentage
points). Samples are short and the number of sweeps during a fixed
window can vary. There was concurrent benchmark activity on this host.
The initial stream arm also waits for a first batch or timeout (about
150 ms on an idle root). These timings start after readiness.

### VS Code

A source-only copy of the cycle 35 corpus started with 16,734 files
and 508,305 symbols. One dedicated daemon. After a marker trial the
workspace also contained one extra Python probe file. For the body
trial, time three consecutive idle sweeps after readiness. Toggle
`nowMs >= this` and `nowMs <= this` four times in
`src/vs/base/browser/animatedValue.ts`. Write about 150 ms after the
previous result and check status and indexed content hash every 20 ms.

| Mode | Idle CPU | Median time to observed sweep start | Time to indexed hash, ms |
| --- | ---: | ---: | --- |
| Poll | 11.18% | 4,866 ms | 5,577, 5,524, 5,454, 5,504 |
| Events | 10.51% | 81 ms | 764, 711, 689, 719 |

Median visibility fell from 5.51 s to 0.71 s. Scheduling edits just
after a sweep favors events. The sample does not establish an average
for random edit times or a CPU improvement. Both modes spent around
11% of a core at idle on this checkout.

In the earlier marker trial, adding a new Python file with one function
took 20.67 s with events. Three renames took 10.06, 10.22 and 8.63 s.
A polling rename took 15.80 s. These were sequential, unmatched edits,
measured by read-only name searches. Profile reference invalidation,
repository map refresh and filesystem work separately before attributing
the delays. Adding a file bypasses the small existing-file map shortcut.

### Bursts and recovery

Run `python -m research.engine.event_bursts` with the optional extra and
Python grammar. The [fixture](event_bursts.py) starts a dedicated
watcher with a ten-second fallback and 250 files. It checks every
expected file and function after each operation. On the merged engine,
checkout to main took 187 ms, checkout back took 177 ms, rebase took
192 ms and writing 300 files plus 50 deletions took 213 ms. Times include
the Git operation or file writes. After shutdown the 450-file result
matched an independent clean build on inputs, graph, repository map,
import facts and sampled search. Integrity checks passed.

Automated tests simulate a silent notification loss and stream failure,
and check that one shared workspace can use events while another polls.
The timer recovered a silent loss. A stream error requested an immediate
sweep and polling took over. Native queue overflow, sustained generated
file churn, and real Windows and Linux backends remain unmeasured.
