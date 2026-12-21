# 0.9 cycle 22 · Roslyn project inputs

Changing only a transitive MSBuild import left the [cycle 18](NATIVE-0.9-18.md)
workspace serving `IService.Run(int)` after a fresh load had selected
`Service.Run(long)`. All nine captured files were byte-identical.
The [project helper](../../backends/roslyn-project/Program.cs) now includes
evaluated workspace-local imports in the same file inventory as projects
and C# documents. Edits and deletions withdraw stale evidence through the
existing snapshot checks. A changed build still needs a fresh description
from the explicit caller.

## Which files count

The [replay](native22.py) uses the cycle 18 console application and its
library in Debug on macOS arm64 with SDK 11.0.100 and Roslyn Workspaces
5.9.0. Only the library imports `Rules.targets`. This file selects
`Options.props` in Debug and `Other.props` in Release. The app, both
project files and all sources stay fixed as the selected import sets or
clears `CONCRETE`.

For each project loaded by MSBuildWorkspace, the helper obtains resolved
imports through a separate MSBuild ProjectCollection evaluation with
the selected configuration, framework and design-time properties. The
[helper project](../../backends/roslyn-project/RoslynProject.csproj)
references the SDK's Microsoft.Build at compile time. MSBuildLocator
selects the runtime assembly. This requires no new package.

The control captured 15 files. The nine original inputs were joined by
four generated NuGet props and targets files, `Library/Rules.targets`
and `Options.props`. The unselected `Other.props` stayed outside the
snapshot. Descriptions and point queries use the same inventory. Every
captured file participates in the hash check, including imports that
have no effect on compiler flags.

## Changes and evidence

| Step | Evidence |
| --- | --- |
| Initial Debug load | The static declaration was `IService.Run(int)`. |
| Set CONCRETE in Options.props | The old target became unavailable. A refreshed description and point query opened `Service.Run(long)`. |
| Delete the selected import | No current target. The helper reported a gap and structural inspection still returned the caller. |
| Restore the same bytes | A new generation opened `Service.Run(long)` with the existing description. |
| Clear CONCRETE after the helper answered but before publication | The late concrete result stayed unavailable. A fresh description selected `IService.Run(int)`. |
| Append a newline to the import | A fresh description was identical. The helper rejected a point query carrying the previous hashes. |

A separate SDK build and execution produced `11, 33` with the flag
absent and `22, 33` with the flag present. The second value exercises
an unaffected overload. The live structural graph, final project
description and selected declaration matched a clean load.

## Timing

Two runs measured milliseconds from atomic file replacement through
the indicated operation with 20 ms polling. The combined check for
withdrawal and structural access read unchanged caller source. It does
not measure reindexing after a C# source edit.

| Operation | First run | Second run |
| --- | ---: | ---: |
| Withdraw the old target and read the caller | 1.4 | 1.6 |
| Open the new target including explicit description refresh | 3319.6 | 3038.5 |
| Recover after restoring identical import bytes | 1491.1 | 1566.3 |

The [cycle 18 driver](native18.py) separately exposed ordinary C# source
edits in 145.2 and 52.7 ms. The two-file Roslyn point control, Rust
refresh and Go dependency checks passed. All six [Go replay](NATIVE-0.9-21.md)
results matched cycle 21 byte for byte. These observations establish
correctness on small local fixtures. Provider latency remains open.

## Reproduction

Use the [cycle 18 environment](NATIVE-0.9-18.md#reproduction) with cached
packages and the events extra. Run only on trusted local projects.
MSBuild evaluation can execute project code.

```sh
b="$PWD/.ai/cycle22"
mkdir -p "$b/offline"
export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1
export MSBUILDDISABLENODEREUSE=1
dotnet build backends/roslyn-project -c Release --artifacts-path "$b/out" \
  --source "$b/offline" -warnaserror
dll="$b/out/bin/RoslynProject/release/RoslynProject.dll"
.venv/bin/python -m pytest -q tests/core/semantics/test_roslyn.py
.venv/bin/python -m research.navigation.native22 "$(command -v dotnet)" "$dll"
.venv/bin/python -m research.navigation.native18 "$(command -v dotnet)" "$dll"
```

## Boundaries

The caller runs `--describe` outside navigation when build settings
or membership change. The input callback only reads captured files.
External imports, the SDK, package cache, analyzer inputs, binary
replacements and newly appearing conditional or wildcard imports still
need explicit invalidation. The separate evaluation may differ from
Workspaces for project-specific global properties or multiple frameworks.
This test covers one SDK, one framework and a direct project reference.
Native Windows remains untested. Public MCP activation is unchanged.
