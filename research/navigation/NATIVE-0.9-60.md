# 0.9 cycle 60 · Versioned tool activation

**Select a stable directory once when each server starts.** Both Rust
and TSX kept using their original tool paths after activation and
rollback. All ten checks after edits returned a new generation with
the expected call and current source. No installed selector, user
setting, workspace grant or MCP parameter changed.

## What ran

The [driver](native60.py) started separate stdio processes from the
[cycle 57 wheel](NATIVE-0.9-57.md#selection-boundary) with a
[research launcher](host60.py). Each language had a temporary project,
host store and shared structural data directory. One untrusted client
remained open throughout. Each semantic client needed the exact project
grant. All clients listed only orient and inspect.

Each of two directories contained 513 regular files including
rust-analyzer 1.92.0, the SCIP decoder packages, the Synapse TS driver
and TypeScript 6.0.3 with its declarations. Both directories used the
same approved versions. The labels v1 and v2 identify installations.
This is separate from the [compiler comparison](../ROADMAP.md#typescript-version-comparison).
The host provided stable Node, Cargo, rustc, Rust libraries, sources
and offline caches. No project supplied tools or selected a directory.

A single updater compared relative names, modes and SHA-256 digests
against the first trusted copy before switching. It wrote the selected
name to a private temporary file on the same filesystem and replaced
the active file in one operation. Startup accepted only v1 or v2 in the
host store, rejected links and passed absolute paths to the
[existing probes](host57.py). The monitor never followed the active
file again. Both sets stayed intact until every session exited.

## Results

The Rust fixture checked run → choose on line 1. TSX checked
render → blue on line 7. Both edits changed the arithmetic around the
same call. Each check matched the original symbol handles, backend hop,
provider, source and generation. A Python subprocess audit hook
recorded Rust SCIP and LSP executable paths, the decoder working
directory and the TS driver and compiler arguments. The driver
checked these records separately per server and cleared them after
each observation. They establish launch arguments, with no claim
about every library loaded by the operating system.

| Step | First session | Second session | Third session | Checks across both languages |
| --- | --- | --- | --- | --- |
| Start on v1 | v1 | | | 2/2 |
| Activate v2 and start another server | | v2 | | 2/2 |
| Save the first edit | v1 | v2 | | 4/4 |
| Roll back to v1 and start another server | | | v1 | 2/2 |
| Save the second edit | v1 | v2 | v1 | 6/6 |

Each row shows the sessions sampled at that step. The previous
sessions stayed open. Every edited session advanced from its own
prior generation. The structural client saw both edits without a grant.
The final file inventories matched and an unrelated host file survived.

## Failed updates and limits

- A partially copied directory containing only rust-analyzer failed
  validation. A complete copy with TypeScript metadata changed to
  0.0.0 also failed. Both attempts left v1 selected and the original
  paths available under their previous generations. The metadata
  control tested a mismatch against the approved inventory. It did
  not run another compiler.
- An invalid relative pointer left a new trusted session structural
  with the latest source in both projects. [Offline tests](test_native60.py)
  also rejected missing targets and links, simulated a failed pointer
  replacement and refused rollback to a modified directory.
- The [cycle 59 launch gap](NATIVE-0.9-59.md) still applies if another
  writer changes an active directory in place. The experiment assumes
  trusted host storage, a single updater and stable external dependencies.
  It did not test power loss, concurrent installers, automatic cleanup,
  Windows or verification of downloaded artifacts.

The combined inventory couples independent upgrades. A TS metadata
mismatch blocked the Rust switch too. [Cycle 61](../NEXT.md#09-cycle-61--independent-tool-activation)
will check activation and rollback per family while retaining the
existing fixed layout for hosts without managed installations.

## Reproduction

Use the [cycle 57 environment](NATIVE-0.9-57.md#reproduction) on
macOS arm64, Python 3.14.4, with the installed wheel and trusted
offline caches. Run from the worktree root with assertions enabled.

```sh
(
  set -eu
  umask 077
  b="$PWD/.ai/cycle60"
  mkdir -p "$b"
  export SYNAPSE_DATA_DIR="$b/data" SYNAPSE_NO_IGNORE_BOOTSTRAP=1
  export SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
  export RUSTUP_TOOLCHAIN=stable RUSTUP_AUTO_INSTALL=0 CARGO_NET_OFFLINE=true
  export CARGO_HOME="$PWD/.ai/cycle43/complete" CARGO_TARGET_DIR="$b/full-target"
  export CARGO_BUILD_JOBS=4 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
  export DYLD_LIBRARY_PATH="$(rustc --print sysroot)/lib" NODE_COMPILE_CACHE="$b/node-cache"
  uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m research.navigation.native60 "$PWD/.ai"
  uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m research.navigation.native57 "$PWD/.ai"
)
.venv/bin/python -m pytest -q tests/core/watch/test_project.py tests/core/navigation/test_backend_path.py \
  tests/core/watch/test_typescript.py tests/core/semantics tests/core/watch/test_semantic.py \
  research/navigation/test_native34.py research/navigation/test_native40.py \
  research/navigation/test_native41.py research/navigation/test_native57.py research/navigation/test_native60.py
```

The cycle 57 regression replay matched all 48 Rust and 16 TypeScript
case outcomes between external and fixed locations. The verified paths
covered 46 Rust and 9 TypeScript cases.

The focused suites passed 197 tests with one AnyIO pytest deprecation
warning. Ruff formatting, lint and strict mypy passed on the four
changed Python files.
