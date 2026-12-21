# 0.9 cycle 99 · Offline Roslyn delivery

**Prefer the complete approved Release directory on a host with
a compatible .NET SDK.** Both the prebuilt and source installations
verified a cross-file call and recovered after a save. The prebuilt
installation needed no helper NuGet packages. A clean helper build
needed all 18 archives below. The probe project had its own explicit
restore with zero package dependencies.

## Delivery comparison

The [replay](native99.py) ran the same installed wheel in two
fresh homes on macOS arm64 with SDK 11.0.100. The [launcher](host91.sh)
blocked outbound IP and access to the checkout and developer NuGet
cache. Each arm had an independent tool store, project directory,
NuGet package and HTTP caches, 36 Python wheels and the 67 cached
grammars used for offline Codex installation.

| Input or result | Prebuilt | Source |
| --- | ---: | ---: |
| Full staged files | 108 | 108 |
| Staged bytes | 26,548,601 | 26,547,617 |
| Source distribution bytes | 0 | 2,132,175 |
| Helper NuGet archives | 0 | 18 |
| Archive bytes for helper dependencies | 0 | 31,006,944 |
| Probe project NuGet packages | 0 | 0 |

The source arm extracted only RoslynProject.csproj, Program.cs,
CallFact.cs and the linked ../roslyn/PointFact.cs. It kept the
[build output separate](NATIVE-0.9-97.md#clean-installation). The
prebuilt arm received the [cycle 97](NATIVE-0.9-97.md#reproduction)
Release tree, with no source distribution or helper feed.

**Reproducibility.** An ordinary rebuild in a different directory
matched 106 of the 108 files by content. RoslynProject.dll and
RoslynProject.pdb differed. Mapping the temporary root to `/_` with
`PathMap` yielded identical inventories in two independent reference
builds and the isolated source build. The [documented command](../../docs/installation.md#offline-roslyn-helper-for-the-development-build)
also reproduced all 108 mapped files. The earlier prebuilt output
used a different path policy. Its copy also had a more restrictive
mode on the native apphost. The two arms therefore use separate
pinned inventories. The driver checks names, modes, sizes and SHA-256
before staging.

## Offline package feed

The four direct dependencies come from the [helper project](../../backends/roslyn-project/RoslynProject.csproj).
The builder matched the previous assets file to NuGet content metadata
and separately checked each archive against its cached SHA-512.
The clean build selected exactly these 18 packages. Removing each
archive in turn and restoring with a fresh package directory,
fresh output and HTTP caching disabled produced NU1101 naming the
omitted package in all 18 trials.

| Package | Version | Dependency |
| --- | --- | --- |
| Humanizer.Core | 2.14.1 | Transitive |
| Microsoft.Build.Framework | 17.11.48 | Direct |
| Microsoft.Build.Locator | 1.11.2 | Direct |
| Microsoft.CodeAnalysis.Analyzers | 5.9.0-1.26328.17 | Transitive |
| Microsoft.CodeAnalysis.Common | 5.9.0 | Transitive |
| Microsoft.CodeAnalysis.CSharp | 5.9.0 | Transitive |
| Microsoft.CodeAnalysis.CSharp.Workspaces | 5.9.0 | Direct |
| Microsoft.CodeAnalysis.Workspaces.Common | 5.9.0 | Transitive |
| Microsoft.CodeAnalysis.Workspaces.MSBuild | 5.9.0 | Direct |
| Microsoft.Extensions.DependencyInjection | 10.0.1 | Transitive |
| Microsoft.Extensions.Logging | 10.0.1 | Transitive |
| Microsoft.VisualStudio.SolutionPersistence | 1.0.52 | Transitive |
| System.Composition | 10.0.1 | Transitive |
| System.Composition.AttributedModel | 10.0.1 | Transitive |
| System.Composition.Convention | 10.0.1 | Transitive |
| System.Composition.Hosting | 10.0.1 | Transitive |
| System.Composition.Runtime | 10.0.1 | Transitive |
| System.Composition.TypedParts | 10.0.1 | Transitive |

This is the tested set for this helper and SDK. The fixture used
the SDK's net11.0 targeting pack and an empty local feed. Real projects
must supply their own dependencies and restore assets. Synapse never
performed a restore during navigation.

## Activation and edits

1. The [existing staging check](host88.py) copied the candidate to a
   private store, checked its inventory and verified a call in a
   separate restored fixture before selecting v1. The test grant
   applied only to that fixture. Staging and untrusted navigation
   left the target project's file contents and membership unchanged.
2. With the target granted separately, Roslyn verified Probe.Start
   at Probe.cs line 3 calling Engine.Leaf in Engine.cs. Removing
   `BuildHost-netcore/Microsoft.CodeAnalysis.Workspaces.MSBuild.BuildHost.dll`
   still allowed `--info` to report the expected protocol. Both arms
   rejected that candidate before publishing v2. After the failure
   controls the active file retained its inode, v1 remained selected
   and the store inventory was unchanged.
3. New trusted and untrusted sessions read `Leaf() + 0` and then
   `Leaf() + 1` on the same handles after an atomic save. The trusted
   path returned the edited call site in a new generation. Without a
   grant the structural search returned `not-found` both times for
   this using-static call. Both default tools remained available.
   Codex configuration and the selected tool files stayed unchanged.
4. The first trusted evaluation left five files under
   `obj/Debug/net11.0` in both arms. These were the target framework
   attributes, assembly info source, assembly info inputs cache,
   generated editorconfig and assets cache. After the edit only
   Probe.cs differed from this snapshot. The restored project.assets.json
   retained its bytes, inode and mtime. File snapshots cannot detect
   temporary writes.

The staged installer is a single-writer research fixture. These local
reference digests do not establish publisher provenance. The experiment
did not trim output files or test other platforms or SDK versions.
No production logic, implicit downloads, grants or MCP contracts
changed. [Cycle 100](NATIVE-0.9-100.md) tested independent delivery
of TypeScript and Pyright.

## Reproduction

Use the [cycle 91 host setup](NATIVE-0.9-91.md#inputs-and-host),
Python 3.14.4, uv 0.11.6 and the original local NuGet package cache
on the preparation machine. Set PREVIOUS to the retained cycle 97
directory with package/ and csharp/out/. Both Python artifacts carry
the development version 0.8.0. The expected wheel SHA-256 is
`26597f4ec9682e7943e67d9ae34b38172c54d6962a68c81c8737d950e97a4613`
and the archive SHA-256 is
`9f260007642df036333539632b928d37a3cca4f628d60ff2ae34705d36c01238`.
Use approved inputs and trusted fixtures. The commands retain the
private directory for inspection.

```sh
(
set -eu
umask 077
b=$(mktemp -d /private/tmp/roslyn99.XXXXXX)
echo "$b"
unset SYNAPSE_TRUSTED_WORKSPACE
test "$(dotnet --version)" = 11.0.100
out="$PREVIOUS/csharp/out"
shasum -a 256 "$PREVIOUS"/package/*.whl "$PREVIOUS"/package/*.tar.gz
mkdir -p "$b/source/inputs/wheels" "$b/binary/inputs/wheels" "$b/source/inputs/nuget"
cp "$PREVIOUS"/package/*.tar.gz "$b/source/inputs/"
cp -R "$out/bin/RoslynProject/release" "$b/binary/inputs/csharp"
.venv/bin/python - "$out/obj/RoslynProject/project.assets.json" "$b/source/inputs/nuget" <<'PY'
import base64, hashlib, json, shutil, sys
from pathlib import Path
assets=json.loads(Path(sys.argv[1]).read_bytes())
(cache,)=assets["packageFolders"]
for name, meta in assets["libraries"].items():
    archive=name.lower().replace("/",".")+".nupkg"
    path=Path(cache)/meta["path"]/archive
    assert json.loads((path.parent/".nupkg.metadata").read_bytes())["contentHash"]==meta["sha512"]
    assert base64.b64encode(hashlib.sha512(path.read_bytes()).digest())==path.with_suffix(".nupkg.sha512").read_bytes().strip()
    shutil.copyfile(path,Path(sys.argv[2])/archive)
PY
for arm in binary source; do
  root="$b/$arm"
  cp "$PREVIOUS"/package/*.whl "$root/inputs/wheels/"
  uv pip install --offline --link-mode=copy --target "$root/resolved" --python .venv/bin/python "$root"/inputs/wheels/*.whl
  cp -R "$(.venv/bin/python -c 'from tree_sitter_language_pack import cache_dir; print(cache_dir())')" "$root/inputs/grammars"
  .venv/bin/python -I research/navigation/pack91.py prepare "$root"
  mkdir -p "$root/research/navigation"
  for name in host57 host60 host88 slots86 native91 native93 native94 pack91; do
    cp "research/navigation/$name.py" "$root/research/navigation/"
  done
done
for arm in binary source; do
  root="$b/$arm"
  sh research/navigation/host91.sh "$root" "$arm" native99 > "$root/run.log" 2> "$root/run.err"
  .venv/bin/python -I research/navigation/pack91.py check "$root"
  grep -E '^(release|evaluation writes|missing|verified |retained)' "$root/run.log"
done
)
```

Ruff and strict mypy passed on the replay. The focused Roslyn, watch,
navigation, doctor, server, staging and packaging suite passed 121
tests with one AnyIO pytest deprecation warning.
