# 0.9 cycle 58 · Tool replacement during a session

**Keep each active server on a stable set of tools.** A Rust job
started with the original executable for SCIP and launched a replacement
for LSP. Both that job and the following edit published the version
selected at startup. A new server rejected the replacement. This shows
a gap in tool provenance. The replacement delegated to the original
analyzer, so the experiment establishes no incorrect call target.

Retain the fixed production locations. For managed upgrades, install
beside the running version and keep that directory intact until its
last user exits. Restart to activate the new selection. For mutable
external installations, test identity checks before enabling reuse.
No change to the installed selector, grant, tool versions or MCP contract
ships in this cycle.

## Experiment

The [driver](native58.py) used the [cycle 57 selector](host57.py)
and disposable copies outside each project. Active sessions used
in-memory MCP with the worktree monitor and real providers. Fresh
sessions used isolated stdio processes from the [cycle 57 wheel](NATIVE-0.9-57.md#selection-boundary)
and its research launcher. All 117 installed Python modules matched
the worktree byte for byte. Every session received the same exact
project grant. All replacements were controlled test files in approved
external directories.

- The [two-crate workspace](native23.py) exercised run → choose on
  line 1 with rust-analyzer 1.92.0 (ded5c06c 2025-12-08). The
  replacement reported a synthetic version, logged each analysis
  launch and delegated to the same binary.
- The [TSX fixture](native51.py) exercised render → blue on line 7
  with TypeScript 6.0.3. The replacement module logged loads and
  exported a synthetic version. Keeping the original package metadata
  tested the helper's runtime version check.
- Each edit added a numbered increment to the call result, preserving
  the handles and call site. Source inspection had to show the new
  expression. Positive paths required the expected handles, call line,
  backend resolution, provider, version and generation. No other
  compiler release was measured.

## Removal after publication

Both providers showed the same sequence. Generation labels below are
local to a run. The driver logs actual identifiers and checks equality
or uniqueness. Verified scope is `verified-backend-calls`. Structural
scope is `indexed-exact-scoped-calls`.

| Event | Running server | Fresh server when sampled |
| --- | --- | --- |
| Initial publication | Verified G1 | |
| Remove selected file, keep project bytes | Verified G1 with the original version | Structural, no generation |
| Save edit 1 | New source visible, analysis failed, path unavailable | |
| Restore the file alone | Still unavailable at 600 ms | |
| Save edit 2 | Verified G2 with the original version | |

The [monitor](../../src/synapse/core/watch/semantic.py) captures project
inputs with the version saved at startup. Removing a tool leaves those
inputs unchanged. After a failed job the requested snapshot remains
set, so restoring the file alone gives the monitor no new project
generation to schedule. The old path was withheld after the edit.

## Replacement during work

The driver paused the Rust worker immediately after a real
[SCIP export](../../src/synapse/core/semantics/rust.py) and before
the separate hierarchy process. For TS it paused after the compiler
returned a decoded batch and before publication. In both cases the
driver confirmed that the path was unavailable, atomically replaced
the entry file, released the job and waited for completion.

| Event | Rust | TypeScript |
| --- | --- | --- |
| Resume edit 3 | Replacement handled LSP, verified G3 under the original version | Original batch published as G3, replacement not yet loaded |
| Fresh server with replacement | Structural | Structural after runtime version rejection |
| Save edit 4 in original session | Replacement handled SCIP and LSP, verified G4 under the original version | Replacement loaded once, helper rejected it, path unavailable |
| Restore original file and restart | New verified generation, edit 4 visible | New verified generation, edit 4 visible |

Fresh startup probes ran separately from the active job trace. In
particular, the TS helper loads an approved module to check its runtime
version. That check can withhold the graph but cannot prevent the load.
No checkout tools were used. The [cycle 57 rejection tests](test_native57.py)
remain the controls for untrusted locations.

## Stable paths and a live check

A second run kept the original file in place while changing the
directory offered to new sessions. Both active servers retained G1,
then published a new generation after an edit. Both new sessions
selected structural navigation with the incompatible candidate. The
alternate TS directory declared an incompatible package version, so
its module never loaded.

The research guard pinned the selected entry file's device, inode,
size, mtime and ctime in nanoseconds. It checked the stamp during input
capture, before production and at the controlled pause on resume.
Replacing the selected file at that pause withheld the result for both
providers. Neither active server invoked the replacement during the
paused job or the following edit. Structural source continued to update.
Restoring identical bytes in a different file left the active paths
unavailable. Both restarted servers recovered.

The guard tests an ordinary update under a stable host. It cannot
eliminate the race between checking a path and executing it. The
Rust check ran before the wait for indexed sites, which can separate
it from LSP launch. Sibling libraries, package data, runtimes, decoder
packages and caches were outside the entry-file check. Keep these
constraints explicit in the [next cycle](../NEXT.md#09-cycle-59--tool-identity-at-launch).

## Reproduction

Use the [cycle 57 setup](NATIVE-0.9-57.md#reproduction), the same
trusted tool caches and macOS arm64 with Python 3.14.4 and Node
26.13.0. Run the driver from the worktree root with assertions enabled.
The first Rust wrapper timed out on the hierarchy step. The macOS
shell dropped the dynamic library search path. The corrected wrapper
restores the host Rust library path before delegating.

```sh
(
  set -eu
  umask 077
  b="$PWD/.ai/cycle58"
  mkdir -p "$b"
  export SYNAPSE_DATA_DIR="$b/data" SYNAPSE_NO_IGNORE_BOOTSTRAP=1
  export SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
  export RUSTUP_TOOLCHAIN=stable RUSTUP_AUTO_INSTALL=0 CARGO_NET_OFFLINE=true
  export CARGO_HOME="$PWD/.ai/cycle43/complete" CARGO_TARGET_DIR="$b/full-target"
  export CARGO_BUILD_JOBS=4 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
  export DYLD_LIBRARY_PATH="$(rustc --print sysroot)/lib" NODE_COMPILE_CACHE="$b/node-cache"
  uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m research.navigation.native58 "$PWD/.ai"
)
.venv/bin/python -m pytest -q tests/core/watch/test_project.py tests/core/navigation/test_backend_path.py \
  tests/core/watch/test_typescript.py tests/core/semantics tests/core/watch/test_semantic.py \
  research/navigation/test_native34.py research/navigation/test_native40.py \
  research/navigation/test_native41.py research/navigation/test_native57.py
```

The focused suites passed 195 tests with one AnyIO pytest deprecation
warning. Ruff formatting, lint and strict mypy passed on the driver.
