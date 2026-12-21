# 0.9 cycle 75 · Inherited C# build inputs

**An open server returned the previous overload after all eight changes
above the project.** An independent build and a fresh server agreed on
the new destination each time. The [updated selector](../../src/synapse/core/watch/project.py)
suspends verified paths while either default MSBuild file exists above
the workspace. The same files inside the project remain supported.

## Installed comparison

The [replay](native75.py) uses the [cycle 47 overloads](NATIVE-0.9-47.md)
in a single restored net11.0 executable. The conditional type alias
now depends on a build constant. At Program.cs line 10, `Choose` calls
`Pick(default(Key))`. The two overloads on lines 11 and 12 return 11
and 22 respectively. A separate copy was rebuilt offline and executed
for every configuration before querying the watched copy. The two
copies had identical source. Each retained its own restore bytes.

Run the following sequence separately for `Directory.Build.props`
and `Directory.Build.targets`, first in the parent and then at the
project root. Each starts without the file and selects `Pick(long)`.
The table shows the parent cases. Each row occurred once per filename.

| Change | Executed and fresh cycle 74 | Open cycle 74 | Open cycle 75 | Fresh cycle 75 |
| --- | --- | --- | --- | --- |
| Create with NARROW | int | long | unavailable | structural |
| Replace with WIDE | long | int | unavailable | structural |
| Restore NARROW | int | long | unavailable | structural |
| Remove file | long | int | long | long |

Each step checked the running session before starting a peer. A verified
result required a direct Roslyn hop at line 10 with source and the expected
handles. The opposite overload had to return `not-found` in the same
generation without a traversal limit. The stale cycle 74 answers kept
the previous generation. A local comment edit after each comparison
refreshed source and brought that server back into agreement before
the next step.

Cycle 75 withheld both overloads without old nodes or hops while the
parent setting existed, including after each comment edit. A new
session in that state still found the structural `Same → Common` path.
Removal recovered a new verified generation in both active sessions.
Both wheels agreed with all eight project-local changes before and
after the comment edits. All sessions exposed only orient and inspect.

## Scope of the fix

The helper tracks evaluated imports inside the workspace. Its description
can change after an external edit, but the monitor needs an input change
to request a new description. A local edit or restart masked this gap.

The shared startup and revalidation check now probes only the two exact
names in each ancestor with `lstat`. It reads no parent file content,
enumerates no directories and adds no watch or build to navigation.
A lookup error other than a missing file also prevents verification.
The existing monitor withdraws the batch on a failed check. Startup
without an eligible build remains structural until restart.

This conservative rule can withhold valid paths where a local file
shadows an ancestor or the project disables automatic imports. A local
name alone cannot exclude an explicit parent import. Other custom
external imports, SDK and package changes still require a stable host
or restart. Snapshot checks cannot detect a file that appears and
disappears entirely between observations. This experiment measured
persistent edits on macOS, with no Windows or latency measurements.

[Cycle 76](NATIVE-0.9-76.md) compared one explicit nested project
under a separately trusted repository with the installed project-root
behavior. Never widen a grant implicitly.

## Controls and reproduction

The [lifecycle replay](native29.py) recovered from failed imports and
withheld missing restore assets. The [framework replay](native47.py)
kept ambiguous targets structural and matched 581 direct Serilog sites
across two target frameworks. The [membership replay](native68.py)
retained all 16 Serilog outcomes including one depth limit.
The [two new tests](../../tests/core/watch/test_project.py) failed
before the fix and passed afterward. The full suite passed 3,298 tests
with 20 skips and one AnyIO pytest deprecation warning. Ruff and strict
mypy passed.

Use the [cycle 74 wheel, helper and local caches](NATIVE-0.9-74.md#reproduction),
the cycle 46 comparison helper and the .NET 8, 9 and 11 targeting packs.
This run used macOS arm64, Python 3.14.4 and .NET SDK 11.0.100. Keep
assertions enabled and use trusted fixtures only. The driver runs
MSBuild and executes the reference assembly. The wheel reused the same
Roslyn helper and only `synapse/core/watch/project.py` changed among
272 packaged files under `synapse/`. Wheel SHA-256 was
`81bbee426ab2e6e2b19583b330d7ad80c3601e9df1ef98b36528998c0bed12e7`.

```sh
(
  set -eu
  umask 077
  b=$(mktemp -d "$PWD/.ai/cycle75.XXXXXX")
  export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1
  export DOTNET_NOLOGO=1 MSBUILDDISABLENODEREUSE=1
  replay_cycle() {
    module="research.navigation.native$1"
    shift
    uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m "$module" "$@"
  }
  py="$b/venv/bin/python"
  uv build --offline --wheel --out-dir "$b/dist"
  uv venv --offline --python .venv/bin/python "$b/venv"
  uv pip install --offline --python "$py" "$b"/dist/*.whl watchfiles > "$b/install.log" 2>&1
  ln -s "$PWD/.ai/cycle74/csharp" "$b/csharp"
  replay_cycle 75 "$PWD/.ai/cycle74"
  replay_cycle 75 "$b" --guarded
  replay_cycle 47 "$b"
  export SYNAPSE_DATA_DIR="$b/data" SYNAPSE_NO_IGNORE_BOOTSTRAP=1
  export SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
  replay_cycle 29 "$py" "$(command -v dotnet)" "$b/csharp/out/bin/RoslynProject/release/RoslynProject.dll" "$PWD/.ai/cycle05/roots/serilog-4.2.0"
  replay_cycle 68 "$b" "$PWD/.ai/cycle46/csharp/out/bin/RoslynProject/release"
)
.venv/bin/python -m pytest -q tests research/navigation
```
