# 0.9 cycle 28 · Roslyn call evidence

The [replay](native28.py) verified a path across two SDK projects from
`Program.Main` through `Service.Run(string)` to `Service.Leaf`.
The same caller contained another invocation whose destination depended
on a library factory. Editing the factory or an imported property alone
changed which overload Roslyn selected. The caller bytes stayed fixed.

## Admission

The [project helper](../../backends/roslyn-project/Program.cs) accepts
`--calls` with the evaluated build and input hashes from the
[project input control](NATIVE-0.9-22.md). The explicit Python caller
still obtains the description outside navigation. The helper loads
the project graph, checks diagnostics and compares the captured files.
The [adapter](../../src/synapse/core/semantics/roslyn.py) requires the
provider version and complete returned build to match the snapshot.

For each loaded C# document, [CallFact](../../backends/roslyn-project/CallFact.cs)
asks Roslyn for the enclosing method and invocation operation. It locates
one source definition for the selected method. Only named ordinary calls
inside ordinary methods with a direct local destination can enter the
batch as calls. Interface, virtual, override, conditional and partial
definition cases stay outside the direct graph. The separate point
protocol still supports type evidence and implementation candidates.

The adapter converts physical UTF-16 spans to UTF-8 bytes and retains
the original coordinates. Duplicate sites, malformed ranges and mismatched
names reject the batch. The shared binder checks the source hashes,
declarations, caller handle and indexed invocation site before traversal.
No provider edges enter SQLite. The caller had a UTF-8 BOM, CRLF line
endings, an emoji before the invocation and a `#line 900` directive.
The verified call was on physical line 5 in App/Program.cs. The byte
column matched the file bytes.

## Fixed controls

A separate copy used an offline local restore, then SDK builds with
`--no-restore --no-incremental` and execution. Both copies used the
same source fixture and Debug configuration. The numeric outputs
distinguish the executed overloads. Runtime behavior alone does not
authorize a static edge.

| Change | Roslyn selection for a.Run(1) | Direct path to Run(long) | Program output |
| --- | --- | --- | --- |
| Original factory returns IService | IService.Run(int) | Withheld | 11, 33 |
| Only the factory return type changes | Service.Run(long) | Verified | 22, 33 |
| Original source with CONCRETE from Options.props | Service.Run(long) | Verified | 22, 33 |

Every valid generation checked seven destinations from Main. In each
state the string overload and its two-hop path to Leaf were verified.
No path was returned to the interface slot, explicit implementation,
virtual method or the method referenced by a method group and a nested
lambda. Two external Console calls remained unavailable. The helper
reported seven sites across the solution, including Factory.Create.
The program executed the explicit implementation in the first case.
The graph correctly left that dispatch unresolved.

Passing `default` to the overloaded concrete method produced compiler
diagnostic CS0121. The project query rejected the entire generation.
This policy can temporarily hide otherwise valid calls in a broken build.

## Freshness and recovery

Both the changed dependency and its revert withdrew the previous graph.
Changing only the imported property required a new project description.
Deleting that import withdrew paths. Restoring it produced a fresh
generation. A final edit after the helper answered but before publication
discarded the late concrete result. The recovered structural graph,
description and seven sites matched a clean reload.

| Operation | Updated structural source | Completed path checks |
| --- | ---: | ---: |
| Factory edit | 146.4 ms | 1,937.7 ms |
| Revert | 70.8 ms | 1,916.1 ms |
| Import edit, including description refresh | Caller unchanged | 3,907.3 ms |

These are single observations on a small fixture under concurrent load.
The driver polled the changed class every 20 ms, then read the ordinary
caller source while waiting for publication. The last column includes
all seven route checks. It is an upper bound on first availability.
The [point control](NATIVE-0.9-22.md) also passed in a separate run.
The installed [Go](NATIVE-0.9-26.md) and [Rust](NATIVE-0.9-27.md)
stdio replays passed on a fresh wheel, including cancellation.
The helper built with warnings treated as errors. Ruff and strict
mypy passed. The Python suite passed 3,150 tests with 20 skips and
one AnyIO pytest deprecation warning.

## Reproduce

Use the worktree environment with the C# parser, events extra, cached
NuGet packages and .NET SDK 11.0.100. The run used Roslyn Workspaces
5.9.0 on macOS arm64. MSBuild evaluation can execute project code.
Use only trusted projects. The driver creates disposable projects with
a local restore source and supplies their explicit descriptions.

```sh
b="$PWD/.ai/cycle28/csharp"
mkdir -p "$b/offline"
export SYNAPSE_DATA_DIR="$b/data" SYNAPSE_NO_IGNORE_BOOTSTRAP=1
export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1
export MSBUILDDISABLENODEREUSE=1
dotnet build backends/roslyn-project -c Release --artifacts-path "$b/out" \
  --source "$b/offline" -warnaserror
dll="$b/out/bin/RoslynProject/release/RoslynProject.dll"
.venv/bin/python -m pytest -q tests/core/semantics/test_roslyn.py
.venv/bin/python -m research.navigation.native28 "$(command -v dotnet)" "$dll"
```

## Decision

Proceed to the [installed C# trial](../NEXT.md#09-cycle-29--trusted-c-projects).
Keep selection behind the existing host trust grant. Project discovery,
automatic description refresh, wider language coverage and costs on
real solutions remain open. No user-facing C# activation or tool change
ships in this cycle.
