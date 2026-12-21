# 0.9 cycle 56 · Host provisioning

**Reuse the developer's toolchains. Distribute the missing adapter
components separately.** All five runtimes or SDKs were available on
this development host. Starting the installed server against an empty
Synapse data directory still left every family structural. Restoring
compatible helpers and restarting recovered verified paths in all
five projects with explicit trust.

## What was already present

This is one macOS arm64 host with development caches. The
[cycle 51 wheel](NATIVE-0.9-55.md#installed-setup) contains the Python
integration and no external helper binaries, DLLs or JavaScript drivers.
It still reports 0.8.0. No project setup command should infer a trust
grant from tool availability.

The table reports logical file sizes from the staged copies in the
[offline replay](native56.py). It excludes installed SDKs, caches,
grammars, workspace indexes and filesystem allocation overhead.

| Family | Available on this host | Additional files in the tested layout | MiB |
| --- | --- | --- | ---: |
| Go | Go 1.26.2, cached x/tools v0.53.0 | Synapse-built `bin/synapse-go`, native darwin/arm64 | 6.69 |
| Rust | Cargo and rustc 1.92.0, rust-src, Node 26.13.0 | External rust-analyzer 1.92.0 (36.34), Node decoder packages @scip-code/scip 0.10.0 and @bufbuild/protobuf 2.17.0 (2.06) | 38.40 |
| C# | .NET SDK 11.0.100 with C# compiler | Synapse-built `roslyn/` output targeting net11.0 with Roslyn Workspaces 5.9.0, Locator 1.11.2 and build hosts | 25.32 |
| TS and TSX | Node 26.13.0 | Synapse `calls.cjs` (9,520 bytes) plus TypeScript 6.0.3 | 23.23 |
| Python | Server Python 3.14.4 and Node | Pyright 1.1.414 package including language server | 18.56 |

Total staged content was **112.19 MiB** across all five. This measures
the local footprint of all five sets together. Archive sizes will differ.
The host also had SDKs 9 and 10. Building a net9.0 application and
running the net11.0 helper have different prerequisites.

### Host checks outside a project

- Go and .NET reported their SDK versions. Both Synapse helpers
  rebuilt offline using the developer's existing caches and returned
  the expected `--info` protocols. Repeating with empty module and
  NuGet caches failed at x/tools and four NuGet dependencies respectively.
  The replay below used the original pinned outputs. Matching protocol
  strings do not imply identical builds or feature coverage, as the
  [C# signature change](NATIVE-0.9-46.md) illustrates.
- `rust-analyzer` on PATH was a rustup proxy. Its version probe failed
  because the selected toolchain lacked the component. The
  [offline standard library check](NATIVE-0.9-43.md#offline-check)
  also failed on a missing rand package in the default Cargo home.
  The successful replay used the external analyzer and prepared
  cycle 43 registry. Check actual SCIP and configuration support,
  decoder imports, host target and offline metadata separately.
- Neither tsc nor Pyright was on PATH. The active global npm directory
  lacked TypeScript, Pyright and both decoder packages. Node resolution
  from the probe directory also failed for those four packages.
  The staged TypeScript driver reported `synapse-typescript/discover/1 6.0.3`
  and the staged Pyright CLI reported 1.1.414. This did not search
  editors, other Node installations or user projects.

These host checks do not establish which SDK a project selects,
restore state, dependency coverage, capture eligibility or call accuracy.
The [selector](../../src/synapse/core/watch/project.py) still requires
one recognized manifest and an exact host grant. The existing small
TypeScript probe takes project input. C# checks restore assets and
Python checks project configuration. Keep those checks inside the
trusted project boundary.

## Installed replay

The [driver](native56.py) reused the [cycle 34 fixtures](native34.py).
Each state launched five new stdio servers with the same installed
wheel and the same five prepared roots. It requested the first positive
and first negative label per family, checked handles across launches,
both tool names, handshake, path scope and direct-call scoring.

| State | Grant | Structural sessions | Verified sessions | Positive direct hits | Negative direct hits |
| --- | --- | ---: | ---: | ---: | ---: |
| Empty host directory at start | Exact | 5 | 0 | 3/5 | 0/5 |
| Incompatible copies | Exact | 5 | 0 | 3/5 | 0/5 |
| Restored copies | None | 5 | 0 | 3/5 | 0/5 |
| Restored copies | Exact | 0 | 5 | 5/5 | 0/5 |

Incompatible inputs were a Go protocol mismatch, a Rust command without
SCIP support, an invalid Roslyn assembly, a legacy TS handshake and a
Pyright package version mismatch. These were synthetic faults in
disposable copies. The driver replaced just the five broken files
between sessions. A pre-existing unrelated file in bin kept its bytes.
This checks controlled replacement. It provides no guarantee about
interrupted installs, concurrently running servers or user-modified
managed files.

The three structural states found the same Go, C# and Python pairs.
The verified C# negative hit the depth bound. It rules out a scored
direct hit only. The separate full replay matched all 158 ordered
cycle 55 rows, including 131/136 verified pairs and 75/136 structural
pairs. It used the same original artifacts as cycle 55.

## Distribution decision

1. Reuse trusted host SDKs, runtimes and caches. Probe from a
   host-controlled directory. Only consider existing standalone tools
   or packages after validating location, capabilities and version.
   Keep the current fixed helper locations until discovery has passed
   the [next experiment](../NEXT.md#09-cycle-57--host-tool-discovery).
2. Supply Synapse-owned Go and Roslyn builds and the small TS script
   per family. Prefer prebuilt artifacts to relying on populated build
   caches. Offer missing third-party components separately, subject to
   platform and redistribution review. Keep acquisition explicit and
   outside indexing and navigation. No analyzer choice belongs in MCP.
3. On upgrade, stage and verify a compatible set before activation.
   Keep an ownership record and the previous working set. Refuse to
   overwrite unknown or locally edited files. Recheck on server restart.
   These are proposed installer requirements. No installer shipped here.

## Language Service after idle eviction

The [burst test](bursts56.py) reused the [cycle 55](NATIVE-0.9-55.md#typescript-process-and-program-reuse)
TypeScript 6.0.3 fixture. It measured Python-to-worker round trips
without a watcher, MCP or graph publication. Both modes used identical
Node transport. Each trial ran fresh programs first, then the service
with invalidation. Each mode ran blue → green → blue → green twice,
waiting for the two-second idle timer to reap the process after each
burst. The second burst had to start a new process. Three trials ran
twice. The first run had three fresh process starts over a second.
The repeat ran separately. Both runs are included.

| Sample | New program in resident Node | Language Service | Faster service samples |
| --- | ---: | ---: | ---: |
| First round trip per burst | 483 ms | 511 ms | 5/12 |
| Subsequent round trips | 324 ms | 222 ms | 33/36 |
| Sum of four round trips | 1,448 ms | 1,126 ms | 11/12 |
| JS heap after four requests | 102 MiB | 138 MiB | |
| RSS after four requests | 560 MiB | 459 MiB | |

Time columns are pooled medians. Comparisons pair the same burst and
position. All 96 responses matched fresh reference evidence. All 24
process groups exited after idle. The timing excludes GC sampling and
idle waits. Heap and RSS are post-GC snapshots. The fresh worker's heap
at four requests differed from the eight-save experiment, so avoid
using either delta as a memory ceiling.

For an isolated edit after eviction there was no consistent win.
The service reduced median four-request time by 22%. Keep it a
candidate for active roots with complete captures. Before rollout,
compare a shared worker limit and idle eviction against the current
one-shot helper across concurrent roots, long pauses and bursts.
Measure peak memory, cancellation and save-to-path time. The two-second
timer is a test setting. Keep [selective discovery](NATIVE-0.9-54.md)
on fresh programs.

## Reproduction

Use the [cycle 55 fixtures and exports](NATIVE-0.9-55.md#reproduction)
in an isolated shell on macOS, with the same trusted caches. Change
the output directory to cycle56. Use the normal Cargo home for the
separate host probe before setting the prepared Cargo home. Local
copies supply the experiment. No downloads or global changes are needed.

```sh
set -eu
umask 077
cache="$PWD/.ai"
b="$cache/cycle56"
mkdir -p "$b/offline" "$b/empty-go" "$b/empty-nuget"
export SYNAPSE_DATA_DIR="$b/data" SYNAPSE_NO_IGNORE_BOOTSTRAP=1
export SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1
export DOTNET_NOLOGO=1 MSBUILDDISABLENODEREUSE=1 GOPROXY=off GOSUMDB=off
export RUSTUP_TOOLCHAIN=stable CARGO_NET_OFFLINE=true CARGO_BUILD_JOBS=4
export CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
export CARGO_HOME="$cache/cycle43/complete" CARGO_TARGET_DIR="$b/full-target"
export DYLD_LIBRARY_PATH="$(rustc --print sysroot)/lib" NODE_COMPILE_CACHE="$b/node-cache"
py="$cache/cycle51/venv/bin/python"
helper="$cache/cycle46/csharp/out/bin/RoslynProject/release"
replay() {
  module="$1"
  shift
  uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m "research.navigation.$module" "$@"
}
replay native34 "$cache" "$py" "$helper" >"$b/control34.log" 2>&1
export CARGO_TARGET_DIR="$b/provision-target"
replay native56 "$cache" >"$b/control56.log" 2>&1
replay bursts56 "$cache" >"$b/bursts.log"
replay bursts56 "$cache" >"$b/repeat.log"
export GOTOOLCHAIN=local
(cd backends/go && go build -mod=readonly -o "$b/synapse-go" .)
"$b/synapse-go" --info
dotnet build backends/roslyn-project -c Release --artifacts-path "$b/cached" \
  --source "$b/offline" -warnaserror
dotnet "$b/cached/bin/RoslynProject/release/RoslynProject.dll" --info
# Both isolated builds are expected to fail on this host.
if (cd backends/go && GOMODCACHE="$b/empty-go" go build -mod=readonly -o "$b/empty-bin" .)
then echo "Go built with an empty module cache"
fi
if NUGET_PACKAGES="$b/empty-nuget" dotnet build backends/roslyn-project -c Release \
  --artifacts-path "$b/empty" --source "$b/offline" -warnaserror
then echo "Roslyn built with an empty package cache"
fi
```

Burst rows give trial, mode, burst, four elapsed times in ms, JS heap
and RSS in MiB. The [cycle 55 row digest](NATIVE-0.9-55.md#reproduction)
still matches. The focused suites passed 193 tests with one AnyIO pytest
deprecation warning. Ruff and strict mypy passed on the three drivers.
