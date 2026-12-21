# 0.9 cycle 63 · Remaining tool families

**Go, Roslyn and Pyright can each run from a separate read-only
installation.** Six live servers kept their original tool paths across
two edits and a rollback. All twelve checks returned the new source
and a fresh generation. The Roslyn startup handshake alone missed a
required DLL.

The [research launcher](host63.py) used the [cycle 62 wheel](NATIVE-0.9-62.md),
its active-file reader and its existing provider factories. It replaced
the startup selector only in the experimental processes. The installed
default still uses fixed paths for these three families. Staging remained
offline. Every MCP session exposed exactly orient and inspect.

## Installation boundary

The [driver](native63.py) staged two copies of each approved helper under
`managed/<family>/v1` and `v2` beside working fixed installations. The
entries below are relative to each selected directory. File counts cover
the tested copies. They do not establish the smallest possible packages.

| Family | Staged files | External dependencies | Observed launches |
| --- | --- | --- | --- |
| go | 1 executable, `synapse-go` | Go 1.26.2, module and build caches | `--info`, `--describe`, then the executable without flags |
| csharp | 108 files from the complete Roslyn output | .NET 11 SDK, NuGet cache and restored project | dotnet with `RoslynProject.dll` and `--info`, `--describe` or `--calls` |
| python | 5,423 files from Pyright 1.1.414, including dist and typeshed | Node, the installed server's Python interpreter and packages | Node with `index.js --version` and `langserver.index.js --stdio` |

