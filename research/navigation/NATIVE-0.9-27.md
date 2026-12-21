# 0.9 cycle 27 · Trusted Rust workspaces

The installed stdio server verified a call in matchit 0.8.4 with an
empty structural store. On a two-crate workspace a change to the client
manifest alone switched the selected dependency function. A second client
kept reading structural source. The same host grant and MCP schemas
cover both the [Go experiment](NATIVE-0.9-26.md) and Rust.

## Selection and lifetime

The [selector](../../src/synapse/core/watch/project.py) requires a host
grant for the exact canonical root and a single recognized manifest.
An untrusted project or a root containing both Cargo.toml and go.mod
stays structural. Startup checks the external analyzer version and SCIP
configuration support, exercises the decoder on an empty message and
probes the local Cargo and Rust compiler. A failed check leaves ordinary
navigation available. The host controls the environment and local tools.

The monitor captures Rust sources, TOML files, Cargo.lock, rust-toolchain
and .cargo/config. It skips .git and the root target directory. The
[worker](../../src/synapse/core/semantics/rust.py) runs frozen Cargo
metadata for the native target before each managed export. It checks
the actual workspace root, output directories, local package manifests
and target sources against the grant and captured inputs. The lockfile
must already exist. A failed generation yields unavailable paths until
inputs change. A missing structural database makes a completed export
wait for indexing. Closing the server cancels that wait.

The packaged selection uses default Cargo features, explicit
`debug_assertions` without `miri`, no test configuration or procedural
macro expansion, and enabled build scripts. Cargo runs offline with
rustup automatic installation disabled. The worker redirects build
output to a temporary directory outside the project. Build scripts
can run arbitrary code. These environment settings do not sandbox them.

## Installed wheel observations

The [driver](native27.py) launches isolated Python processes over stdio.
It uses a temporary copy of matchit and the [cycle 23 fixture](native23.py).
The local development wheel retains the 0.8.0 package version.

| Control | Result |
| --- | --- |
| Missing analyzer, incompatible command set, absent decoder package | Ordinary instructions and two tools |
| Cold matchit | Verified normalize_params → find_wildcard at src/tree.rs line 681 |
| Default Cargo features | run → choose → slow::value at client line 1 and engine line 9 |
| Client manifest adds accelerate to default features | Same first hop, second hop at engine line 7 to fast::value. No route to the previous target |
| Change fast::value from 22 to 33 | Updated structural source before a new verified generation |
| Malformed lockfile or unknown default feature | No paths or excerpts during repeated checks. Correction restored the selected route |
| Stalled export, edit only Cargo.lock, then disconnect | The first process group exited after the edit and the replacement exited on EOF |
| Restart with the real analyzer | Fresh verified generation and unchanged structural peer response |

The stall control substitutes a local sleeping executable for the export
only during cancellation checks. The final replay deliberately pointed
the inherited Cargo target directory into the temporary checkout. Neither
project acquired a target directory. The driver verified identical schemas
and orientation across trusted and ordinary sessions. The instructions
still cost 26 extra o200k_base tokens in a trusted session and zero in
the ordinary one. Rust adds no language-specific instructions.

| Save to first observation on the local dependency | Run 1 | Run 2 |
| --- | ---: | ---: |
| Structural source | 91.1 ms | 92.0 ms |
| Verified path | 3,944.1 ms | 4,057.7 ms |

The driver polls source first and then paths. These are two observations
on a small fixture, with concurrent work on the machine. Both source
reads finished within 100 ms. Rust path freshness still takes
seconds. Measure export, decoder and hierarchy time separately before
changing the worker lifecycle.

## Regression controls

- The [fixed Rust replay](NATIVE-0.9-16.md) matched all eight recorded
  files, including 88 default paths. The [feature trial](NATIVE-0.9-23.md)
  reported 11 and 22, rejected an invalid selection, discarded a late
  reply and recovered cleanly.
- The [installed Go replay](NATIVE-0.9-26.md) passed, including failure
  recovery and disconnect. The [Go comparison](NATIVE-0.9-21.md)
  matched six files with 1,122 verified paths versus 773 on v0.8.0.
- The [Roslyn control](NATIVE-0.9-22.md) matched 15 inputs after a clean
  load and rejected a stale import hash.
- Ruff and strict mypy passed. The full Python suite passed 3,149 tests
  with 20 skips and one AnyIO pytest deprecation warning.

## Reproduce

Use the trusted, offline cycle 9 corpus, installed Rust grammar, worktree
environment with events and cached wheel dependencies. The run used macOS
arm64, Python 3.14.4, rust-analyzer and Rust 1.92.0, Node 26.13.0,
@scip-code/scip 0.10.0 and @bufbuild/protobuf 2.17.0. The process group
check requires POSIX. The driver copies the analyzer into the temporary
Synapse data root under bin/rust-analyzer and both decoder packages under
scip/node_modules. Cargo, rustc and node come from the trusted host PATH.

```sh
umask 077
b="$PWD/.ai/cycle27"
d="$PWD/.ai/cycle09"
mkdir -p "$b"
export CARGO_HOME="$d/cargo" CARGO_NET_OFFLINE=true RUSTUP_TOOLCHAIN=stable
export CARGO_TARGET_DIR="$b/target" CARGO_BUILD_JOBS=4
export CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
export DYLD_LIBRARY_PATH="$(rustc --print sysroot)/lib"
uv build --offline --wheel --out-dir "$b/dist"
uv venv --offline --python .venv/bin/python "$b/venv"
uv pip install --offline --python "$b/venv/bin/python" "$b"/dist/*.whl watchfiles
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native27 \
  "$b/venv/bin/python" "$d/bin/rust-analyzer" "$d/batch" "$d/crates/matchit-0.8.4"
```

## Decision

Use the same rollout for [C# with Roslyn](../NEXT.md#09-cycle-28--roslyn-call-evidence).
First verify actual invocations and their callers. Keep mixed roots,
tool distribution, external dependencies, arbitrary build-script inputs,
other targets and large-tree inventory cost open. This trial assumes
stable external tools and caches. It does not evaluate agent adoption
or prove that an arbitrary Rust project compiles.
