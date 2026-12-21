# 0.9 cycle 74 · Five-family regression check

The current wheel reproduced all **146 ordered outcomes** from
[cycle 64](NATIVE-0.9-64.md#independent-case-comparison) with fixed
tools and again with independently selected directories. All five
servers exposed edited source while their background workers were
blocked. None returned the previous verified path. No product code,
installation defaults or MCP parameters changed in this cycle.

## Path and site results

The [fixed replay](native34.py) compares a structural session without
a grant and a trusted session on the same wheel. Each hit needs the
expected caller, target and direct call in the labelled file and line.
Verified hops also require the UTF-8 byte column. The last column
counts physical locations checked separately against adapter output
and both endpoint IDs. A pair can have several sites.

| Prepared project | Structural pairs | Verified pairs | Bound sites |
| --- | ---: | ---: | ---: |
| Go · uuid | 44/48 | 48/48 | 51/51 |
| Rust · matchit | 4/46 | 46/46 | 82/82 |
| C# · Serilog | 11/14 | 14/14 | 23/23 |
| TypeScript · sourcemap-codec | 2/14 | 9/14 | 40/46 |
| Python · idna | 14/14 | 14/14 | 19/19 |
| Total | 75/136 | 131/136 | 215/221 |

Neither arm returned a path on the ten negative controls, two per
family. Verified traversal reached its depth limit on Rust
`normalize_params → denormalize_params` and C# `RenderMessage → Render`.
Both results remain partial. The five positive misses cover six
[member sites](NATIVE-0.9-37.md) where TypeScript can select the same
declaration across two builds that execute different methods.

Two fixed passes matched the baseline byte for byte after selecting
146 [case rows](coverage34.tsv), two depth reports and ten batch and
site summaries. SHA-256 of those 158 lines was
`415947eb201a87a987e8323546dcaf3d9ea5b637917286ebfd8c38290f5e8ddf`.
The [managed replay](native63.py) removed fixed helpers and invalidated
the other four active pointers in turn. It compared case identity and
score for all 146 rows. The site totals come from the fixed replay.
These are known endpoints, heavily weighted toward Go and Rust.
They measure neither free-start retrieval nor release-wide accuracy.

## Startup, edits and recovery

The [Rust and TSX](native61.py) and [three other families](native63.py)
checks passed both normally and with launch observation. Per pass,
21 sessions started with the expected verified path, 15 controls
started with structural source and 22 post-edit checks returned fresh
generations across activation and rollback. Missing tools, invalid
selections and missing grants stayed structural. The C# fixture also
changed generated files under `obj/Debug/net11.0` during evaluation.
The [six layout controls](NATIVE-0.9-55.md#installed-setup) still
started structural, including the original Serilog tree, its unrestored
library, two unconfigured distributions and the two dependency layouts.
A prepared root and provisioned helpers remain prerequisites.

The new [refresh replay](native74.py) uses a [Python audit hook](host74.py)
in the installed server. After one verified generation a warm orient
and path read launched no subprocess. A save then triggered a background
launch without another MCP request. The hook paused that launch before
execution, outside the project directory.

| Family | Paused command | Independent failure and recovery control |
| --- | --- | --- |
| Go | synapse-go --describe | [Invalid source and project changes](native26.py) |
| Rust | cargo metadata | [Invalid lockfile and feature](native27.py) |
| C# | dotnet RoslynProject.dll | [Missing import and restore assets](native29.py) |
| TS/TSX | node calls.cjs | [Configuration changes](native31.py) and [invalid TSX in both capture modes](native51.py) |
| Python | node langserver.index.js | [Failed import and local environment](native33.py) |

In each pause, path returned `unavailable` twice around a successful
read of the changed source and orientation with stable handles.
No request launched another process. Releasing the worker restored the
correct site and source with a different generation. Only
`synapse_orient` and `synapse_inspect` were exposed. The hook sees
Python subprocess launches in the server only. This check covers
ordering, with no latency or descendant process measurements.

## Release priorities

The following controls stay separate from the frozen denominator.

- **Go** — [seven excluded requests](NATIVE-0.9-67.md) retained
  `outside-build`. A nested module still needs a separately granted
  root. The [parent session](NATIVE-0.9-65.md) cannot route across projects.
- **Rust** — the prepared locked build recovered, but
  [SCIP can omit compiled files](NATIVE-0.9-70.md). Keep membership
  unknown and require matching offline dependencies and toolchain.
- **C#** — [Compile item changes](NATIVE-0.9-68.md) still switched
  document membership and all 16 Serilog outcomes matched. Existing
  restore assets and [one target](NATIVE-0.9-47.md) remain necessary.
  An inherited MSBuild setting can affect a build without a source edit.
- **TS/TSX** — [both capture strategies](NATIVE-0.9-69.md) distinguished
  an excluded start, via or end from a selected pair without a path.
  Keep linked packages and larger input sets separate from member dispatch.
- **Python** — the [reassignment replay](NATIVE-0.9-73.md) again moved
  from 19 correct and two wrong destinations to 18 correct and three
  withheld, including one valid conditional path. The idna score cannot
  establish freshness of [external environments](NATIVE-0.9-48.md).

Prioritize a possible stale answer over expanding the language list.
[Cycle 75](NATIVE-0.9-75.md) confirmed that a change above an otherwise
supported C# root could invalidate the selected overload without a local
edit. Keep provisioning, updates and mixed-root routing separate.
No implicit parent grant or restore.

## Reproduction

Use the [cycle 64 caches and control log](NATIVE-0.9-64.md#reproduction),
the cycle 66 and 72 comparison environments and local grammars. Run
only on trusted fixtures. The commands evaluate MSBuild projects and
execute fixture code. The run used macOS arm64, Python 3.14.4, Go 1.26.2,
Rust and rust-analyzer 1.92.0, .NET SDK 11.0.100, Node 26.13.0,
TypeScript 6.0.3 and Pyright 1.1.414. All 117 Python modules in the
development wheel (still versioned 0.8.0) matched the worktree.
Its SHA-256 was
`f451c40da7501995d8978f0fa580cae18915d65659cb0953ace1a3e490a8c9a5`.
Keep assertions enabled. The cycle 62 link supplies cycle 64 rows
to the historical comparison driver.

```sh
(
  set -eu
  umask 077
  b=$(mktemp -d "$PWD/.ai/cycle74.XXXXXX")
  py="$b/venv/bin/python"
  export SYNAPSE_DATA_DIR="$b/data" SYNAPSE_NO_IGNORE_BOOTSTRAP=1
  export SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
  export NODE_COMPILE_CACHE="$b/node-cache"
  export RUSTUP_TOOLCHAIN=stable RUSTUP_AUTO_INSTALL=0 CARGO_NET_OFFLINE=true
  export CARGO_HOME="$PWD/.ai/cycle43/complete" CARGO_TARGET_DIR="$b/full-target"
  export CARGO_BUILD_JOBS=4 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
  export DYLD_LIBRARY_PATH="$(rustc --print sysroot)/lib"
  export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1
  export DOTNET_NOLOGO=1 MSBUILDDISABLENODEREUSE=1 GOTOOLCHAIN=local GOWORK=off GOPROXY=off GOSUMDB=off
  helper="$b/csharp/out/bin/RoslynProject/release"
  replay_cycle() {
    module="research.navigation.native$1"
    shift
    uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m "$module" "$@"
  }
  cache="$b/cache"
  uv build --offline --wheel --out-dir "$b/dist"
  uv venv --offline --python .venv/bin/python "$b/venv"
  uv pip install --offline --python "$py" "$b"/dist/*.whl watchfiles > "$b/install.log" 2>&1
  mkdir -p "$b/csharp/offline"
  dotnet build backends/roslyn-project -c Release --artifacts-path "$b/csharp/out" --source "$b/csharp/offline" -warnaserror
  mkdir -p "$cache/cycle33/go"
  for n in 05 09 21 31 32; do ln -s "$PWD/.ai/cycle$n" "$cache/cycle$n"; done
  ln -s "$PWD/.ai/cycle33/real" "$cache/cycle33/real"
  ln -s "$b/venv" "$cache/cycle33/venv"
  ln -s "$PWD/.ai/cycle64" "$cache/cycle62"
  (cd backends/go && go build -mod=readonly -o "$cache/cycle33/go/go-evidence" .)
  replay_cycle 34 "$cache" "$py" "$helper" > "$b/fixed.log" 2>&1
  for name in .ai/cycle64/control34 "$b/fixed"; do
    grep -E '^case|^limit| batch | bound labelled sites ' "$name.log" | shasum -a 256
  done
  export CARGO_TARGET_DIR="$b/managed-target"
  replay_cycle 63 "$cache" "$py" "$helper" --installed > "$b/managed.log" 2>&1
  export CARGO_TARGET_DIR="$b/live-target"
  replay_cycle 61 "$cache" "$py" > "$b/live.log" 2>&1
  replay_cycle 61 "$cache" "$py" "$PWD/research/navigation/observe62.py" > "$b/observed.log" 2>&1
  REPLAY_OBSERVE_ONLY=1 replay_cycle 63 "$cache" "$py" "$helper" > "$b/traced.log" 2>&1
  export CARGO_TARGET_DIR="$b/edit-target"
  replay_cycle 26 "$py" "$cache/cycle33/go/go-evidence" "$cache/cycle21/roots/uuid"
  replay_cycle 27 "$py" "$cache/cycle09/bin/rust-analyzer" "$cache/cycle09/batch" "$cache/cycle09/crates/matchit-0.8.4"
  replay_cycle 29 "$py" "$(command -v dotnet)" "$helper/RoslynProject.dll" "$cache/cycle05/roots/serilog-4.2.0"
  replay_cycle 31 "$py" "$(command -v node)" "$cache/cycle31/tools/node_modules" --membership
  replay_cycle 33 "$py" "$(command -v node)" "$cache/cycle32/tools/node_modules/pyright" "$cache/cycle33/real/idna"
  replay_cycle 73 "$b"
  git show 7e2f74c:backends/typescript/calls.cjs > "$b/old.cjs"
  replay_cycle 69 "$b"
  replay_cycle 68 "$b" "$PWD/.ai/cycle46/csharp/out/bin/RoslynProject/release"
  replay_cycle 67 "$cache" "$PWD/.ai/cycle64/venv/bin/python" "$PWD/.ai/cycle66/venv/bin/python" "$py"
  mkdir -p "$cache/cycle51"
  ln -s "$b/venv" "$cache/cycle51/venv"
  replay_cycle 51 "$cache"
  replay_cycle 74 "$b"
)
.venv/bin/python -m pytest -q tests research/navigation
```

The suite passed 3,296 tests with 20 skips and one AnyIO pytest
deprecation warning. Ruff and strict mypy passed on the source,
tests and changed replay scripts.
