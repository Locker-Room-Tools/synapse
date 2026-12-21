# 0.9 cycle 77 · Nested C# project references

**Keep the current broad capture.** A new optional import in a
referenced library changed the destination of an unchanged application
call. The file was absent from both the previous Roslyn document list
and the evaluated input list. Three independent sibling edits also
triggered refreshes. The [research selector](nested76.patch) remains
confined to a disposable installation.

## Cross-project comparison

The [replay](native77.py) granted only a temporary repository. Its
`app/App.csproj` referenced `lib/Lib.csproj`. A second copy of the
library in `other/` declared the same types and methods. Only the
application and the referenced library appeared in the Roslyn graph.

At line 2 of `app/Program.cs`, `Entry.Start` calls `Library.Pick(1)`.
The library always compiles the long overload in `Base.cs`. An optional
`Choice.targets` adds the int overload from an existing `Extra.cs`
when the shared `Directory.Build.props` enables it. Both methods have
the same name and declaration line. The expected target is identified
by its file and handle.

For every valid state the driver rebuilt and ran an independent copy
offline. It compared MSBuild Compile items for the two projects with
Roslyn documents excluding generated files under `obj/`. The monitor
captured every evaluated file. Across the eight edits, each pair of
successive captures differed only at the edited path, including
additions and removals.

| Single edit in order | Executed result | Verified target | Roslyn documents | Evaluated inputs | Captured files |
| --- | ---: | --- | ---: | ---: | ---: |
| Initial | 22 | lib/Base.cs | 6 | 15 | 24 |
| Create other/Choice.targets | 22 | lib/Base.cs | 6 | 15 | 25 |
| Create lib/Choice.targets | 11 | lib/Extra.cs | 7 | 17 | 26 |
| Disable shared setting | 22 | lib/Base.cs | 6 | 16 | 26 |
| Enable shared setting | 11 | lib/Extra.cs | 7 | 17 | 26 |
| Remove other/Choice.targets | 11 | lib/Extra.cs | 7 | 17 | 25 |
| Remove lib/Choice.targets | 22 | lib/Base.cs | 6 | 15 | 24 |
| Edit other/Base.cs | 22 | lib/Base.cs | 6 | 15 | 24 |
| Edit lib/Base.cs | 33 | lib/Base.cs | 6 | 15 | 24 |

Each verified path required the caller and target handles, one Roslyn
hop at the expected file, line and byte column, a current caller excerpt
and the target source with the executed value. The included but uncalled
long overload returned `not-found` in the three int states. An excluded
overload and the unrelated library returned `outside-build` for the
end role. The initial result, eight edits and three recoveries used
**12 distinct generations** in one session with the two default tools.

## Withdrawal and recovery

The driver broke one input at a time after the last source edit.
It checked that the path had no generation, nodes, hops or source
before and after a separate [helper](../../backends/roslyn-project/Program.cs)
description. Both symbols remained readable through source inspection.

| Fault | Helper gap | Installed path |
| --- | --- | --- |
| Remove lib/obj/project.assets.json | FileNotFoundException | unavailable |
| Substitute the other library's restore assets | incompatible restore assets | unavailable |
| Remove ProjectReference without restoring | project references changed since restore | unavailable |

Each fault stayed in place until the driver restored the original
bytes. Each recovery reached the correct long overload returning 33.
All six restore files across the two copies matched their saved bytes
at every valid check. The installed server never needed a package restore.

## Decision

Of the eight single-file changes, five affected the selected overload
or its source. Comparing the edited path with the previous inventory
shows the cost of each shortcut.

| Observation rule | Relevant changes detectable | Unrelated changes detectable |
| --- | ---: | ---: |
| Only the app directory | 0/5 | 0/3 |
| Only previous Roslyn documents | 1/5 | 0/3 |
| Only previous evaluated files | 4/5 | 0/3 |
| Current repository capture | 5/5 | 3/3 |

These are membership comparisons. Only the current capture ran in the
monitor. Both changes to the shared setting and both changes to the
optional import switched the overload. Watching only the old inputs
would miss the creation of `lib/Choice.targets`. The current
[capture](../../src/synapse/core/watch/project.py) still filters names.
[Cycle 78](NATIVE-0.9-78.md) tested an existence condition on a
previously untracked filename in ordinary and
nested projects. This sample does not establish coverage for arbitrary
MSBuild rules or a latency bound.

## Reproduction

Use the [cycle 75 wheel and Roslyn helper](NATIVE-0.9-75.md#controls-and-reproduction),
local grammars, Python 3.14.4 and .NET SDK 11.0.100. The run used
macOS arm64. Use trusted fixtures only and keep assertions enabled.
The driver executes MSBuild and the comparison application. The
[cycle 76 replay](native76.py) shares the capture and description
readers and passed again with the same patch.

```sh
(
  set -eu
  umask 077
  b=$(mktemp -d "$PWD/.ai/cycle77.XXXXXX")
  export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1
  export DOTNET_NOLOGO=1 MSBUILDDISABLENODEREUSE=1
  replay_cycle() {
    module="research.navigation.native$1"
    shift
    uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m "$module" "$@"
  }
  export SYNAPSE_NO_IGNORE_BOOTSTRAP=1 SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
  old="$PWD/.ai/cycle75"
  py="$b/venv/bin/python"
  uv venv --offline --python .venv/bin/python "$b/venv"
  uv pip install --offline --python "$py" "$old"/dist/*.whl watchfiles > "$b/install.log" 2>&1
  pkg=$("$py" -I -c 'from pathlib import Path; import synapse; print(Path(synapse.__file__).parent)')
  patch -p1 -d "$pkg" < research/navigation/nested76.patch
  replay_cycle 76 "$old" "$py"
  replay_cycle 77 "$old" "$py"
)
.venv/bin/python -m pytest -q tests research/navigation
```

The full suite passed 3,298 tests with 20 skips and one AnyIO pytest
deprecation warning. Ruff and strict mypy passed on the source, tests
and both replay drivers.