The audit hook checked the working directory and arguments for each
startup, edit and restart. Every provider ran from its selected directory.
The host dotnet and Node paths resolved outside the projects. The Python
adapter passes the server interpreter to Pyright. Stable SDKs and caches
remain [host requirements](NATIVE-0.9-56.md#what-was-already-present).

## Incomplete installations

Removing one file from each staging copy failed all three inventory
checks and left v1 selected. In a separate control the driver pointed
at the incomplete v2 in disposable storage to isolate the startup probes.
The fixed helpers remained available throughout.

| Removed from v2 | Original probe | With the research check |
| --- | --- | --- |
| `synapse-go` | Rejected before launch | Structural source available |
| `BuildHost-netcore/Microsoft.CodeAnalysis.Workspaces.MSBuild.BuildHost.dll` | Roslyn accepted at startup, first analysis exited with status -6, no batch published | Rejected before launch, structural source available |
| `dist/pyright-langserver.js` | Rejected before launch | Structural source available |

Roslyn's `--info` tests the top-level helper. Opening a project also
requires the MSBuild host. The extra check requires a regular file at
the canonical build host path. [Tests](test_native63.py) cover missing
and linked copies, a mixed root, a parent grant and a complete selection.
This check covers the observed omission. Keep whole-package validation
at staging. A file check cannot guarantee all transitive dependencies.

## Activation and output

The driver opened a trusted v1 server for each project, activated v2
independently and opened three more servers. It saved the first edit
with all six active. It rolled each family back to v1, verified a fresh
server for each and saved a second edit with the six originals still
open. Separate controls withheld the host grant in all three projects.

| Check | Go | Roslyn | Pyright |
| --- | --- | --- | --- |
| First edit, v1 and v2 | 2/2 | 2/2 | 2/2 |
| Restart after rollback | v1 | v1 | v1 |
| Second edit, v1 and v2 | 2/2 | 2/2 | 2/2 |

Each edit changed the arithmetic around Start → Leaf on line 3.
Both source inspection and the verified path had to contain the edit.
Each generation advanced relative to that session's previous result.

All files and subdirectories of all six installations lacked write
access during the positive checks. Inventories matched before and
after. Each session received a separate temporary directory outside
the checkout and installation. Python staging directories were observed
there and were gone by the time the verified path returned. The Go
helper uses the project as the package loading directory with
`-mod=readonly`. These checks do not trace every SDK or cache write.

Project comparisons found only the edited source in Go and Python.
For C#, MSBuild also generated five files under `obj/Debug/net11.0`
for assembly attributes, assembly info, editor config and caches.
The existing `obj/project.assets.json` stayed unchanged. Read-only
tools still require a [trusted C# project](NATIVE-0.9-29.md).

## Path comparisons

The ordinary installed [fixed-layout control](native34.py) matched
all 158 ordered rows from cycle 62, including limits and summaries.
The digest remained
`415947eb201a87a987e8323546dcaf3d9ea5b637917286ebfd8c38290f5e8ddf`.

The managed replay compared each labelled caller and target against
the same cycle 62 case in order. Other experimental pointers contained
invalid names. Rust and TypeScript used ordinary installed startup
with all three experimental pointers invalid.

| Family | Matching case outcomes | Verified hits | Misses |
| --- | ---: | ---: | ---: |
| Go | 50/50 | 48 | 2 |
| C# | 16/16 | 14 | 2 |
| Python | 16/16 | 14 | 2 |
| Rust | 48/48 | 46 | 2 |
| TypeScript | 16/16 | 9 | 7 |

Matching outcomes include misses. This comparison checks selection
and isolation. It makes no claim of complete call coverage.

[Cycle 64](../NEXT.md#09-cycle-64--installed-selection-for-all-five-families)
will move the three selections into the installed server. Keep the
two public tools and fixed installations working. Windows, upgrades to
different compiler versions, concurrent installers, automatic retirement
and in-place replacement remain untested here.

## Reproduction

Use macOS arm64, the [cycle 62 prerequisites](NATIVE-0.9-62.md#reproduction),
its installed wheel and control34.log. Run at the worktree root with
Python 3.14.4 and assertions enabled. To reproduce the original probe
failure, append `--raw` to the native63 command. This deliberately runs
the incomplete local Roslyn copy and can produce a process crash report.

```sh
(
  set -eu
  umask 077
  b="$PWD/.ai/cycle63"
  mkdir -p "$b"
  export SYNAPSE_DATA_DIR="$b/data" SYNAPSE_NO_IGNORE_BOOTSTRAP=1
  export SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
  export RUSTUP_TOOLCHAIN=stable RUSTUP_AUTO_INSTALL=0 CARGO_NET_OFFLINE=true
  export CARGO_HOME="$PWD/.ai/cycle43/complete" CARGO_TARGET_DIR="$b/full-target"
  export CARGO_BUILD_JOBS=4 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
  export DYLD_LIBRARY_PATH="$(rustc --print sysroot)/lib" NODE_COMPILE_CACHE="$b/node-cache"
  export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1
  export DOTNET_NOLOGO=1 MSBUILDDISABLENODEREUSE=1 GOPROXY=off GOSUMDB=off
  py="$PWD/.ai/cycle62/venv/bin/python"
  helper="$PWD/.ai/cycle46/csharp/out/bin/RoslynProject/release"
  export GOTOOLCHAIN=local GOWORK=off
  uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m research.navigation.native34 "$PWD/.ai" "$py" "$helper" > "$b/control34.log" 2>&1 || { tail -32 "$b/control34.log"; exit 1; }
  for log in .ai/cycle62/control34.log "$b/control34.log"; do
    grep -E '^case|^limit| batch | bound labelled sites ' "$log" | shasum -a 256
  done
  uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m research.navigation.native63 "$PWD/.ai" "$py" "$helper"
)
.venv/bin/python -m pytest -q tests/core/watch/test_project.py tests/core/navigation/test_backend_path.py \
  tests/core/watch/test_typescript.py tests/core/semantics tests/core/watch/test_semantic.py \
  research/navigation/test_native34.py research/navigation/test_native40.py \
  research/navigation/test_native41.py research/navigation/test_native57.py research/navigation/test_native60.py research/navigation/test_native61.py research/navigation/test_native63.py
```

The focused run passed 205 tests with one AnyIO pytest deprecation
warning. Ruff formatting, lint and strict mypy passed on the three
research scripts.
