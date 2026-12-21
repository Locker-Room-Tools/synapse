# 0.9 cycle 53 · TypeScript worker lifetime

**Keep the persistent worker in research.** Across eight alternating
TSX edits, median time from save to a verified path fell from 524.6 to
248.1 ms. The first edit after eviction took 499.1 ms. The largest
sampled worker RSS was 781.6 MiB. The experiment covered complete
project captures on macOS. The installed server still uses its existing
helper and exposes the same two tools.

## Design

The [driver](native53.py) used the [cycle 52 snapshots](NATIVE-0.9-52.md)
and the same compiler host, call selection and diagnostics. The
[Node process](service53.cjs) imports [the comparison code](service52.cjs)
with resolution invalidation on file membership or JSON changes.
It receives one complete snapshot at a time. The [POSIX driver](worker53.py)
binds the process to one root, serializes requests, checks the echoed
generation and stops the process group on cancellation or timeout.
The two-second idle timer is a test setting.

Before each project replay, fresh compiler programs produced the full
reference records. Each worker reply was compared with the corresponding
selected files, ordered call rows, coordinates, exclusions, error and
diagnostics. The mixed fixture included a conflicting choice.ts on disk
outside the capture. The codec fixture kept edited bytes in memory.
No project script was executed by the service.

## Bursts, memory and eviction

One process per project served three consecutive passes. All 39 mixed
and 12 codec results matched, including the errors and repairs. Each
table cell lists samples after passes 1, 2 and 3.

| Project | Warm analysis median, ms | JS heap, MiB | RSS, MiB |
| --- | --- | --- | --- |
| TS/TSX | 169.1 / 166.4 / 163.5 | 140.0 / 140.8 / 141.5 | 642.2 / 780.6 / 781.6 |
| Codec | 204.4 / 204.7 / 194.8 | 148.5 / 150.0 / 150.9 | 511.8 / 533.5 / 534.4 |

Analysis runs inside Node. Each median omits the first request of its
pass because the initial request was cold and later passes started
with the preceding pass's final content. Memory samples are absolute
values after forced GC. These short runs establish neither a memory
ceiling nor a leak.

After the final idle period, the parent reaped each process and checked
that its process group was gone. No child remained to retain a heap or
RSS. The first request in a new process matched the original reference.
Mixed project analysis took 391.9 ms and the full worker round trip
took 457.6 ms. The codec times were 419.2 and 511.9 ms.

Two concurrent workers also served identical relative paths with
different exports. One rejected a request carrying the other root.
Both retained their own expected targets and the second remained
usable after the first closed.

## Live edits

Both arms used the worktree semantic monitor, decoder, path reader
and an in-memory MCP connection. The control invoked the existing
`TypeScriptCalls` subprocess for each generation. The experiment reused
the research worker. An independent structural client ran the installed
cycle 51 wheel over stdio on the same workspace. Each arm started with
a verified blue path and alternated green and blue four times. Fresh
ran first. The emitted batch for each valid edit matched the reference.

| Metric over eight saves | Fresh process | Persistent service |
| --- | ---: | ---: |
| Median producer time including transport and decoding | 447.0 ms | 179.1 ms |
| Median save to structural source | 74.5 ms | 76.6 ms |
| Median save to verified path | 524.6 ms | 248.1 ms |
| Longest save to verified path | 542.4 ms | 354.2 ms |

Source and path polls ran concurrently
with 30 and 20 ms sleeps, respectively. Timing started immediately
before the atomic save. Producer time includes Node startup whenever
a new process was needed. The service arm also compared the raw
result with the reference before decoding. These observations apply
to the generated project and the stated transports.

## Failure controls

- **Idle.** A verified path kept its generation after process exit.
  Reading it started no new process. The next edit started a worker,
  with structural source visible after 79.6 ms and a path after 499.1 ms.
- **Invalid edit.** TS2304 withheld the batch. The structural client
  read the broken source. Repair restored the path after 270.2 ms.
- **Late reply.** The driver held a decoded green result until a blue
  save cancelled its generation. It deliberately returned the late
  batch. While the replacement was blocked, the path remained unavailable
  and the peer read the blue source.
- **Blocked job.** A new save cancelled the blocked process. Its group
  disappeared and a new process verified the next path in 559.2 ms.
- **Crash.** A forced exit with status 17 left paths unavailable.
  The peer still read the edit. Explicit monitor invalidation retried
  the same capture and restored the path in 590.8 ms. Automatic retry
  of an unchanged failed generation remains untested.
- **Busy shutdown.** Closing the monitor and worker with another
  request blocked took 162.8 ms. No active generation or worker group
  survived. The structural client still returned the updated source.

An early harness assertion read the previous error before the monitor
had processed a repair. The final check waits for the new path. One
injected exit also returned an OS permission error during cleanup.
The driver now waits for the exit status on EOF before forced cleanup.
The complete replay passed and 20 separate injected exits returned
status 17 with all groups reaped.

## Checks and next step

The installed [cycle 51 control](NATIVE-0.9-51.md#installed-replay)
passed for both input strategies. The cycle 52 comparison retained
its expected positive and negative results after exposing the shared
analysis routine. The focused suites passed 92 tests with one AnyIO
pytest warning. Node syntax, Ruff and strict mypy checks passed.

The service received all project bytes up front. [Cycle 54](../NEXT.md#09-cycle-54--typescript-compiler-selected-inputs)
will test whether cached compiler reads remain safe and bounded when
the parent supplies only selected inputs.

## Reproduction

Use the [cycle 52 setup](NATIVE-0.9-52.md#reproduction), the cycle 51
wheel and the cached TypeScript 6.0.3 and codec packages. The run used
macOS arm64, Node 26.13.0 and Python 3.14.4. Use only the trusted
fixtures. The installed control executes generated JavaScript.

```sh
umask 077
b="$PWD/.ai/cycle53"
mkdir -p "$b"
export NODE_COMPILE_CACHE="$b/node-cache" SYNAPSE_DATA_DIR="$b/data"
(
  export SYNAPSE_NO_IGNORE_BOOTSTRAP=1 SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
  for cycle in 51 52 53
  do
    uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m "research.navigation.native$cycle" "$PWD/.ai"
  done
)
.venv/bin/python -m pytest -q tests/core/watch/test_project.py tests/core/watch/test_semantic.py \
  tests/core/watch/test_typescript.py tests/core/semantics/test_typescript.py \
  tests/core/navigation/test_backend_path.py research/navigation/test_native40.py \
  research/navigation/test_native41.py
```
