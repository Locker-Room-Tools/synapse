# 0.9 cycle 57 · Host tool discovery

**Trusted external tools matched all 64 fixed-layout scores.** The
[research launcher](host57.py) reused rust-analyzer and TypeScript from
two existing host-controlled caches. Using both in place avoided a
second copy of 59.56 MiB of files. The normal server still selects
the [fixed layout](NATIVE-0.9-56.md). No MCP parameter, tool or
installation setting changed.

## What was available

The macOS arm64 host ran Python 3.14.4, Node 26.13.0 and Rust 1.92.0.
From outside the test projects, the rust-analyzer command resolved
to a rustup proxy. Both its version probe and `rustup which rust-analyzer`
failed with auto-install disabled. The stable sysroot lacked the
binary. The active global npm directory lacked the TypeScript compiler.
These checks cover this host's active toolchains only.

| Family | External copy used for the positive arm | Logical bytes reused | Still supplied separately |
| --- | --- | ---: | --- |
| Rust | Cycle 9 rust-analyzer 1.92.0 (ded5c06c 2025-12-08) | 38,102,512 | Node, SCIP decoder packages, Cargo, rustc, rust-src and the prepared offline registry |
| TypeScript | Cycle 31 npm package typescript 6.0.3 | 24,346,827 | Node and the Synapse calls.cjs driver |

