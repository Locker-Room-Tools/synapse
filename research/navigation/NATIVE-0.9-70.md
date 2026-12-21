# 0.9 cycle 70 · Rust build membership

**Decision.** Leave Rust file membership unknown. A function compiled
through `include!` was callable from a separate binary in all eight
builds. Its file was absent from every rust-analyzer SCIP export.
Treating the document list as exhaustive would return a false
`outside-build` for this caller.

## File comparison

The [replay](native70.py) built a dependency-free library offline with
Rust and rust-analyzer 1.92.0 on aarch64-apple-darwin. The host target,
default features, debug assertions and disabled test configuration
matched the installed selector. Only the default feature list changed.
The experiment used a fresh Cargo target directory for each build and
read the first dependency rule from rustc's explicit dep-info output.
It observed the decoded documents at the [SCIP reader](../../src/synapse/core/semantics/rust_scip.py)
in the existing producer. All eight Rust sources were in the watch
inventory in both states.

| File under src | Purpose | rustc | SCIP document |
| --- | --- | --- | --- |
| lib.rs | Library root with a direct call | Yes | Yes |
| leaf.rs | Shared target | Yes | Yes |
| quiet.rs | Selected module with no calls | Yes | Yes |
| empty.rs | Empty module | Yes | Yes |
| extra.rs | Conditional caller | Only with extra | Only with extra |
| tests.rs | Test-only module | No | No |
| unused.rs | Undeclared module | No | No |
| included.rs | Function from `include!("included.rs")` | Yes | No |

Dependency files can contain inputs other than compiled Rust code.
To check the disputed file directly, the replay linked a second
program against each resulting rlib. It called `membership::included_call()`
and checked the value 42. With the extra feature enabled, it also
called `membership::extra::optional_call()` and checked the same result.
Both functions call `crate::leaf::answer()`.

The [cycle 44 controls](NATIVE-0.9-44.md) supplied four isolated host
states. Counts below cover workspace source files only.

| Host | extra off, rustc / SCIP | extra on, rustc / SCIP |
| --- | ---: | ---: |
| Missing rust-src | 5 / 4 | 6 / 5 |
| Original incomplete registry | 5 / 4 | 6 / 5 |
| Only the moto-rt index entry withheld | 5 / 4 | 6 / 5 |
| Matching sources and complete metadata | 5 / 4 | 6 / 5 |

## Installed path behavior

Each host started a trusted session from the wheel with the two
default tools. The same handles survived the following sequence.
Only Cargo.toml changed. All source bytes matched at the end.

| State | Entry to answer | Optional caller to answer |
| --- | --- | --- |
| Initial | Found on line 9 | `not-found` |
| Enable extra | Found on line 9 | Found on line 1 |
| Invalid default feature | Withheld | Withheld |
| Restore original manifest | Found on line 9 | `not-found` |

The replay checked withdrawal immediately after the invalid edit
and again after frozen Cargo metadata rejected the missing feature.
Source inspection stayed available. Each host produced three distinct
successful generations. In each, the quiet, orphan, test-only and
included callers all returned `not-found` without path evidence or
file exclusion. This miss leaves reachability open. A consumer can
inspect a caller's source even if the verified path is unavailable.

The [matchit replay](native43.py) recovered six library sites after
metadata repair. The [broader control](native44.py) verified all 32
memchr and 56 matchit historical routes in every host state. With
matching sources and complete metadata it matched 357 of 671 memchr
sites and all 82 matchit sites. A route can remain verified through
one call even when another site is missing.

The full test and navigation suite passed 3,289 tests with 20 skips
and one AnyIO pytest deprecation warning. Ruff and strict mypy passed.

## Scope

Keep compiler dependency generation and execution of the fixture in
research. No new builds run during navigation. No change to the Rust
adapter, MCP schema or structural index. A future source of membership
must account for compiled files missing from the document list and
match the same build and generation. This experiment makes no claim
about other analyzer releases or targets.

[Cycle 71](NATIVE-0.9-71.md) compared Pyright's open documents with
the targets of local imports.

## Reproduction

Use macOS arm64 with Python 3.14.4, Node 26.13.0, local grammars,
the pinned tools and [cycle 44 caches](NATIVE-0.9-44.md#reproduction).
Keep assertions enabled. The temporary cache links let the older
control use this wheel while preserving its original installation.

```sh
(
  set -eu
  umask 077
  b=$(mktemp -d "$PWD/.ai/cycle70.XXXXXX")
  py="$b/venv/bin/python"
  export RUSTUP_TOOLCHAIN=stable CARGO_NET_OFFLINE=true CARGO_BUILD_JOBS=4
  export CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0 RUSTUP_AUTO_INSTALL=0
  export DYLD_LIBRARY_PATH="$(rustc --print sysroot)/lib"
  export SYNAPSE_NO_IGNORE_BOOTSTRAP=1 SYNAPSE_DATA_DIR="$b/data"
  export SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
  export CARGO_HOME="$PWD/.ai/cycle43/complete" CARGO_TARGET_DIR="$b/target"
  export PATH="$(rustc --print sysroot)/bin:$PATH"
  uv build --offline --wheel --out-dir "$b/dist"
  uv venv --offline --python .venv/bin/python "$b/venv"
  uv pip install --offline --python "$py" "$b"/dist/*.whl watchfiles > "$b/install.log" 2>&1
  uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m research.navigation.native70 "$b"
  SYNAPSE_SHARED_WATCH=0 SYNAPSE_WATCH_EVENTS=0 uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m research.navigation.native43 "$PWD/.ai"
  cache=$(mktemp -d "$b/controls.XXXXXX")
  for n in 09 13 43; do ln -s "$PWD/.ai/cycle$n" "$cache/cycle$n"; done
  mkdir "$cache/cycle42"
  ln -s "$b/venv" "$cache/cycle42/venv"
  SYNAPSE_SHARED_WATCH=0 SYNAPSE_WATCH_EVENTS=0 uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m research.navigation.native44 "$cache"
)
.venv/bin/python -m pytest -q tests research/navigation
.venv/bin/python -m mypy --strict src tests
```
