# Cycle 28 · Returning to a branch under watch

One checkout retains one active index. The watch supervisor now uses
[bounded branch snapshots](../../docs/architecture.md#branch-snapshots-in-a-running-watcher)
for selected transitions. The schema, writer contract and MCP surface
are unchanged. [Cycle 27](CYCLE27.md) measured an offline prototype with
an empty destination. This run includes publication over an existing
index, the admission scan, checksum work and a second file check.

## Replay

The five source snapshots from cycle 27 were copied into private Git
repositories. B moves the file ranked first by incoming links and adds a
declaration to the second. Start on A, visit B and return to A, then
alternate three more times. On the sixth switch, return to A with a staged
edit, another edit in the same file and an untracked copy of that file.
An ordinary watcher and a snapshot-enabled watcher use separate stores
against the same working directory. Both paths run under the checkout
writer lock. The replay calls the sweep functions directly.

Each timing pair gives ordinary / snapshot process CPU milliseconds.
The warm column is the mean of switches three through five. The last
column counts the two retained copies in decimal MB.

| Project | First A → B | First B → A | Warm | Dirty return | MB |
| --- | ---: | ---: | ---: | ---: | ---: |
| Synapse, Python | 1185 / 1381 | 1091 / 637 | 1123 / 204 | 1088 / 302 | 38.2 |
| Prometheus client, Go | 1537 / 1682 | 1490 / 662 | 1479 / 165 | 1484 / 277 | 41.9 |
| MediatR, C# | 1878 / 1973 | 1808 / 623 | 1769 / 162 | 1774 / 579 | 47.9 |
| Tokio, Rust | 4179 / 4458 | 3748 / 1893 | 4235 / 568 | 3943 / 838 | 117.5 |
| VS Code base, TypeScript | 5922 / 5137 | 5946 / 2016 | 6088 / 453 | 6076 / 2747 | 123.7 |

- The first switch paid for a capture without a restore. Four projects
  spent 5.0–16.6% more CPU. Treat the apparent improvement on VS Code
  as noise until replicated.
- The first **round trip**, including both captures, saved 11.4–39.7%.
  Warm switches saved 81.8–92.6%. Dirty returns saved 54.8–81.3%.
- All 25 returns used a snapshot. All 30 pairs matched a clean build for
  file inputs, symbols, relations, map, Python import facts and sampled
  ranked FTS results. Each verification included workspace identity,
  SQLite quick checks, foreign keys and FTS integrity.

These are deliberately high-impact moves. Results do not predict typical
savings across random checkouts. One run per project on a shared macOS
host, with projects running concurrently. Ordinary reconciliation ran
first. Process CPU excludes Git subprocess CPU, checkout, initial indexing,
verification and polling delay. Elapsed times include local tree lookups.
The storage figures exclude active indexes, private staging and journals.
The initial measurements preceded the reader contention fix below.

## Concurrent clients

A detached watcher in a real linked worktree switched four times while
three SQLite readers inspected the index. Across 331 reads, each saw one
of the two tracked paths and the untracked path. Each settled index
matched a clean build. The main checkout's graph stayed unchanged.

Calling the actual MCP tool functions concurrently exposed a different
race. A connection opening the old database during atomic replacement
could fail to enter WAL mode. Readers now close the failed handle and
retry by path on SQLite busy or database-moved errors. A deterministic
regression test exercises the lock and replacement in
`tests/core/index/test_lifecycle.py`.

After the fix, three isolated runs of eight switches each completed
1,430 combined orient and inspect calls without errors. Each used three
client threads and a detached watcher. A further 40 rapid switches in
eight bursts completed 530 calls and matched a clean final build.
These probes used in-process tool functions and separate watcher processes.
They did not measure MCP transport latency or require every intermediate
checkout to be observed. Polling still permits stale reads until a sweep
finishes.

## Reproduction and follow-up

With Git and the local grammars installed, pass regular-file source
snapshots to the replay. Each JSON line records CPU and elapsed milliseconds
in that order, the cache hit and retained snapshot bytes.

```sh
SYNAPSE_NO_IGNORE_BOOTSTRAP=1 python -m research.engine.branch_watch \
  "$SYNAPSE_ROOT" "$PROMETHEUS_ROOT" "$MEDIATR_ROOT" "$TOKIO_ROOT" "$VSCODE_BASE"
python -m pytest tests/core/watch/test_branch_snapshots.py tests/core/index/test_lifecycle.py
```

The two-copy limit, 128 MiB cap and eight-path admission threshold are
initial choices. Test them on natural sequences with one-way transitions
and small file moves. Measure extra writes, temporary storage and the
cost of establishing logical evidence for new linked checkouts. A
watcher that starts after a checkout uses ordinary reconciliation.
