# 0.9 cycle 78 · Conditional C# build inputs

**Creating or removing an empty flag left a wrong verified path in
all four trials.** An ordinary single-project installation and the
[nested research selector](nested76.patch) both reproduced the issue.
The new C# snapshot check detected all four switches. Unrelated names
can now trigger refresh too.

## Independent comparison

The [replay](native78.py) reused the [cycle 77 overloads](native77.py).
`Entry.Start` calls `Library.Pick(1)` at line 2. A tracked targets file
includes the int overload from `Extra.cs` when a shared property is
true or `Exists('Choice.flag')` succeeds. Otherwise the long overload
in `Base.cs` wins. The executable prints 11 and 22 respectively.

One fixture has a single root SDK project. The other uses a nested
application referencing a sibling library. Only the latter uses the
disposable patch. Each run granted exactly the watched root. A separate
copy was rebuilt offline and executed after every edit. MSBuild Compile
items had to agree with the files implied by the executed overload.

Both layouts gave the following results in the same order. Execution
and fresh sessions agreed on every row on both versions. The initial
state selected long with the property off and no flag.

| Edit | Executed and fresh | Previous live | Updated live |
| --- | --- | --- | --- |
| Create local flag | int | long | int |
| Enable property | int | int | int |
| Disable property with flag present | int | int | int |
| Remove local flag | long | int | long |
| Enable property | int | int | int |
| Disable property | long | long | long |
| Create unrelated flag | long | long | long |
| Remove unrelated flag | long | long | long |

The two flag changes in the selected project retained the previous
generation on the old wheel. No producer launch was observed before
the live check. Starting a fresh peer returned the right overload and
left the running session's stale answer intact. The four settings
edits changed only `Directory.Build.props` in the content snapshot.
Every flag edit left that entire snapshot unchanged, including project,
source and restore bytes.

All 16 updated live results matched execution. Each edit produced a
different generation. The [audit hook](host74.py) paused the background
Roslyn launch before execution. Both destinations were unavailable
without old hops, generation or excerpts in all 16 pauses. The caller
remained readable. After release each route required exact handles,
one backend hop at the expected file, line and byte column, a current
caller excerpt and the expected target body. The other overload was
`outside-build` when excluded and `not-found` when compiled but uncalled.
Sessions exposed only orient and inspect.

## Snapshot change and limits

The [monitor](../../src/synapse/core/watch/semantic.py) already reconciles
the snapshot before reads and publication. Its previous inputs were
identical across a flag edit. The [C# selector](../../src/synapse/core/watch/project.py)
now feeds sorted directory listings into SHA-256 during the existing
walk, including each visited directory's relative path. Snapshot identity
retains a single digest. Sorting and serialization cost work per directory.
The [adapter](../../src/synapse/core/semantics/roslyn.py) removes this
local field before asking Roslyn to describe the project. No helper
update, extra walk, additional file content reads or MSBuild evaluation
from navigation is required.

The four unrelated flag edits across the two layouts now invalidate
a valid generation. The check covers persistent names in visited
directories. It skips `.git` subtrees and cannot detect changes confined
to the contents of a file outside the content list, transient changes
between observations or arbitrary external inputs. This run made no
latency or Windows claims. [Cycle 79](NATIVE-0.9-79.md) measured recovery
after builds and bursts of unrelated output changes.

## Controls and reproduction

The [selector tests](../../tests/core/watch/test_project.py) cover
creation, a content-only edit, moving the same name between directories
and removal under fixed and managed tool layouts. The [protocol test](../../tests/core/semantics/test_roslyn.py)
checks both requests. All three failed before the change and passed
afterward. The updated nested installation passed the [entry replay](NATIVE-0.9-76.md)
and all 12 generations of the [reference replay](NATIVE-0.9-77.md).

Use the [cycle 75 wheel and helper](NATIVE-0.9-75.md#controls-and-reproduction)
and retain the [cycle 76 patched environment](NATIVE-0.9-76.md#reproduction)
at `.ai/cycle76/venv` for the nested baseline. The run used macOS arm64,
Python 3.14.4, local grammars and .NET SDK 11.0.100. Only use trusted
fixtures and keep assertions enabled. Of 272 packaged files under
`synapse/`, only the selector and Roslyn adapter changed. Wheel SHA-256
was `d0278b55a5753be324e24470228dff2416b99c0e26760e593897a11f43f5d143`.

```sh
(
  set -eu
  umask 077
  b=$(mktemp -d "$PWD/.ai/cycle78.XXXXXX")
  export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1
  export DOTNET_NOLOGO=1 MSBUILDDISABLENODEREUSE=1
  replay_cycle() {
    module="research.navigation.native$1"
    shift
    uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m "$module" "$@"
  }
  export SYNAPSE_NO_IGNORE_BOOTSTRAP=1 SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
  old="$PWD/.ai/cycle75"
  py="$PWD/.ai/cycle76/venv/bin/python"
  uv build --offline --wheel --out-dir "$b/dist"
  for slot in single nested; do
    uv venv --offline --python .venv/bin/python "$b/$slot"
    candidate="$b/$slot/bin/python"
    uv pip install --offline --python "$candidate" "$b"/dist/*.whl watchfiles > "$b/$slot-install.log" 2>&1
  done
  pkg=$("$b/nested/bin/python" -I -c 'from pathlib import Path; import synapse; print(Path(synapse.__file__).parent)')
  patch -p1 -d "$pkg" < research/navigation/nested76.patch
  replay_cycle 78 "$old" "$old/venv/bin/python"
  replay_cycle 78 "$old" "$py" --nested
  replay_cycle 78 "$old" "$b/single/bin/python" --guarded
  replay_cycle 78 "$old" "$b/nested/bin/python" --nested --guarded
  replay_cycle 76 "$old" "$b/nested/bin/python"
  replay_cycle 77 "$old" "$b/nested/bin/python"
)
.venv/bin/python -m pytest -q tests research/navigation
```

The full suite passed 3,298 tests with 20 skips and one AnyIO pytest
deprecation warning. Ruff and strict mypy passed on the source, tests
and three replay drivers.
