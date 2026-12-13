# Cycle 40 · Shared native watcher under sustained writes

## Method

The [load driver](event_noise.py) runs one native event host with seven
temporary workspaces on macOS and Python 3.14.4. Six roots contain 600
Python files each. On every tick write a file under ignored `output/`
in each root. Every tenth tick also replace a source file atomically.
A seventh root with two files receives one new marker about once per
second. Time from before the write to a successful indexed lookup,
including the tick interval (20 ms sleep plus driver work). No new
marker is sent while a lookup is outstanding.

Reproduce from the cycle 39 engine with the cycle 40 driver, Python
grammar, psutil and the events extra. The driver creates a fresh local
store and requests shared native watching. It fails on fallback to
polling, host replacement, starvation or divergence from clean builds.

```sh
SYNAPSE_WATCH_IDLE_HOURS=1 python -m research.engine.event_noise \
  --writers 6 --mixed-only --seconds 480
```

CPU is process user plus system time divided by wall time, as a percentage
of one logical CPU. Sweeps count changes observed in completion timestamps
and can undercount coalesced scans. Latency percentiles use nearest ranks.
Parallel compiler probes, test runs and a second load test competed for
host resources. The workload differs from [cycle 39](CYCLE39.md).

On macOS this run also used the [cycle 35](CYCLE35.md#longer-run) local
meter. It samples psutil memory_full_info from inside the watcher every
half second because this host denies external USS reads. The meter adds
one thread and a log descriptor. The driver alone reports RSS.

## Deliberately lost notification

In a separate 70-second run, use the same six writers and a silent
seventh workspace. Let the safety timer back off through the 5, 10 and
20 second waits. At second 36 write one marker. In the temporary host
only, instrument `backend._needs_sweep` to return false for nonempty
batches containing only the seventh workspace's `marker.py`. Record
each discarded batch, allow a 40-second lookup timeout, and leave all
other hints and timers intact.

Exactly one notification batch was discarded. The marker became visible
29.24 seconds later. The six other workspaces received 14,052 ignored
writes and 1,410 source replacements. All seven indexes matched clean
builds. This exercise verifies eventual recovery under pressure. A silent
miss can still leave navigation stale for nearly the entire 30-second
backoff plus scheduling and scan time. Next test a targeted freshness
check on an active request after a long idle period.

## Eight-minute run

| Measurement | Result |
| --- | ---: |
| Ignored writes / source replacements | 103,992 / 10,404 |
| Observed writer sweeps | 10,335 |
| Host CPU | 77.37% of one logical CPU |
| Interactive markers found | 473 / 473 |
| Median / p95 | 106.9 / 270.8 ms |
| p99 / maximum | 647.9 / 848.3 ms |
| Over 300 ms | 21 / 473 |

The driver stopped all seven sessions. Each final index matched a
separate forced build on inputs, graph, repository map, Python facts
and sampled ranked searches. SQLite quick checks, foreign keys and FTS
integrity passed. The driver checks the final state of the six writers
and each interactive marker. It does not check every intermediate value
of a rapidly overwritten file.

The meter collected 967 samples from one PID including startup and
teardown. Minute medians for USS were 43.41, 43.83, 42.70, 43.03, 40.52,
42.05, 41.63 and 42.95 MiB from sampler start. Peak USS was 46.27 MiB.
After five seconds without writes, with all sessions still open, RSS
was 51.27 MiB with 17 threads and 13 descriptors. The host exited.
No sustained private memory growth appeared during this run. Eight
minutes cannot exclude slower growth. Raw logs remain local under
`.ai/` in the cycle 40 worktree (`soak.log`, `samples.tsv`,
`recovery.log` and `drops.log`).
