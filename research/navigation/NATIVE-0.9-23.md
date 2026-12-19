# 0.9 cycle 23 · Rust workspace features

A forwarded feature switched the verified path across a local Cargo
dependency without changing any source, manifest or lockfile. A separate
negative control exposed a false positive. Cargo rejected a nonexistent
feature while rust-analyzer still supplied a call from the default build.
The [producer](../../src/synapse/core/semantics/rust.py) now checks
non-default feature selection with Cargo before starting the export.

## Independent selection

The [replay](native23.py) creates a virtual workspace with resolver 2,
two Rust 2021 packages and a local path dependency. The client forwards
`accelerate` to `engine/fast`. Both modules define a function called
`value`. The client always executes `run → engine::choose`. The feature
selects a module and a call site inside `choose`.

Before running the analyzer, the driver runs the client with frozen
Cargo inputs for each configuration. It checks both the output and the
presence of exactly one implementation in the compiler dependency file
`client.d`. The control used rustc and rust-analyzer 1.92.0 on macOS
arm64 with target `aarch64-apple-darwin`. The producer uses the same
serialized settings for SCIP and LSP, including the explicit feature
list and `debug_assertions` from [cycle 12](NATIVE-0.9-12.md).

| Cargo features | Output | Included file | Excluded file | Verified second call |
| --- | ---: | --- | --- | --- |
| Default | 11 | engine/src/slow.rs | engine/src/fast.rs | engine/src/lib.rs 9:13 |
| client/accelerate | 22 | engine/src/fast.rs | engine/src/slow.rs | engine/src/lib.rs 7:13 |

The first hop stayed at `client/src/lib.rs` 1:31. Both active hops
matched indexed owner and destination handles and exact physical sites.
The excluded branch had no SCIP use at the indexed invocation in these
runs. Its absence alone cannot establish inactivity. The compiler
dependency file supplied the independent negative check. Neither the
client nor the intermediate function returned a path to the excluded
target. There were no active binding or traversal misses.

## Rejected build

With `client/absent`, Cargo exited 101. Before the fix the producer
lost the cross-crate use, yet internal path inspection reported
`choose → slow::value` as a backend call at 9:13 for that invalid build.
Testing only from the client would have missed the error.

The worker now runs `cargo metadata --format-version=1 --frozen` with
the selected target and feature flags for named features, all features
or disabled defaults. Omitting dependency resolution with `--no-deps`
accepted the invalid feature in the control. An unsuccessful check
withholds the whole generation. The same cancellation and timeout
cover metadata and export. The ordinary default configuration adds
no Cargo invocation. No public tool or structural writer changed.

The [tests](../../tests/core/semantics/test_rust_producer.py) use a
local stub to check forwarding of named features, all features and
disabled defaults and verify that rejection stops the export. In the
live check, the direct query from `choose` returned `unavailable` with
no hops. Selecting the valid configuration again recovered the path
without manual indexing or restarting the host.

## Refresh and controls

The replay switches from default to accelerated, requests the invalid
feature, then restores acceleration. During a separate accelerated
refresh it reverts the build after the producer returns and before
publication. The late generation was discarded. A clean index and
fresh producer reproduced the final structural graph and default path.
While waiting, the driver read the two caller sources every 50 ms and
compared the entire structural reply with its pre-activation baseline.

| Operation | Run 1, ms | Run 2, ms |
| --- | ---: | ---: |
| Initial default | 4387.4 | 4308.2 |
| Enable forwarded feature | 4222.2 | 5190.5 |
| Restore after rejection | 3947.0 | 4091.3 |
| Discard late result and revert | 7821.7 | 8079.2 |
| Clean default | 4156.4 | 3991.1 |

These are elapsed waits through path verification. Some runs overlapped
other checks. The revert covers two analyses. This fixture measures
availability of unchanged source. For source edits see the
[save control](NATIVE-0.9-16.md).

All eight fixed Rust route files matched cycle 16, including 32/32
memchr and 56/56 matchit original positives. Both memchr transitions
kept their previous 28/32 with zero unsupported paths. All six
[Go replay files](NATIVE-0.9-21.md) matched cycle 21. The
[Go dependency](NATIVE-0.9-20.md) and [Roslyn import](NATIVE-0.9-22.md)
controls passed.

## Reproduction

Use the trusted local tools, grammars and decoder from
[cycle 15](NATIVE-0.9-15.md#reproduction) with the events extra.
Keep Cargo outputs outside the workspace.

```sh
b="$PWD/.ai/cycle23"
d="$PWD/.ai/cycle09"
mkdir -p "$b"
export CARGO_HOME="$d/cargo" CARGO_NET_OFFLINE=true CARGO_TARGET_DIR="$b/target"
export CARGO_BUILD_JOBS=4 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
export RUSTUP_TOOLCHAIN=stable
export DYLD_LIBRARY_PATH="$(rustc --print sysroot)/lib"
.venv/bin/python -m pytest -q tests/core/semantics/test_rust_producer.py
.venv/bin/python -m research.navigation.native23 "$d/bin/rust-analyzer" "$(command -v node)" "$d/batch"
```

The feature check uses Cargo on the trusted PATH, a current lockfile
and available offline dependencies. Metadata success cannot guarantee
compilation or exact analyzer agreement on arbitrary targets. The
runtime check covers a named feature in one workspace. Build-script
inputs, external dependencies, toolchain changes and native Windows
remain outside this control. Activation is still explicit.
