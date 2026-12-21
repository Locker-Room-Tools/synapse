# 0.9 cycle 18 · Roslyn project context

A real SDK project reference and a conditional build changed the selected
C# method while the caller stayed byte-identical. The structural watcher
kept serving the factory during evaluation and when the reference broke.
Project activation stays explicit and internal. The two public tools are
unchanged.

## What was loaded

The [driver](native18.py) creates a console application and a library in
a temporary workspace. The [project helper](../../backends/roslyn-project/Program.cs)
uses MSBuildWorkspace to load `App/App.csproj` and its reference to
`Library/Library.csproj`. Both projects target `net11.0`. The control used
macOS arm64, SDK 11.0.100, Microsoft.Build.Locator 1.11.2 and cached
Roslyn Workspaces 5.9.0. The independent SDK compiler and the
[cycle 17 helper](NATIVE-0.9-17.md) use Roslyn 5.12.0.

The caller supplies the workspace root, entry project, framework and
configuration to `--describe`. The response records the project links,
assembly identities, language version, nullable and optimization settings,
sorted preprocessor symbols and a SHA-256 digest of sorted referenced
assembly identities for each project. Both configurations selected C# 14.
Debug included `DEBUG`. Release included `CONCRETE`. Both had `NET11_0`.
Each configuration listed nine files, including two project files, three
source files and four generated SDK documents under `obj`.

The description supplies the snapshot build identity. The caller captures
the bytes of every listed file. For each query the [adapter](../../src/synapse/core/semantics/roslyn.py)
passes the expected hashes and one UTF-16 position to the separate
helper. It reloads the project, checks document text and input hashes
and reports the evaluated description. A mismatch or incomplete load
withdraws the answer. The two helpers share [invocation selection](../../backends/roslyn/PointFact.cs).
Roslyn finds source declarations and possible implementations across
projects. The adapter retains the original coordinates and UTF-8 byte
offsets, including the UTF-8 preamble when present.

## Compiler check

The caller executes `a.Run(1)` and a separate string overload. In a
second copy the driver ran independent SDK builds and executed the
resulting application. The two integer methods and the string method
return different constants.

| Configuration and input | Static target opened in the library | Program output |
| --- | --- | --- |
| Debug, factory returns interface | IService.Run(int) | 11, 33 |
| Debug, factory returns concrete class | Service.Run(long) | 22, 33 |
| Release, original files with CONCRETE | Service.Run(long) | 22, 33 |

The explicit implementation of `IService.Run(int)` stayed a candidate.
A separate ambiguous `Run(null)` probe preserved Roslyn's three reported
alternatives, including the numeric overload. The candidate list alone
cannot establish applicability. No role in this control authorized a
graph hop.

## Refresh observations

The shared event watcher ran through atomic replacement and reversal of
the factory file. The driver polled the indexed class source and opened
the bound method under the current generation every 20 ms. Times include
polling delay. An explicit load includes helper startup and compilation.
Every point query currently pays for a fresh load.

| Operation | Source, ms | Fresh destination, ms |
| --- | ---: | ---: |
| Factory edit | 177.9 | 1588.5 |
| Revert factory edit | 77.7 | 1622.9 |
| Switch to Release, unchanged files | — | 1432.3 |
| Restore missing project reference | — | 1537.5 |

Explicit loads took 1477.7 ms for Debug and 1368.1 ms for Release.
The initial watched point took 1715.7 ms. These are individual samples
from a small project. The switch used a previously described configuration.
The measurements do not establish throughput or latency on a large solution.

Changing the configuration after a Release query returned but before
publication rejected the late answer. The replacement Debug query
selected the interface. An absent project initially caused an unhandled
`FileNotFoundException`. The helper now returns a gap, the host exposes
no destination, and structural source remains readable. Restoring the
reference recovered automatically. A clean index, a freshly evaluated
Debug description and an independent point query reproduced the final
state. The full project control also passed with the Python adapter
loaded from a local wheel. The two-file C# control and [Rust refresh](NATIVE-0.9-16.md)
also passed, including a delayed Rust writer with one producer job.

## Reproduction

Use an installed .NET 11 SDK, the worktree Python environment with
the events extra, and the dependencies pinned in the
[helper project](../../backends/roslyn-project/RoslynProject.csproj)
and their transitive packages already in the local NuGet cache. The
empty source below keeps the build offline. The driver restores only
its generated projects from a local directory and checks the compiler
in a separate tree.

```sh
b="$PWD/.ai/cycle18"
mkdir -p "$b/offline"
export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1
export MSBUILDDISABLENODEREUSE=1
dotnet build backends/roslyn-project -c Release --artifacts-path "$b/out" \
  --source "$b/offline" -warnaserror
dll="$b/out/bin/RoslynProject/release/RoslynProject.dll"
.venv/bin/python -m pytest -q tests/core/semantics/test_roslyn.py
.venv/bin/python -m research.navigation.native18 "$(command -v dotnet)" "$dll"
```

## Boundaries

MSBuild evaluation can execute project code. Use only a trusted project,
toolchain and helper. No build runs from public navigation. The helper is
built separately from the Python wheel.

The inventory covers loaded C# documents and project files. External
imports, analyzer settings, generators, SDK changes, new files outside
the captured list and replaced binaries with the same assembly identity
still need explicit invalidation and a new description. Assembly identity
hashes do not verify binary contents. The test covered one framework,
two configurations and one reference. Native Windows and mixed-language
solutions remain untested. Keep the existing two-file control for
isolating provider behavior from loading cost.
