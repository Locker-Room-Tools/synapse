# Cycle 41 · Navigation after missed file events

## Result

Repeat the [cycle 40 loss experiment](CYCLE40.md#deliberately-lost-notification)
for 67 seconds. Keep six writers active. At second 36 add one function in
`marker.py` in the small root and issue one `synapse_orient` for its
unique name on a separate thread. Drop the native batch containing
only that file in the small root. Check the first reply independently
of polling for symbol visibility in SQLite.

| Metric | f8b8f3f | Resume hint |
| --- | ---: | ---: |
| First orient | 17 ms, no match | 318 ms, correct match |
| First successful lookup by the polling probe | 30,858 ms | 326 ms |
| Discarded notification batches | 1 | 1 |
| Other roots, ignored writes | 11,856 | 13,164 |
| Other roots, atomic replacements | 1,188 | 1,320 |
| Final indexes matching clean builds | 7/7 | 7/7 |

The two runs overlapped and competed for host resources. The polling
probe checks once per tick, so it can observe a change after orient.
Both processes exited. The timings are single observations on macOS
with Python 3.14.4, using the cycle 40 engine with and without the
resume changes. The local harness and logs are in the cycle 41
worktree under `.ai/loss/`, `.ai/baseline.log` and `.ai/candidate.log`.

## Cost without edits

Start one dedicated native automatic watcher per build with one Python
file, running both builds concurrently. Discard 150 warmup orientations.
Query the same name 1,000 times, pause 36 seconds and issue one more
orientation. Check the name in each warm result.

| Measurement | Baseline | Resume hint |
| --- | ---: | ---: |
| Warm median | 2.94 ms | 2.95 ms |
| Warm p95 | 4.68 ms | 4.66 ms |
| Watcher CPU, warm loop plus pause | 45 ms | 52 ms |
| First request after pause | 19 ms | 185 ms |

This trades latency after inactivity for a chance to see missed edits
on the first request. The warm difference is too small to interpret.
There is no claim of improvement in the absence of edits.

## Boundaries

The existing last-used marker coalesces writes over up to five seconds
when native events are requested. An automatic event supervisor at the
default interval compares consecutive marker timestamps between bounded
waits. A gap of at least 30 seconds triggers reconciliation. Polling,
manual watching and custom intervals retain their scan schedules.

The navigation caller that refreshes an old marker waits at most 300 ms
for a scan that both started after the request and finished. This is a
wait budget, not an end-to-end deadline. A busy host, manual watcher,
another simultaneous caller or a large workspace can still yield old
data. The normal safety sweep and readiness checks remain in place.
Next measure a verified stale source read as a more selective trigger,
including the cost of requests that would otherwise return fresh data.
