# 0.9 cycle 76 · Nested C# entry project

**Continue testing explicit entry selection.** A host that independently
trusted the repository and supplied `app/App.csproj` recovered the
correct overload after all four shared settings changes. A second
project with the same names stayed outside that build. An edit to the
second project still triggered a refresh. Keep the experiment in the
[research patch](nested76.patch) while testing real project references.

## One project, two possible roots

The [replay](native76.py) ran three installed stdio sessions concurrently.
Each grant named the exact canonical root of that session. The ordinary
cycle 75 wheel ran against both the repository and its `app/` directory.
Only a disposable copy of that wheel used the research selector. The
host supplied one relative project path in a test environment variable.
The patch looked up restore assets beside that project. The installed
Roslyn helper, monitor and both MCP tools were unchanged.

The [cycle 75 fixture](native75.py) ran in fixed order. The driver
rebuilt and executed a separate copy before checking the live project.
`Program.cs` line 10 calls `Pick(default(Key))`. The table shows the
overload selected after each edit to the repository's `Directory.Build.props`.

| Settings | Executed | Installed from app/ | Installed from repository | Research entry |
| --- | --- | --- | --- | --- |
| Initially absent | long | long | structural | long |
| Create with NARROW | int | unavailable | structural | int |
| Replace with WIDE | long | unavailable | structural | long |
| Restore NARROW | int | unavailable | structural | int |
| Remove file | long | long | structural | long |

The installed project session withheld both overloads while its
parent supplied settings. Fresh project sessions in those three
states started structural. The installed repository session kept
the source and `Same → Common` path available throughout this sequence.

The research session verified the exact caller and target handles,
file, line, byte column and current excerpt. The other overload had
no path in the same generation and hit no traversal limit. Four local
comment edits between states also refreshed the excerpt. The initial
result and eight edits produced nine distinct generations.

## Sibling isolation and invalidation

The driver added `other/App.csproj` with the same class and method names
and a shared empty props file. Roslyn reported **8 inputs** including
**3 documents** for the selected app. Its inputs included the shared
props file, project, source and restore assets. No input belonged to
the other project. The monitor's [capture](../../src/synapse/core/watch/project.py)
contained **14 files**. The six additional files were a generated app
editor configuration and the sibling's project, source, two generated
NuGet imports and restore assets.

- The projects had distinct handles. A sibling start, via, end or
  both endpoints yielded `outside-build` with the expected roles.
  A new server selecting the sibling verified its edited caller and
  excluded both endpoints of the original project.
- Changing only the sibling source changed the selected app's
  generation. Its actual overload stayed the same. The broader
  inventory explains why this edit invalidates the snapshot.
- Removing the app's restore assets withdrew the verified route
  while source stayed readable. The file stayed missing until the
  driver put it back. Recovery produced a new generation. All three
  projects' restore files matched their saved bytes at that point.

The first run expected the structural control to retain `Same → Common`
after adding the sibling. An unmodified repository session before any
symlinks were created returned `not-found` for both local and both
cross-project pairs. An isolated two-project replay reproduced this
result. The final control checks this matrix separately and requires
readable source in fallback sessions. A structural miss cannot rule
out a call.

## Selection boundaries

The [observer](host63.py) recorded the Roslyn probe, description and
export when the sibling was selected. All eight negative controls
started structural, retained source and launched no Roslyn process.
They supplied an empty list, both entries, a missing project, a linked
project file, a linked directory, a parent traversal, an absolute
outside path or a grant for the child instead of the repository.

This is a trusted fixture experiment. It does not establish safety
against concurrent path replacement or arbitrary MSBuild imports.
No new trust grant is inferred from a project file. No public setting
or tool was added. The broad inventory remains conservative.
[Cycle 77](NATIVE-0.9-77.md) tested a real project reference and a
newly included source before considering any narrower capture.

## Reproduction

Use the [cycle 75 wheel and helper](NATIVE-0.9-75.md#controls-and-reproduction),
Python 3.14.4, local grammars and .NET SDK 11.0.100. This run used
macOS arm64. Use trusted fixtures only. The driver runs MSBuild
and executes the reference assembly. Apply the patch only to the
temporary install. Keep assertions enabled.

```sh
(
  set -eu
  umask 077
  b=$(mktemp -d "$PWD/.ai/cycle76.XXXXXX")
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
  unset SYNAPSE_NO_IGNORE_BOOTSTRAP SYNAPSE_SHARED_WATCH SYNAPSE_WATCH_EVENTS
  PYTHONPATH="$(dirname "$pkg")" .venv/bin/python -c 'from synapse.core.watch import project; print(project.__file__); assert "REPLAY_ENTRIES" in open(project.__file__).read()'
  PYTHONPATH="$(dirname "$pkg")" .venv/bin/python -m pytest -q tests/core/watch/test_project.py tests/core/watch/test_semantic.py tests/core/semantics/test_roslyn.py tests/core/navigation/test_backend_path.py tests/core/navigation/test_call_path.py
)
.venv/bin/python -m pytest -q tests research/navigation
```

The patched install passed 106 focused tests. The unmodified worktree
suite passed 3,298 tests with 20 skips and one AnyIO pytest deprecation
warning. Ruff and strict mypy passed on the driver and selector.