The size estimate sums existing files. It does not measure download
size, installed prevalence or RAM. Hosts without compatible tools
still need a provisioning path. Keep [version comparisons](../ROADMAP.md#typescript-version-comparison)
separate. This cycle did not run another TypeScript compiler.

## Selection boundary

The [private factories](../../src/synapse/core/watch/project.py) now
take the Rust decoder and TypeScript compiler locations explicitly.
Ordinary callers pass the original paths. The new wheel contained
the same package files as cycle 51. Only the Python project selector
changed under synapse/. Wheel SHA-256 was
`169b11d92515d596a45788ae8b85394c0e5e1f91101e8b593a44377ac7584cea`.
The development build still reports 0.8.0.

The [driver](native57.py) launches this wheel with isolated Python.
The external arm substitutes the selector at the stdio entry point.
The launcher reads an ordered list of host-approved executable or npm
directories supplied by the harness. It never searches the checkout
or runs a package manager. Directory approval and the canonical
workspace grant are separate requirements. The prototype is limited
to these two families and one recognized manifest.

- Reject relative paths, paths inside the checkout and noncanonical
  files before calling a factory. This also excludes symlinked tools
  in otherwise legitimate installations. A host would need to supply
  the actual verified location.
- Rust uses the existing version, SCIP command, configuration, decoder
  and toolchain probes. Accept only the known analyzer build for this
  experiment. An approved executable can run a version or capability
  probe before a mismatch is known.
- TypeScript requires the expected package name and version before
  loading the compiler. The existing helper checks the loaded version
  and project contract. Keep the helper and SCIP decoder in the host
  data directory.
- The first compatible candidate wins. All rejected or missing
  candidates leave structural navigation available. The list is a
  research input. The public server does not read it.

## Installed replay

Each family ran nine fresh server sessions against the same disposable
root. The [frozen manifest](coverage34.tsv) provided the handles' target
locations. The [scorer](native34.py) resolved handles through orient,
checked them against the index and required the same handles on restart.
A verified hit required one backend hop at a labelled file, line and
byte column. The comparison used ordered case scores. Generation IDs
and pending polls can differ.

| State | Expected path scope | Rust positives | TS positives |
| --- | --- | ---: | ---: |
| Fixed location empty, grant present | Structural | 4/46 | 2/14 |
| Approved external directory, no grant | Structural | 4/46 | 2/14 |
| Absent directory | Structural | 4/46 | 2/14 |
| Project shadow and link to it | Structural | 4/46 | 2/14 |
| Shadow, link, conflicting version, compatible external tool | Verified | 46/46 | 9/14 |
| Restart with conflicting version alone | Structural | 4/46 | 2/14 |
| Restart with compatible external tool alone | Verified | 46/46 | 9/14 |
| Same tools copied into fixed locations | Verified | 46/46 | 9/14 |
| Fixed locations populated, no grant | Structural | 4/46 | 2/14 |

The two negatives per family scored no direct hit in every session.
One Rust negative reached the depth limit. The five TypeScript misses
are the [member dispatch cases](NATIVE-0.9-37.md). Across 48 matchit
and 16 codec cases the external and fixed arms had identical outcomes.
The independent [five-family replay](NATIVE-0.9-55.md#ordered-controls)
also matched the 158 cycle 56 control rows.

The synthetic Rust conflict advertised a different version and accepted
help probes. Any other use would write a marker. The synthetic TS
package declared 6.0.2 and would write the marker on load. The two
checkout tools would also write it on execution. No marker appeared.
[Focused tests](test_native57.py) additionally check parent grants,
competing manifests, directory aliases and file links before probes.

## Limits and next step

This assumes stable host-owned directories, runtimes and dependencies.
Canonical path checks alone cannot protect a running server against
later file replacement. The incompatible restart changed the eligible
directory between launches. It did not replace a live executable.
[Cycle 58](../NEXT.md#09-cycle-58--tool-replacement-during-a-session)
will compare running and restarted sessions before changing defaults.
Automatic discovery on arbitrary PATH entries, Windows layouts, TSX
and large-project discovery under the new launcher remain untested.

## Reproduction

Use the trusted caches, toolchains and offline prerequisites from
[cycle 56](NATIVE-0.9-56.md#reproduction). Start in the worktree root
with the development environment installed. Run tests outside the
subshell so the replay's ignore configuration stays isolated.

```sh
(
  set -eu
  umask 077
  cache="$PWD/.ai"
  b="$cache/cycle57"
  mkdir -p "$b"
  uv build --offline --wheel --out-dir "$b/dist"
  uv venv --offline --python .venv/bin/python "$b/venv"
  py="$b/venv/bin/python"
  uv pip install --offline --python "$py" "$b"/dist/*.whl watchfiles
  export RUSTUP_TOOLCHAIN=stable RUSTUP_AUTO_INSTALL=0 CARGO_NET_OFFLINE=true
  (
    cd "$b"
    rustup which rust-analyzer || true
    rust-analyzer --version || true
    ls -l "$(rustc --print sysroot)/bin/rust-analyzer" || true
    ls -l "$(npm_config_offline=true npm root -g)/typescript/lib/typescript.js" || true
  )
  export SYNAPSE_DATA_DIR="$b/data" SYNAPSE_NO_IGNORE_BOOTSTRAP=1
  export SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
  export CARGO_HOME="$cache/cycle43/complete" CARGO_TARGET_DIR="$b/full-target"
  export CARGO_BUILD_JOBS=4 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
  export DYLD_LIBRARY_PATH="$(rustc --print sysroot)/lib" NODE_COMPILE_CACHE="$b/node-cache"
  export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1
  export DOTNET_NOLOGO=1 MSBUILDDISABLENODEREUSE=1 GOPROXY=off GOSUMDB=off
  helper="$cache/cycle46/csharp/out/bin/RoslynProject/release"
  uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m research.navigation.native34 \
    "$cache" "$py" "$helper" >"$b/control34.log" 2>&1
  grep -E '^case|^limit| batch | bound labelled sites ' "$b/control34.log" | shasum -a 256
  export CARGO_TARGET_DIR="$b/external-target"
  uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m research.navigation.native57 "$cache"
)
.venv/bin/python -m pytest -q tests research/navigation
```

The [cycle 55 row digest](NATIVE-0.9-55.md#reproduction) still matches.
Ruff and strict mypy passed on the six changed Python files.
The focused run passed 195 tests. The full run passed 3,262 tests
with 20 skips and one AnyIO pytest deprecation warning.
