# 0.9 cycle 55 · Installed backend readiness

**All five prepared projects passed the installed controls.** Only
uuid and matchit selected an analyzer in their original layouts.
Provisioning and project selection remain release work. On TypeScript
6.0.3 the Language Service reduced warm save-to-path latency by **26%**
against a compiler already running in Node. Keep the existing one-shot
helper in the wheel experiment.

## Installed setup

The [replay](native34.py) used one non-editable cycle 51 development
wheel on macOS arm64 with Python 3.14.4 and watchfiles. Its package
version is still 0.8.0. Wheel SHA-256 was
`d9f2a80cecd71950ee46e71d1ef2401bd84d6d953fadb0dd0018ac9a537559c5`.
All 117 packaged Python modules matched both the installed files and
the worktree byte for byte. The structural control used this same
build without a grant. This comparison does not measure a release upgrade.

Each [stdio session](native26.py) ran the installed interpreter with
`-I -m synapse serve --workspace` and checked the handshake and both
default tools. The host set `SYNAPSE_TRUSTED_WORKSPACE` to the canonical
absolute path of each trusted root. It supplied helpers outside the
checkout under `SYNAPSE_DATA_DIR`. The wheel alone supplies none of
these toolchains. Use [trusted fixtures](../../docs/installation.md#trusted-projects-in-the-09-development-build)
because project evaluation can run code. Node was 26.13.0.

| Family | External tools and selected build | Project used for scoring |
| --- | --- | --- |
| Go | `bin/synapse-go` protocol 1, Go 1.26.2, x/tools v0.53.0, darwin/arm64, no extra tags, offline modules | google/uuid v1.6.0 with root go.mod |
| Rust | `bin/rust-analyzer`, rustc and Cargo 1.92.0, matching rust-src and offline registry, Node with @scip-code/scip 0.10.0 and @bufbuild/protobuf 2.17.0 under scip/node_modules | matchit 0.8.4 with Cargo.toml and lockfile, host target, default features, debug assertions, no tests or procedural macro expansion |
| C# | `roslyn/RoslynProject.dll` from cycle 46, SDK 11.0.100, Roslyn 5.9.0, MSBuild Locator 1.11.2, Debug | Serilog 4.2.0 library and props, one root csproj targeting net9.0, restored offline before launch |
| TS and TSX | Node, `typescript/calls.cjs` protocol 2 and adjacent node_modules/typescript 6.0.3 | @jridgewell/sourcemap-codec 1.6.0 sources with strict root tsconfig.json and host declaration. Separate mixed TSX fixtures below |
| Python | Node, Pyright 1.1.414 under `pyright/`, server interpreter and stable external packages | idna 3.18 with root pyrightconfig.json for Python 3.14 basic mode |

The [selector](../../src/synapse/core/watch/project.py) requires a single
recognized regular root manifest. All six layout controls stayed
structural. These were the original Serilog tree, its unrestored
library, the two unconfigured package distributions, the codec with
the cycle 31 dependency tree and idna with a local venv. The last two
packages came from distributions, so this says nothing about their
upstream development checkouts. TS can accept declaration packages
under the [documented capture limits](../../docs/installation.md#trusted-projects-in-the-09-development-build).

An additional manual check combined the uuid copy with the
[TSX fixture](native51.py) and provisioned both helpers. With a fresh
trusted session per state, go.mod alone selected a provider but left
the TSX path structural. Adding tsconfig.json gave the ordinary
handshake and structural scope for render → blue. Removing go.mod
enabled verified scope for the same query. This checked routing only.

## Ordered controls

All **158 comparison rows** matched cycle 51 in order. The
[fixed labels](coverage34.tsv) supplied 136 direct pairs and ten
negatives. The remaining rows describe two depth limits and ten batch
and site summaries. The [cycle 34 scoring rules](NATIVE-0.9-34.md#paired-mcp-results)
require a single hop at a labelled location. Site counts come from
a separate provider and binding check in the worktree.

| Project | Structural pairs | Verified pairs | Bound labelled sites | Negative pairs without direct hits, both arms |
| --- | ---: | ---: | ---: | ---: |
| uuid | 44/48 | 48/48 | 51/51 | 2/2 |
| matchit | 4/46 | 46/46 | 82/82 | 2/2 |
| Serilog | 11/14 | 14/14 | 23/23 | 2/2 |
| codec | 2/14 | 9/14 | 40/46 | 2/2 |
| idna | 14/14 | 14/14 | 19/19 | 2/2 |
| Total | 75/136 | 131/136 | 215/221 | 10/10 |

The Rust and C# negative searches each hit a depth limit. Neither
establishes absence of a longer path. All five missed pairs involve
six TypeScript member sites. [Cycle 37](NATIVE-0.9-37.md) demonstrated
that the same selected declarations can lead to different method
bodies at runtime. Keep those calls unverified. These known endpoints
overweight Rust and Go and do not measure free-start task success.

## Fresh installed edit checks

The individual drivers separately checked missing helpers and recovery
after an invalid edit. Each also exercised a structural peer. During
failed analysis, previously verified paths were withheld. Matching
queries could not silently switch to structural evidence.

| Driver | Checks repeated with the same wheel |
| --- | --- |
| [Go](native26.py) | Module rename, source edit, invalid code and repair, stalled description cancelled on disconnect |
| [Rust](native27.py) | Missing decoder, manifest-only dependency switch, invalid lock and feature, blocked export cancelled |
| [C#](native29.py) | Ambiguous entry point, factory type edit, optional props, document membership, failed import and missing assets without automatic restore |
| [TS](native31.py) | Barrel, inherited configuration and package redirects, broken config and repair, nearer candidate addition and removal |
| [TSX](native51.py) | Whole capture and selective reads, blue → green → unknown name → blue, source visible on failure, four exclusions per valid state |
| [Python](native33.py) | Mixed manifests, alias, stub, search path, failed import and temporary local environment |

## TypeScript process and program reuse

[Cycle 53](NATIVE-0.9-53.md#live-edits) changed both process lifetime
and program reuse. The [new driver](native55.py) inserts a resident
compiler control. It runs three trials in fixed order with a separate
data directory per arm. Each session starts at blue and alternates
green and blue four times. Each of the 72 saves had to expose the new
source and reach the expected verified path under a changed generation.

The active MCP session used the [in-memory monitor harness](native53.py).
A separate installed server supplied structural source. One-shot calls
used the existing TypeScriptCalls subprocess. The two resident arms
used the [same Node worker](service53.cjs), transport, compiler host,
diagnostics and call selection. One calls `ts.createProgram` on each
capture. The other reuses a Language Service with resolution invalidation.
Both compared files, calls, diagnostics and errors with fresh references.
The one-shot arm compared decoded batches. All used TS 6.0.3.

| Mode | First path | Producer p50 | Source p50 / p95 | Verified path p50 / p95 | JS heap / RSS MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| New Node and program | 693 | 472 | 73 / 83 | 525 / 576 | Exited |
| Resident Node, new program | 670 | 285 | 72 / 75 | 354 / 433 | 20.7 / 638 |
| Resident Language Service | 680 | 191 | 73 / 108 | 262 / 350 | 139.6 / 583 |

Times are milliseconds. First path is the median of three monitor starts
after orientation. Warm columns pool 24 saves per arm, using the median
and nearest-rank p95. Producer time includes transport and decoding.
Source and path times start at the same save. Post-GC memory is the
median of three samples taken after eight saves each.

- Process reuse with the research protocol saved 171 ms (32.6%).
  This includes changes in transport and runtime warmup.
- With process and transport held constant, the service saved another
  92 ms (25.9%). It won 23/24 ordered comparisons. The median paired
  difference was 102 ms. Percentages use differences of pooled medians.
- The combined reduction was 263 ms (50.1%). The first path showed
  no clear service advantage. Fixed ordering and the small synthetic
  project limit generalization. [Cycle 52](NATIVE-0.9-52.md#measurements)
  measured analysis inside warm Node on the real codec at 329 → 219 ms.
  That earlier result excludes watch and MCP latency.

The service retained about 119 MiB more JS heap per worker. RSS varied
and did not track heap size. The [lifecycle replay](native53.py) again
matched 51 snapshots and recovered after cancellation and crash.
[Selective discovery](native54.py) reproduced obsolete reads and two
failures per retained strategy. Keep fresh discovery. No production
change follows from the warm result. Only 6.0.3 was measured. Repeat
the [version comparison](../ROADMAP.md#typescript-version-comparison)
for every proposed update.

## Release priorities

1. **Host provisioning and updates.** Reproduce helper installation
   from an empty host directory in [cycle 56](../NEXT.md#09-cycle-56--host-provisioning).
   Keep trust explicit and selection automatic.
2. **Project selection.** Measure real mixed roots, nested projects,
   multiple build targets and local Python environments separately.
   Preserve structural navigation when scope is ambiguous.
3. **Freshness and resources.** Bound aggregate resident memory across
   roots before considering service reuse for complete captures. Keep
   structural refresh independent. Cross-platform behavior and long
   sessions remain unmeasured here.

## Reproduction

Use the trusted [cycle 51 setup](NATIVE-0.9-51.md#reproduction),
including its installed wheel and offline caches. Run from the
worktree root. Use the same compiler and machine for all three arms.

```sh
(
  set -eu
  umask 077
  cache="$PWD/.ai"
  b="$cache/cycle55"
  mkdir -p "$b"
  export SYNAPSE_DATA_DIR="$b/data" SYNAPSE_NO_IGNORE_BOOTSTRAP=1
  export SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
  export CARGO_HOME="$cache/cycle43/complete" CARGO_TARGET_DIR="$b/full-target"
  export RUSTUP_TOOLCHAIN=stable CARGO_NET_OFFLINE=true CARGO_BUILD_JOBS=4
  export CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
  export DYLD_LIBRARY_PATH="$(rustc --print sysroot)/lib" NODE_COMPILE_CACHE="$b/node-cache"
  export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1
  export DOTNET_NOLOGO=1 MSBUILDDISABLENODEREUSE=1 GOPROXY=off GOSUMDB=off
  py="$cache/cycle51/venv/bin/python"
  helper="$cache/cycle46/csharp/out/bin/RoslynProject/release"
  replay() {
    number="$1"
    shift
    uv run --offline --no-sync --with tiktoken==0.14.0 python -u \
      -m "research.navigation.native$number" "$@" >"$b/control$number.log" 2>&1
  }
  replay 34 "$cache" "$py" "$helper"
  replay 26 "$py" "$cache/cycle33/go/go-evidence" "$cache/cycle21/roots/uuid"
  export CARGO_TARGET_DIR="$b/target27"
  replay 27 "$py" "$cache/cycle09/bin/rust-analyzer" "$cache/cycle09/batch" \
    "$cache/cycle09/crates/matchit-0.8.4"
  replay 29 "$py" "$(command -v dotnet)" "$helper/RoslynProject.dll" \
    "$cache/cycle05/roots/serilog-4.2.0"
  replay 31 "$py" "$(command -v node)" "$cache/cycle31/tools/node_modules"
  replay 33 "$py" "$(command -v node)" "$cache/cycle32/tools/node_modules/pyright" \
    "$cache/cycle33/real/idna"
  for n in 51 55 53 54
  do
    replay "$n" "$cache"
  done
  for n in 51 55
  do
    grep -E '^case|^limit| batch | bound labelled sites ' \
      "$cache/cycle$n/control34.log" >"$b/rows$n"
  done
  test "$(wc -l <"$b/rows55")" -eq 158
  cmp "$b/rows51" "$b/rows55"
)
```

The last comparison needs the saved cycle 51 control log. With no
archived log, compare the 158 rows including newlines by SHA-256
`415947eb201a87a987e8323546dcaf3d9ea5b637917286ebfd8c38290f5e8ddf`.
Read the three numeric columns on each `worker/source/path ms` line
in control55.log. Group by the first word and pair by trial and edit.
The focused suites passed 190 tests with one AnyIO pytest deprecation
warning. Ruff, strict mypy and Node syntax checks passed.
