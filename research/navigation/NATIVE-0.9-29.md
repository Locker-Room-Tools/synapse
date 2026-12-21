# 0.9 cycle 29 · Trusted C# projects

The installed stdio server verified a two-hop call in Serilog from an
empty index. On a two-project fixture, the same server followed compiler
selection across a dependency edit, a new document and an optional import.
The [cycle 28 control](NATIVE-0.9-28.md) required a caller to refresh the
description. The background worker now owns that step.

## Scope and trust

The host grants trust for one canonical directory through
`SYNAPSE_TRUSTED_WORKSPACE`. The [selector](../../src/synapse/core/watch/project.py)
requires a single root .csproj, no competing recognized manifest and
existing obj/project.assets.json for that project with one target
framework. The host supplies dotnet on PATH and the prebuilt helper
directory under roslyn in the Synapse data root outside the checkout.
The startup probe checks the helper protocol, SDK availability and
Roslyn identity. Untrusted roots, ambiguous entry points, missing root
assets and failed probes keep ordinary structural navigation.

The current trial chooses Debug. The monitor inventories local C#,
project, props, targets, proj and editorconfig files, global.json,
packages.lock.json and project.assets.json. It includes candidate files
before they become part of the evaluated build. Each generation runs
two cancellable [helper](../../backends/roslyn-project/Program.cs) calls.

1. `--describe` loads the SDK project graph without overriding the target
   framework. The helper checks each evaluated framework, project path
   and direct project references against its existing restore assets.
2. `--calls` repeats evaluation and verifies input hashes. The Python
   [adapter](../../src/synapse/core/semantics/roslyn.py) requires the same
   full build description and accepts positions only in selected documents.
   It rejects a description with uncaptured files. The watch host checks
   the complete candidate inventory again before publishing.

A navigation request never initiates evaluation or package restore.
MSBuild can generate design-time files and execute arbitrary project
code. This experiment requires a trusted checkout, tools and environment.
It cannot guarantee freshness for arbitrary build tasks or external
packages and imports. Restart after external changes. Multiple frameworks,
solution discovery and projects with custom restore layouts remain open.

## Installed wheel observations

The [driver](native29.py) launched separate isolated Python processes
over stdio. The development wheel still carries version 0.8.0. The host
provided the helper separately. Tool schemas were identical between
the two clients and the trusted handshake retained the 26-token addition
measured with o200k_base.

The real-code control copied Serilog 4.2.0 from the local cycle 5 corpus.
It kept the C# sources intact and restricted the copied project to net9.0,
disabled trimming, omitted SourceLink and PolySharp and copied the two
directory property files into the new root for offline preparation.
The trial verified `Tokenize → ParsePropertyToken → TrySplitTagContent`
at physical lines 68 and 96 in Parsing/MessageTemplateParser.cs. It
does not establish coverage for the original multi-target project.

| Two-project control | Observation |
| --- | --- |
| Missing helper, extra root project or parent-only trust | Ordinary handshake |
| Initial build and each recovered generation | Seven fixed destinations checked. Interface, explicit implementation, method group and virtual targets stayed outside direct paths |
| Change only Factory.Create's return type | Service.Run(long) became reachable. Reverting the edit withdrew that route |
| Create and remove optional Auto.props | The same route appeared and disappeared without a source edit |
| Create and remove Library/Added.cs | Forward acquired a verified call to Run(string). The new declaration disappeared after deletion |
| Delete a required import and restore it | Paths were unavailable during the failure. A new generation recovered |
| Delete the referenced project's restore assets | Paths were withheld. The missing file stayed absent until the driver restored it |
| Edit while a synthetic description process stalled, then disconnect | The first process group exited after the edit and the replacement exited on EOF |
| Restart with the real helper | A fresh generation verified both the selected long overload and Main → Run(string) → Leaf. The structural peer retained its original path response |

The driver checked ten distinct generations before the disconnect
control and compared every restored assets file with its original bytes.
In a separate helper check, removing a direct project link from the
restore metadata made evaluation fail. Restoring those bytes recovered
the description.

In the final replay a structural peer observed the edited factory
after **158.4 ms**. The first verified path arrived after **3,684.9 ms**.
The driver polled source first and then paths. These observations came
from one small fixture under concurrent load. They do not predict costs
on large solutions. The [Go](NATIVE-0.9-26.md) and [Rust](NATIVE-0.9-27.md)
installed replays and the prior direct Roslyn compiler checks passed.
The helper built with warnings treated as errors. Ruff and strict mypy
passed. The Python suite passed 3,153 tests with 20 skips and one AnyIO
pytest deprecation warning.

## Reproduce

Use the worktree environment with the C# grammar, events extra, local
Serilog checkout, cached Python and NuGet dependencies, .NET SDK 11.0.100
and the .NET 9 targeting pack. The run used Python 3.14.4 on macOS arm64.
The synthetic process group test requires POSIX. The driver prepares
temporary projects with local restore sources before starting any server.

```sh
umask 077
b="$PWD/.ai/cycle29"
mkdir -p "$b/csharp/offline"
export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1
export MSBUILDDISABLENODEREUSE=1
dotnet build backends/roslyn-project -c Release --artifacts-path "$b/csharp/out" \
  --source "$b/csharp/offline" -warnaserror
dll="$b/csharp/out/bin/RoslynProject/release/RoslynProject.dll"
uv build --offline --wheel --out-dir "$b/dist"
uv venv --offline --python .venv/bin/python "$b/venv"
uv pip install --offline --python "$b/venv/bin/python" "$b"/dist/*.whl watchfiles
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native29 \
  "$b/venv/bin/python" "$(command -v dotnet)" "$dll" "$PWD/.ai/cycle05/roots/serilog-4.2.0"
```

## Decision

Keep the common trust and lifetime contract. Next verify
[TypeScript calls](NATIVE-0.9-30.md)
using the existing compiler. Keep tool distribution, mixed-language
workspaces and refresh latency separate from call admission.
