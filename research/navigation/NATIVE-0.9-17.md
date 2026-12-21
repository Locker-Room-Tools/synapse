# 0.9 cycle 17 · Direct Roslyn point queries

The [cycle 10 control](NATIVE-0.9-10.md) reproduced five facts before
the factory edit and four after it. The [new adapter](../../src/synapse/core/semantics/roslyn.py)
now uses the same snapshot, publication and target inspection code as
Rust. No provider fact enters SQLite or the public MCP surface.

## Scope

The caller selects a trusted local .NET executable, a prebuilt
[helper](../../backends/roslyn/Program.cs), a relative file and the byte
offset of one invocation name. Use the full assembly name from the
helper's `--version` as the provider version, `Roslyn` as the provider
and `net11.0/corelib` as the build. The host captures the declared inputs
before analysis. A fresh process receives all the declared C# texts on
stdin and asks Roslyn about the selected invocation. No project build
runs during navigation. The adapter checks the response identity,
roles and spans and retains original UTF-16 offsets alongside UTF-8 bytes.

The [driver](native17.py) uses `Demo.cs` and `Factory.cs`. The first
point is watched. A separate query checks the second overload on the
same snapshot outside the timed interval. The invocation name after
the non-BMP character starts at byte 141 and UTF-16 position 139.
Receiver evidence belongs to the receiver's own position. Each fact
opens through `inspect_backend_target` with its role and bounded source.

| Use | Factory returns IService | Factory returns Service |
| --- | --- | --- |
| Receiver of `a.Run(1)` | IService | Service |
| Static declaration | IService.Run(int) | Service.Run(int) |
| Implementation candidate | Service.Run(int) | None requested for the concrete method |
| Receiver of `b.Run("ok")` | Service | Service |
| Static declaration | Service.Run(string) | Service.Run(string) |

Roslyn's `FindImplementationForInterfaceMember` checks source types in
the compilation. Two differently named implementations produced two
candidates. An unrelated same-name method was excluded. An ambiguous
`F(null)` returned both alternatives. A receiver offset and an offset
inside a name yielded no selected method. The controls admitted zero
trusted call edges.

## Freshness

A real shared event watcher tracked three atomic replacements of the
factory file. The caller stayed unchanged. The driver checked the
factory signature and opened the selected declaration at 10 ms polling
intervals. Each save withdrew every old fact. No manual index or second
save was needed. Times below are milliseconds from replacement on
macOS arm64 with SDK 11.0.100 and Roslyn 5.12.0.0.

| New return type | Source | Fresh destination | Source, repeat | Fresh destination, repeat |
| --- | ---: | ---: | ---: | ---: |
| Service | 190.3 | 276.7 | 147.3 | 223.1 |
| IService | 55.5 | 248.4 | 68.4 | 237.8 |
| Service | 54.8 | 269.1 | 77.8 | 217.7 |

The repeat added a separate late-reply control after those three edits.
It requested a new generation, replaced the factory after Roslyn had
answered and returned the superseded result to the host. The old
`Service.Run(int)` reply could not open a destination. The replacement
generation opened `IService.Run(int)`. After shutdown structural state
matched a clean index. A local wheel replay also passed, including
the ambiguity controls. The wheel contains the Python adapter. The
.NET helper is built separately.

The [protocol tests](../../tests/core/semantics/test_roslyn.py) cover
missing tools, failed processes, malformed responses, unsupported
builds, changed inputs, invalid coordinates, role injection and process
cleanup on cancellation. The [Rust refresh driver](NATIVE-0.9-16.md)
still recovered the delayed writer in one job and matched a clean index.

## Reproduction

Use an installed .NET 11 SDK, the worktree Python environment and the
events extra. The C# grammar ships with the Python package. Build the
helper explicitly with SDK assemblies and an empty local package source.

```sh
b="$PWD/.ai/cycle17"
mkdir -p "$b/offline"
export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1
dotnet build backends/roslyn/RoslynPoint.csproj -c Release --artifacts-path "$b/out" \
  --source "$b/offline" -warnaserror
dll="$b/out/bin/RoslynPoint/release/RoslynPoint.dll"
dotnet "$dll" --version
.venv/bin/python -m pytest -q tests/core/semantics/test_roslyn.py
.venv/bin/python -m research.navigation.native17 "$(command -v dotnet)" "$dll"
```

## Limits and next step

These timings cover two small files, including one process launch per
query. The helper uses only the runtime core library and supports
simple and member-access invocations. It has no project evaluation,
package references, generated source discovery or project-specific
defines. A fixed byte offset needs reselection if the use moves.
A missing local target leaves a coverage gap. No native Windows run
was performed. Next test an explicitly loaded project and its references
through Roslyn before choosing a service lifetime or optimizing latency.
