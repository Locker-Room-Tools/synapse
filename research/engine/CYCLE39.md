# Cycle 39 · Watcher under continuous writes

The [90-minute shared polling run](CYCLE35.md#longer-run) completed.
The tests here cover shorter native event workloads on macOS, Python
3.14.4. They exercise different mechanisms and builds.

## Generation race

A dedicated event watcher with a two-second safety poll indexed 400
stable Python files. In an untracked directory, create 30 `pN.py` files
with one function each, unlink all 30 and sleep 3 ms. Repeat for 30 s
with no Git repository. Finally add one permanent marker. Check that
its symbol appears and the index contains 401 files.

On `6304047` the watcher stopped after 18 rounds (0.14 s) when
`generated/p2.py` disappeared. With the fix it completed 3,980 rounds
and converged by 30.08 s. The sweep now treats a vanished file as
missing even if enumeration saw it. The [regression test](../../tests/core/watch/test_watch_core.py)
forces the race with and without file stamps. A missing root still
propagates to the supervisor. Permission and other I/O errors propagate.

## Shared host

Run [event_noise.py](event_noise.py) with the events extra, Python
grammar and psutil. It sets up a temporary store and a shared host with
four roots. For a comparison run, put the baseline source directory
first on PYTHONPATH and run the same script. The default phase lasts
30 seconds.

```sh
python -m research.engine.event_noise
python -m research.engine.event_noise --seconds 60
```

Three roots each have 600 files and repeated writes under ignored
`output/` directories. Phase two also atomically replaces a real source
every tenth tick in each root. The fourth root receives a new symbol
about once a second. Poll for visibility every tick (20 ms sleep plus
loop work). CPU measures the host alone as a percentage of one logical
CPU. Sweep counts are changes observed in completion timestamps across
the three busy roots. Multiple completions can coalesce between samples.

| 30 s per phase | Ignored writes | Sweeps observed | CPU | Small root median / worst ms |
| --- | ---: | ---: | ---: | ---: |
| Baseline, ignored | 3,666 | 607 | 21.56% | 74.7 / 100.1 |
| Filter, ignored | 3,654 | 6 | 3.76% | 72.8 / 98.1 |
| Baseline, mixed | 3,675 | 571 | 36.00% | 72.8 / 98.9 |
| Filter, mixed | 3,552 | 358 | 36.96% | 77.4 / 336.5 |

The comparison isolates event filtering before integrating the graph
and map changes. All 30 markers appeared in each phase. Ignored writes
became substantially cheaper. Mixed writes show no clear CPU gain and
one longer wait. A single run cannot isolate the cause.

Repeating on the integrated build for 60 seconds per phase gave 59
visible markers in each. With 6,693 ignored writes, the three roots
completed nine observed scans, CPU was 3.05%, and median / worst waits
were 83.4 / 111.6 ms. With 6,669 ignored writes plus real edits, the
counts were 681 scans, 20.46% CPU and 79.2 / 117.7 ms. Multiple changes
landed between runs, including the map shortcut. The event filter alone
cannot account for the difference between mixed runs.

After each two-phase run all four indexes matched independent clean
builds on inputs, graph, repository map, Python facts and sampled search
results. SQLite and FTS integrity checks passed. The [loss test](../../tests/core/watch/test_watch_backend.py)
withholds the source event, delivers only ignored hints and simulates
a busy scan slot on the first attempt. The periodic sweep still finds
the replacement. A stream failure triggers an immediate sweep and
a switch to polling.

Next run a longer native session with more simultaneous writers and
record latency percentiles and settled memory over time. The short
samples here cannot establish long-term memory behavior or tail bounds.
