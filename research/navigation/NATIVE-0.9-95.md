# 0.9 cycle 95 · Linked sources in Roslyn

**Keep the project grant unchanged.** Both versions of Synapse's
[Roslyn project](../../backends/roslyn-project/RoslynProject.csproj)
built successfully. With one source outside the project, even a call
between two local methods returned `unavailable`. With the same source
inside the project, Roslyn verified both requested calls and identified
the excluded caller. Doctor advertised support in both trusted cases.

## Independent build checks

The [replay](native95.py) started each arm with the [cycle 94
archive](NATIVE-0.9-94.md#files-and-manifests) at `7e2f74c`. In
separate copies it restored Debug net11.0 from local packages, checked
the physical paths from `dotnet msbuild -getItem:Compile`, rebuilt
without restore and called the current managed helper with `--describe`.
The live MCP workspaces received an explicit restore only. All ten
independent rebuilds passed across the two arms.

| Layout before adding probes | Evaluated sources relative to backends | Description |
| --- | --- | --- |
| Original project | roslyn-project/{Program,CallFact}.cs and roslyn/PointFact.cs | `InvalidDataException` |
| Copy in project, explicit link removed | roslyn-project/{Program,CallFact,PointFact}.cs | All three plus three generated documents under obj |

The logical link name is `PointFact.cs`. The [helper](../../backends/roslyn-project/Program.cs)
checks each Roslyn document's physical path with `Relative`. The
sibling maps to `../roslyn/PointFact.cs` and fails that check. There
is no accepted document set from which to prove an exclusion.

## Installed navigation

The original call to `PointFact.Query` is in top-level code. To get
stable named endpoints, both live trees and the corresponding build
copies received identical probes. MSBuild included Probe.cs and
excluded Excluded.cs via `Compile Remove`. The parent had no grant.
Only the trusted server for backends/roslyn-project received that
directory as its grant. Each session exposed the two default tools.

| Workspace and scope | Local → Leaf, line 4 | ReadPoint → Query, line 6 | Hidden → Leaf, line 1 |
| --- | --- | --- | --- |
| Parent, linked, structural | found | found | found |
| Parent, local copy plus original sibling, structural | found | not-found | found |
| Parent, local copy alone, structural | found | found | found |
| Project, linked, structural | found | no target handle | found |
| Project, local, structural | found | found | found |
| Project, linked, verified | unavailable | no target handle | unavailable |
| Project, local, verified | found | found | outside-build (start) |

Source inspection returned both caller bodies, including the excluded
caller. The linked project had no indexed Query in PointFact.cs.
No path request used a parent handle to fill this gap. An explicit
parent request through the trusted server still used structural scope.
In the local arm a fresh parent copy without the unused sibling
recovered the structural path to the selected Query. These bounded
searches cannot establish the absence of a call.

## Edits, recovery and writes

1. The driver changed `FindToken(position)` in the compiled PointFact.cs
   to `FindToken(position, findInsideTrivia: true)` and restored it.
   In both arms the parent reported `src_stale` without old source
   before returning each new version. The linked project still had
   no Query handle. Its two testable pairs returned `unavailable`
   in all 24 samples across initial, edit, restore and MCP restart.
2. With the local file, the first path response after each save was
   `unavailable`. Each recovery verified both calls in one fresh
   generation and classified Hidden as `outside-build` in that generation.
3. Changing only the project file to exclude the local copy and link
   the sibling kept both endpoint handles available. All 18 trusted
   samples across three pairs before and after the independent rebuild
   returned `unavailable` without a generation, nodes, hops or path
   source. Structural paths remained available. Restoring the project
   and then restarting the MCP server yielded two more distinct
   verified generations, five in total for the local arm.
4. After restore, structural requests and all initial doctor checks
   left the live tree's file inventory and contents unchanged. By the
   first trusted path check each arm had seven additional files in
   `obj/Debug/net11.0` including generated C#, editorconfig and caches.
   The final trees retained only those additions. All original file
   hashes matched and project.assets.json kept its inode and mtime.
   Snapshots cannot exclude temporary writes or reads outside the root.

## Decision and limits

[Project selection](../../src/synapse/core/watch/project.py) checks
restore metadata, parent settings and helper identity. [Doctor](../../src/synapse/cli/doctor.py)
checks the fresh handshake and orientation. Neither establishes that
a verified generation is available. All doctor checks passed, including
after relinking and restoring the local project. The parent and
untrusted project advertised structural navigation only.

The [nested project study](NATIVE-0.9-77.md) explicitly granted a
whole temporary repository and tracked inputs beyond the previous
document list. Extending a project grant to its parent here would
change the trust decision. The grant does not sandbox MSBuild.
Keep the existing capture and routing rules. [Cycle 96](NATIVE-0.9-96.md)
clarified the capability message.

This is one project on macOS arm64 with shared polling and fixed
pairs. It measures neither general C# recall nor refresh latency.
No production code changed. The focused watch, Roslyn, navigation,
doctor, server and packaging tests passed (114 tests, one AnyIO
pytest deprecation warning). Ruff and strict mypy passed on the driver.

## Reproduction

Use the [cycle 91 host setup](NATIVE-0.9-91.md#inputs-and-host),
Python 3.14.4, uv 0.11.6, the full grammar cache and .NET SDK 11.0.100.
The development wheel still carries version 0.8.0 and SHA-256
`3651fa080cbd34e41ef111ca1ee96195f4d28901b2e6c9776328bc2f8dc5ae8c`.
The development cache supplied 35 reconstructed dependency wheels
and 18 NuGet archives. The current Release helper used
Microsoft.CodeAnalysis.CSharp 5.9.0. The [launcher](host91.sh)
isolates each install and blocks outbound IP and access to the
checkout. Only the test driver uses the copied [cycle 93](native93.py)
and [cycle 94](native94.py) modules. The commands leave the private
directory available for inspection.

```sh
(
set -eu
umask 077
b=$(mktemp -d /private/tmp/link95.XXXXXX)
logs="$b"
inputs="$b/inputs"
export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1
export DOTNET_NOLOGO=1 MSBUILDDISABLENODEREUSE=1
mkdir -p "$inputs/wheels"
uv build --offline --wheel --out-dir "$inputs/wheels"
shasum -a 256 "$inputs"/wheels/*.whl
uv pip install --offline --link-mode=copy --target "$b/resolved" --python .venv/bin/python "$inputs"/wheels/*.whl
cp -R "$(.venv/bin/python -c 'from tree_sitter_language_pack import cache_dir; print(cache_dir())')" "$inputs/grammars"
mkdir -p "$inputs/synapse" "$inputs/nuget"
git archive 7e2f74c0783c11e92b8efb7e1f84a8759e25e001 | tar -xf - -C "$inputs/synapse"
dotnet build backends/roslyn-project -c Release --artifacts-path "$b/out" --source "$inputs/nuget" -warnaserror
cp -R "$b/out/bin/RoslynProject/release" "$inputs/csharp"
.venv/bin/python - "$b" <<'PY'
import json,shutil,sys
from pathlib import Path
base=Path(sys.argv[1])
assets=json.loads((base/"out/obj/RoslynProject/project.assets.json").read_bytes())
(cache,)=assets["packageFolders"]
for name, meta in assets["libraries"].items():
    archive=name.lower().replace("/",".")+".nupkg"
    shutil.copyfile(Path(cache)/meta["path"]/archive,base/"inputs/nuget"/archive)
PY
.venv/bin/python -I research/navigation/pack91.py prepare "$b"
mkdir -p "$b/research/navigation"
cp research/navigation/native93.py research/navigation/native94.py "$b/research/navigation/"
for arm in linked local; do
  sh research/navigation/host91.sh "$b" "$arm" native95 > "$logs/$arm.log" 2> "$logs/$arm.err" || {
    tail -10 "$logs/$arm.log" | cut -c1-160
    tail -16 "$logs/$arm.err" | cut -c1-205
    exit 1
  }
  grep -E '^(compiled|description|structural|stage|visible|after save|doctor|restart|verified|withheld|final writes)' "$logs/$arm.log"
done
.venv/bin/python -I research/navigation/pack91.py check "$b"
)
```
