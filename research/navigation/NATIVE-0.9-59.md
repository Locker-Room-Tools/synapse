# 0.9 cycle 59 · Tool identity at launch

**Keep the selected tool files stable for the lifetime of the server.**
A file check can catch an update before launch and withhold a result
after an update. A replacement can still run between those checks.
Watching only the analyzer or compiler also misses dependencies.

Use separate versioned locations for managed tools. Select the location
once per server, preserve it for running sessions and activate a new
set on restart. Reuse an existing installation when the host can keep
the selected files stable. Leave mutable external discovery experimental.
The installed server, workspace grant, compiler pin and both MCP tools
are unchanged.

## Setup

The [replay](native59.py) reused the [cycle 58 fixtures](native58.py)
and [cycle 57 selector](host57.py). The active monitor ran over
in-memory MCP. An installed cycle 57 server provided the original
handles without a grant. A trusted installed session checked recovery
at the end of each family. All changes used disposable copies outside
the test projects, under the same approved directories as the originals.

The Rust workspace used rust-analyzer 1.92.0 and run → choose on line 1.
The TSX project used TypeScript 6.0.3 and render → blue on line 7.
Each edit changed the caller's arithmetic without moving the call.
The controls required the same handles, a backend hop at the expected
line and a new generation after an edit. Structural source inspection
had to show the edited expression even when the path was unavailable.

The driver recorded the device, inode, size, mtime and ctime of selected
files. The research check ran during project capture and at the selected
launch. A fresh monitor selected the restored tools for each case.
The test separated three observations.

1. Dispatch means the driver passed control to the real process launcher.
2. A trace marker means the selected replacement actually ran or loaded.
3. Publication means the verified path was available through MCP.
   A withheld path had verified scope, status `unavailable`, no
   generation and no source, nodes or hops in the path response.

## Moving the replacement later

[Cycle 58](NATIVE-0.9-58.md#replacement-during-work) interrupted Rust
after SCIP export. This time the driver intercepted [the LSP launch](../../src/synapse/core/semantics/rust.py)
after the wait for indexed sites. It intercepted [the TypeScript helper](../../src/synapse/core/semantics/typescript.py)
before [Node startup](../../src/synapse/core/semantics/process.py).
The Rust replacement logged the LSP call and ran the same analyzer.
The TS module logged its load and exported a synthetic version.

| Change to the selected entry | Rust | TypeScript |
| --- | --- | --- |
| Unchanged files, different directory offered to new sessions | Same generation, then new verified generation after edit | Same |
| Remove after publication | Path withdrawn on read, source visible | Same |
| Remove at launch before the check | No LSP dispatch, path withheld | No Node dispatch, path withheld |
| Replace at launch before the check | No LSP dispatch, path withheld | No Node dispatch, path withheld |
| Replace after the final check, before dispatch | LSP marker, path withheld | Module load marker, path withheld |
| Restore files and restart | Verified path and latest source | Same |

The removal control put the same file back by rename. The old monitor
still withheld the path when sampled after restoration. Changing a
directory preference while the original files were intact preserved
the running selection. This models side-by-side installation without
testing an installer.

The first unscheduled Rust run reached dispatch but produced no LSP
marker. The driver had assumed the marker was guaranteed and stopped.
For the repeat, the driver held the monitor lock from the final check
until the marker arrived, scheduling the next reconciliation after
the child started. Both replacements ran under that ordering. This
demonstrates a possible ordering only. The lock belongs to the test
harness. There is no estimate of occurrence frequency or evidence of
a wrong target.

## Dependencies with the entry unchanged

The second comparison changed one dependency before its launch.
The first arm watched only the compiler or analyzer. The second
watched the tested files together and checked them again at launch.
For Rust, dependency changes occurred before the Node decoder started,
after the SCIP export. For TS, they occurred before Node started.

| Disposable change | Entry alone | Selected files together |
| --- | --- | --- |
| Rust Node launcher delegates to the original Node | Marker, verified path | No decoder dispatch |
| SCIP schema module logs its import | Marker, verified path | No decoder dispatch |
| TS Node launcher delegates to the original Node | Marker, verified path | No Node dispatch |
| TS calls.cjs logs execution | Marker, verified path | No Node dispatch |
| TS lib.es5.d.ts references a missing type | Compiler failed, path withheld | No Node dispatch |

The runtime controls replaced a launcher, keeping Node 26.13.0 itself
unchanged. The decoder control changed @scip-code/scip 0.10.0's
`dist/scip_pb.js`. An independent `tsc --noEmit` replay returned
exit codes 0, 2 and 0 for the original, modified and restored library.
Only the modified file produced TS2304 for `MissingCycle59`.

## Provisioning boundary

- Rust needs a stable analyzer, its loadable libraries, the selected
  Cargo and rustc toolchain, Node, the SCIP schema, protobuf and their
  package metadata. Keep rust-src and offline registry availability in
  the [host checks](NATIVE-0.9-56.md#host-checks-outside-a-project).
- TS needs a stable Node runtime, Synapse driver, compiler package,
  package metadata and standard declarations. The experiment used
  complete capture. [Selective discovery](NATIVE-0.9-54.md) remains
  separate.
- The measured files are examples. Their stamps cannot establish
  stability of a whole toolchain. Treat a detected change as a reason
  to withhold evidence and reselect on restart. Avoid hashing entire
  installations on the navigation path.

[Cycle 60](../NEXT.md#09-cycle-60--versioned-tool-activation) tests
side-by-side activation and rollback with concurrent sessions before
adding distribution features.

## Reproduction

Use the [cycle 58 prerequisites](NATIVE-0.9-58.md#reproduction) on
macOS arm64 with Python 3.14.4. The driver needs POSIX file replacement,
the trusted offline caches, the installed cycle 57 wheel and enabled
Python assertions. Keep all replay exports in the subshell.

```sh
(
  set -eu
  umask 077
  b="$PWD/.ai/cycle59"
  mkdir -p "$b"
  export SYNAPSE_DATA_DIR="$b/data" SYNAPSE_NO_IGNORE_BOOTSTRAP=1
  export SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
  export RUSTUP_TOOLCHAIN=stable RUSTUP_AUTO_INSTALL=0 CARGO_NET_OFFLINE=true
  export CARGO_HOME="$PWD/.ai/cycle43/complete" CARGO_TARGET_DIR="$b/full-target"
  export CARGO_BUILD_JOBS=4 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
  export DYLD_LIBRARY_PATH="$(rustc --print sysroot)/lib" NODE_COMPILE_CACHE="$b/node-cache"
  for cycle in 58 59
  do
    uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m "research.navigation.native$cycle" "$PWD/.ai"
  done
)
.venv/bin/python -m pytest -q tests/core/watch/test_project.py tests/core/navigation/test_backend_path.py \
  tests/core/watch/test_typescript.py tests/core/semantics tests/core/watch/test_semantic.py \
  research/navigation/test_native34.py research/navigation/test_native40.py \
  research/navigation/test_native41.py research/navigation/test_native57.py
```

The cycle 58 replay passed again after sharing its setup. The focused
suites passed 195 tests with one AnyIO pytest deprecation warning.
Ruff formatting, lint and strict mypy passed on both drivers.
