# 0.9 cycle 11 · Refresh semantic evidence after edits

[Cycle 10](NATIVE-0.9-10.md) accepted a snapshot supplied by the caller.
The new [workspace host](../../src/synapse/core/watch/semantic.py) owns
generation changes and background publication for an explicitly selected
local producer. The structural watcher, SQLite schema and public MCP
surface are unchanged.

## Lifecycle

- A separate monitor uses the existing watch backend and reconciles the
  declared inputs on every wake or timeout. The timer also covers missed
  events. A root identity change blocks reuse of a replacement directory.
- Every observed revision gets a fresh generation, including a return to
  earlier file contents. A change drops published data and signals the
  previous worker. Pending obsolete jobs are cancelled. A single worker
  serializes exports and cannot hold the index writer lock.
- Publication checks the requested generation, the returned facts and
  use positions, and the current input inventory. Semantic lookup and
  inspection also recheck the inventory. Ordinary structural requests
  perform none of this work.
- An unavailable provider, rejected batch or failed export leaves the
  workspace usable without semantic evidence. A subsequent change or
  explicit invalidation allows retry. A working snapshot still carries
  the [cycle 10 coverage rules](../../docs/architecture.md#initial-backend-contract).
  No imported reference establishes an active call.

## Save to visible evidence

macOS arm64, rust-analyzer 1.92.0, shared event watcher, disposable
two-file Rust library without external dependencies. The [replay](native11.py)
atomically replaced the body of a helper called from an unchanged file.
It first ran three edits without the host, restored the initial body,
then repeated the same edits with the host. It polled bounded source
inspection and the rebound provider destination at 25 ms intervals.

| Edit | Source without host (ms) | Source with host (ms) | Current SCIP destination (ms) |
| --- | ---: | ---: | ---: |
| 1 | 120.6 | 90.2 | 2,017.2 |
| 2 | 60.4 | 61.5 | 1,795.1 |
| 3 | 63.3 | 62.4 | 1,818.8 |

On edit 1 the producer waited for an explicit release after the new
source was visible. The semantic interval includes this wait and a full
export, decoding and inspection. The old batch was unavailable immediately
on lookup and all three previous generations were rejected after the new
ones arrived. Each refresh reused the original handle. The three
structural replies matched the disabled run byte for byte. The final
reply also matched after shutdown and a clean rebuild. Input, graph,
map, import and search checks matched the clean index.

The earlier host-only run gave 133.3, 90.2 and 92.5 ms to source and
1,817.7, 1,743.4 and 1,741.6 ms to current semantic evidence. These
short checks establish that structural navigation can proceed during
a delayed export. They cannot establish a performance difference or a
semantic latency target. The [cycle 6 mixed workload](../engine/PROFILE-0.9-06.md#shared-watcher)
remains a separate reference.

## Limits

The host runs in process with explicit activation. The research producer
uses local Rust, TOML and lock files in a controlled fixture and a fixed
toolchain. The offline sysroot metadata query fell back to `--no-deps`
because the cache lacked moto-rt. Project sources remained available.
The input supplier must account for additional dependencies and build
settings on real projects. Input hashing is intentionally conservative.
A running external export may finish before cancellation takes effect.
Publication still rejects it. Large roots, concurrent projects, public
activation and provider process termination remain open.

## Reproduction

The [lifecycle tests](../../tests/core/watch/test_semantic.py) exercise
missed events, dependency-only edits, configuration changes, renames,
workspace replacement, two changes with a late result, provider failure,
invalid batches, retry and cancellation without a Rust installation.

```sh
.venv/bin/python -m pytest -q tests/core/watch/test_semantic.py tests/core/semantics
```

For the real replay, install the Rust grammar and events extra, use
a local Rust toolchain with rust-analyzer SCIP, and provide the
[cycle 10 decoder](scip10.mjs) with its existing Node modules in the
scratch folder. Run on a shared-events host with a private Cargo cache.

```sh
b="$PWD/.ai/cycle11"
mkdir -p "$b"
cp research/navigation/scip10.mjs "$b/"
export CARGO_TARGET_DIR="$b/target" CARGO_NET_OFFLINE=true
.venv/bin/python -m research.navigation.native11 "$b" "$(command -v rust-analyzer)"
```

The runner uses a temporary source tree and private index. Each generated
SCIP export, decoded document and command log stays in the scratch folder.
