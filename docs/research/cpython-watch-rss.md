# Resident memory across repeated CPython watcher edits

Across two runs of sixteen edit/revert cycles on full CPython, resident memory rose fastest during the first four cycles. Both processes exceeded the preselected late-cycle slope threshold. After three additional unchanged sweeps, the same processes used 33.7 and 96.3 MiB. The data support distinguishing memory sampled immediately after a changed sweep from idle residency.

| Trial | Before edits | First revert | Cycles 5–8 median | 9–12 median | 13–16 median | Last revert | Third idle sweep | Late slope, MiB/cycle |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 78.4 | 159.5 | 276.0 | 271.2 | 286.2 | 287.4 | 33.7 | +1.24 |
| 2 | 49.8 | 173.7 | 288.0 | 298.2 | 311.5 | 313.6 | 96.3 | +2.24 |

RSS columns use MiB. The late block medians spanned 14.95 and 23.54 MiB. The first run exceeded the slope threshold, and the second exceeded both thresholds. At every revert the index reproduced the cold-built content of 3,594 files, 171,864 symbols and 806,470 relations. Both watchers exited cleanly. [Raw bytes and per-phase observations](cpython-watch-rss.csv)

## Method

The corpus is the full [pinned CPython tree](https://github.com/python/cpython/tree/203e49aa3fbde9afa8521208552a27b971873621). We verified the 5,784 archive files against the Git tree, accounting for 145 checkout line-ending conversions. We built a fresh index in a separate process with the [TypeScript decorator fix](https://github.com/Locker-Room-Tools/synapse/commit/3dd3cd1) and writer contract 11. The machine was a shared macOS arm64 host with Python 3.14.4, tree-sitter 0.26.1 and language pack 1.14.3. The earlier [cold-build RSS experiment](cpython-query-cache-rss.md) measured the indexer itself.

Two foreground CLI watchers ran sequentially against the same indexed workspace. Each used a fresh interpreter, one-second polling and the standard watch implementation. Each process completed three initial idle sweeps, sixteen edit/revert cycles and three final idle sweeps. Every edit atomically appended the same Python function to `Lib/colorsys.py`:

```python
def synapse_watch_rgb_probe():
    return rgb_to_hls(0.1, 0.2, 0.3)
```

Each revert restored the original bytes. An external observer waited until the same PID reported a sweep started after the write, finished with zero pending events and no errors. It sampled current resident bytes via macOS `proc_pidinfo(PROC_PIDTASKINFO)`. The observer checked the indexed file hash and marker declaration after every phase and the marker's invocation relation after each edit. After every revert and at the end of each run, it compared SHA-256 digests of the full file identities, languages and hashes, and every symbol and relation column ordered by row ID, against the cold-built state. Timestamp and absolute workspace-path metadata were excluded. The parity scan ran in the observer process after RSS sampling.

We specified a practical plateau check before reading the trials. Within each PID, use the last twelve post-revert samples. Their three successive four-cycle medians must span at most 16 MiB and the absolute median pairwise slope must be at most 1 MiB per cycle. These thresholds describe the sensitivity of this workload over sixteen cycles.

## Interpretation and limits

A stable post-revert plateau was not established over these sixteen cycles. The drop during unchanged sweeps shows why one sample at the end of a changed sweep can overstate resident memory in the following quiet period. Neither process received an explicit GC or cache-clear request. RSS alone cannot distinguish live Python or native allocations from allocator retention or OS page reclamation.

The two observation windows lasted 241 and 201 seconds from watcher launch to the last idle sample. Each trial touched one low-fan-out module with identical changes. Whole-index parity checks used a separate process and could influence host-level page pressure. The experiment leaves hours-long sessions, edits spread across languages, and higher-fan-out changes open. A follow-up can sample physical footprint and allocation counts alongside RSS over longer runs with an idle-only control.
