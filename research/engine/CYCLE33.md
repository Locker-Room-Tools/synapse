# Cycle 33 · Multiple clients sharing one automatic watcher

The [opt-in host](../../src/synapse/core/watch/shared.py) replaces the
single-controller pipe from [cycle 32](CYCLE32.md) for automatic launches
with `SYNAPSE_SHARED_WATCH=1` on macOS and Linux. The default stays
unchanged. See [installation](../../docs/installation.md#shared-automatic-watcher-experimental)
for the storage and restart implications.

## Process checks

On macOS arm64 with Python 3.14.4, twelve independent stdio servers
opened six pre-indexed temporary Python roots, two clients per root.
Each client initialized MCP, called `synapse_orient` for its own function
and received a handle. All twelve observed the same PID and six distinct
workspace sessions. The sessions survived the clients disconnecting.

The installed 0.8.0rc2 executable then opened the first root under the
same disposable `SYNAPSE_DATA_DIR`. It ignored the flag and used its
own index and PID. Its CLI stop left all six shared sessions running.
Stopping the first shared root through the new CLI left five. Aging
the five usage markers caused the remaining sessions and host to exit.
The legacy test used a real installation. No existing user indexes
were involved.

[Automated checks](../../tests/core/watch/test_shared.py) include a
four-client stdio run, eight simultaneous starts on two roots, idle
wake with an offline edit, an expired stop token, cross-root stop,
malformed and disconnected peers, peer UID mismatch, directory
permissions, SIGTERM and recovery after SIGKILL with a stale socket.
The UID test changes the expected UID while using a real socket pair.
It does not require a second login. The [cache test](../../tests/cli/test_cache.py)
checks independent daily collection and preservation of the other store.

## Watcher cost

The smaller cycle 32 set contains VS Code base and editor, CPython,
Tokio, Prometheus Go client, MediatR and Synapse. The six snapshots
have 3,415 files and 100,902 symbols in total. Both stores had fresh
indexes of the same files before the timed runs. This excludes the
one-time cost of building another store.

Four fresh launches per mode on the same Mac, in order AA BBBB AA,
where A uses six processes and B uses one process with two sweep slots.
Each launch started all six watches concurrently. As in cycle 32, a
temporary psutil 7.2.2 sampler measured each process's own unique set
size (USS). The table sums watcher memory only. It excludes clients,
shared pages and filesystem cache. Samples follow readiness and edit
convergence by 400 ms. Each trial toggled trailing whitespace on one
source per root and checked every stored hash. Consecutive pairs of
trials restore the original files before changing stores. Polling used
a two-second interval. Values are medians, with no concurrent test suite.

| Metric | Six processes | Shared host |
| --- | ---: | ---: |
| Ready USS | 138.15 MiB | 26.82 MiB |
| After edits USS | 177.23 MiB | 53.06 MiB |
| Launch to six ready | 284 ms | 318 ms |
| Edits to six matching hashes | 1.729 s | 1.772 s |

The post-edit reduction was 70.1%. In another run overlapping the test
suite, median post-edit USS was 179.00 versus 51.04 MiB. The small
sample and polling cadence limit timing conclusions. The shared mode
saved private memory and took longer to become ready in these runs.

## Next checks

Keep the mode opt-in. Repeat on Linux, measure long-lived thread and
memory growth, and check queue delays when several large semantic
edits arrive while a small workspace wakes. A native crash still
interrupts every sibling. Separate stores also mean two copies on
disk if users run both modes. Windows retains dedicated watchers.
