# 0.9 cycle 16 · Rust refresh after an ordinary save

A single atomic save now refreshes the internal Rust path in either
publication order. The [producer](../../src/synapse/core/semantics/rust.py)
keeps the decoded SCIP export until the structural index catches up.
Activation remains [explicit](NATIVE-0.9-15.md#activation). The public
MCP tools and the structural writer are unchanged.

## Failure and repair

With the cycle 15 producer, holding a SQLite write transaction on a
disposable project let the real exporter finish before the shared event
watcher could publish the edit. The producer reported
`Stale Rust index for src/worker.rs` at 2.018 s. After releasing the
writer, the new body was visible at 2.085 s. One second later the same
error remained and there was no current generation. A newly added file
could also be silently omitted when selection started from indexed rows.

Repeating the transaction hold after the fix kept the watcher running
throughout. The export reached the wait at 4.590 s. Releasing the lock
exposed the body at 4.771 s and the verified path at 13.599 s. The host
ran one initial job and one edit job with no errors. This check overlapped
the test suite and only verifies recovery.

The producer now intersects the declared snapshot with Rust files selected
by the normal ignore-aware crawler. It checks every expected row and hash
before reading any sites in that same SQLite snapshot. Deleted files drop
out of the selection. A missing row or mismatched hash delays the next
read by 200 ms. Each read closes before the wait. The export runs once.
The analyzer and decoder share a 180 s budget with the hierarchy queries.
Waiting for the structural writer is outside that budget.

Supersession and shutdown cancel the wait. Tool failures and malformed
output still fail the generation. A new input or explicit invalidation can
start another attempt. If the writer never catches up and inputs stay
unchanged, the background worker keeps the export and probes indefinitely.
Structural navigation remains independent.

## Live observations

The [driver](native16.py) initialized a three-file Cargo library once and
used the real shared event watcher. It polled bounded source inspection
and the internal `run → worker::value` path at 25 ms intervals. Times
start just after atomic replacement and include polling delay. The
disabled sequence ran first. The same three edits with the host running
gave byte-identical source replies. Each path required a fresh generation
and both expected handles.

| Save | Source without host, ms | Source with host, ms | Verified path, ms |
| --- | ---: | ---: | ---: |
| 1 | 89.3 | 95.9 | 4580.2 |
| 2 | 59.0 | 90.9 | 4966.4 |
| 3 | 58.2 | 92.1 | 5378.7 |

The index was ready on the first site read in all three cases. These
are single-machine observations on macOS arm64 with rust-analyzer 1.92.0.
The sample is too small to estimate general overhead. In a separate run
overlapping the crate replay, source took 68.6–97.6 ms with the host
and path confirmation took 12.9–19.3 s.

For the fourth save the driver stopped only the disposable structural
watcher. A real export reached the wait at 2.322 s. Restarting that watcher
exposed the source at 2.781 s and the path at 5.541 s. This took one
producer job, no manual indexing and no second save. Editing only
`config.rs` refreshed the path in 5.287 s. Switching to
`x86_64-pc-windows-gnu` took 5.839 s. Neither endpoint changed.
After shutdown the structural verification and final source reply
matched an independent clean index.

The [tests](../../tests/core/semantics/test_rust_producer.py) use a real
shared writer with a stub export to control ordering for a replacement
and a file addition. They check deletion, supersession, cancellation
and a failed generation with no timer-driven relaunch.

## Fixed controls

All eight normalized structural and provider files matched cycle 15
byte for byte. The original host build verified 32/32 memchr and 56/56
matchit paths (205 hops). Both the edited and Windows-target memchr
runs verified 28/32 (67 hops), with the same four missing paths each.
No route contained an unsupported hop. Both crates retained structural
parity after shutdown. The sample consists of selected positives.

## Reproduction

Use the trusted local tools, target libraries, Rust grammar, offline
cache and decoder from [cycle 15](NATIVE-0.9-15.md#reproduction).
Install the events extra. The driver creates temporary index directories
and enables shared events. Put Cargo outputs outside the project.

```sh
b="$PWD/.ai/cycle16"
d="$PWD/.ai/cycle09"
mkdir -p "$b"
export CARGO_HOME="$d/cargo" CARGO_NET_OFFLINE=true CARGO_TARGET_DIR="$b/target"
export CARGO_BUILD_JOBS=4 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
export RUSTUP_TOOLCHAIN=stable
export DYLD_LIBRARY_PATH="$(rustc --print sysroot)/lib"
.venv/bin/python -m pytest -q tests/core/semantics/test_rust_producer.py
.venv/bin/python -m research.navigation.native16 "$d/bin/rust-analyzer" "$(command -v node)" "$d/batch"
```

Run the cycle 15 fixed replay separately with a fresh output directory.
This driver declares local Rust, TOML and lock files and supplies the
target explicitly. Changes to undeclared build inputs, ignore rules,
external dependencies, toolchains and environment variables still need
caller invalidation. The Windows target was cross-compiled on macOS.
