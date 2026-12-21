# 0.9 cycle 90 · Offline Roslyn upgrades

**Validate the complete Roslyn output by opening a restored project
and checking a call across files.** With the MSBuild host removed,
`RoslynProject.dll --info` still reported the expected protocol and
provider. The offline updater rejected that directory. A separate
installed server pointed directly at the incomplete copy stayed
structural and returned source without starting the helper.

## Installed replay

The [driver](native90.py) tested an unmodified development wheel and
two copies of the same 108-file release output. The [staging check](host88.py)
compared names, modes and SHA-256 digests with a separate reference
tree. Each activation attempt ran an installed server against a
separate restored net11.0 fixture. Start at `Probe.cs:3` had to call
Leaf at `Engine.cs:1` through Roslyn. The fixture grant never enabled
analysis in the user's project.

| Event | Observed outcome |
| --- | --- |
| Remove `BuildHost-netcore/Microsoft.CodeAnalysis.Workspaces.MSBuild.BuildHost.dll` | Rejected before activation. The v1 pointer and selection survived. The isolated control above reproduced the [cycle 63 false positive](NATIVE-0.9-63.md#incomplete-installations) for the version probe. |
| Exit after publishing v2 and before replacing active | The v1 pointer retained its inode. A fresh server verified the original call through v1. |
| Retry and save `Leaf() + 1` | The updater reused the v2 helper and build host inodes. Both open servers verified the edit from their own directories. |
| Roll back to v1 and save `Leaf() + 2` | Both original sessions and a new v1 session verified the edit. A further ordinary restart verified it again. |

The [observer](host63.py) left selection to the installed server.
[Checks](native63.py) matched the resolved dotnet executable, helper
path, working directory and arguments. All five calls checked after
saves advanced the session generation and returned current source.
An untrusted session saw both edits, kept structural path scope and
launched no observed Roslyn helper. All sessions listed only orient
and inspect. Three trusted doctor checks advertised verified paths.
Two untrusted checks and the incomplete installation reported
structural navigation only.

## Project writes

The driver restored the fixture from a local source before measuring
and checked that `obj/project.assets.json` identified that project.
The server did not run restore. Staging, the missing-host control,
untrusted startup and doctor left the target file inventory unchanged.
The first trusted analysis added five files under `obj/Debug/net11.0/`.

- `.NETCoreApp,Version=v11.0.AssemblyAttributes.cs`
- `Probe.AssemblyInfo.cs` and `Probe.AssemblyInfoInputs.cache`
- `Probe.GeneratedMSBuildEditorConfig.editorconfig`
- `Probe.assets.cache`

The five generated files kept the same contents and modes through
update and rollback. The deliberate edits changed `Probe.cs`. All five original NuGet files
retained their contents and modes. The assets JSON also retained its
inode and modification time. Both installation inventories matched
the reference at the end. These snapshots cannot exclude temporary
writes between observations. Keep MSBuild evaluation behind the
explicit workspace grant.

## Rollout decisions for 0.9.0

**Keep the two MCP tools and ordinary structural setup.** The
[installed selector](../../docs/installation.md#optional-tool-directories)
supports fixed paths and separate v1/v2 directories. The experiments
used a private single-writer store. The wheel does not provide the
experimental updater, approve downloads or grant workspace trust.
New servers select the active directory. Existing sessions can launch
its previous tools again after a save. Retain old files until those
sessions exit.

| Family | What must travel together | Remaining rollout decision |
| --- | --- | --- |
| [Go](NATIVE-0.9-87.md) | Approved platform helper and a compatible external SDK | Choose how the host supplies GOROOT to existing launches. The current reader ignores the experimental SDK record. Coordinate migration before portable helpers or new directory names. |
| [Rust](NATIVE-0.9-88.md) | Pinned rust-analyzer and SCIP decoder packages | Validate the host Rust sources, offline dependencies and Node. Keep the analyzer and decoder on the same selection. |
| [C#](#installed-replay) | Roslyn release directory including its MSBuild host | Require a compatible .NET SDK, single restored target and trusted evaluation. Account for design-time output in the checkout. |
| [TypeScript and TSX](NATIVE-0.9-89.md) | Driver and pinned compiler with declarations | Keep the Node runtime external. Compare compiler changes on identical tasks before changing the pin. |
| [Python](NATIVE-0.9-89.md) | Complete Pyright package with its language server | Keep selection independent of TypeScript. Match the project to the server interpreter and restart after environment changes. |

The remaining common gap is delivery. The experiments used prepared
local inputs and trusted reference copies on macOS arm64. They do
not establish artifact provenance, Linux or Windows support, safety
under competing updaters or compatibility across compiler versions.
The [delivery rehearsal](NATIVE-0.9-91.md) tested the local inputs
in fresh host directories outside the checkout.
Keep automatic cleanup and mixed-root analysis separate.

## Reproduction

Use macOS arm64, Python 3.14.4, .NET SDK 11.0.100, runtime 11.0.0,
Roslyn 5.9.0, local NuGet and Python caches, grammars and tokenizer.
Keep assertions enabled. Use only a trusted checkout. The command
builds the worktree helper against an empty local package source
with cached dependencies. The wheel matched cycle 89 at SHA-256
`5823ad1f772f92ac7e1f36ac8022a8f0d50d72f47a252abaa0f98a0921499787`.

```sh
(
  set -eu
  umask 077
  b=$(mktemp -d /private/tmp/roslyn90.XXXXXX)
  logs="$b"
  export SYNAPSE_NO_IGNORE_BOOTSTRAP=1 SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
  export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1
  export DOTNET_NOLOGO=1 MSBUILDDISABLENODEREUSE=1 REPLAY_OBSERVE_ONLY=1
  unset SYNAPSE_TRUSTED_WORKSPACE
  uv build --offline --wheel --out-dir "$b/dist"
  uv venv --offline --python .venv/bin/python "$b/venv"
  py="$b/venv/bin/python"
  uv pip install --offline --python "$py" "$b"/dist/*.whl watchfiles
  mkdir -p "$b/offline" "$b/approved" "$b/artifact"
  dotnet build backends/roslyn-project -c Release --artifacts-path "$b/out" --source "$b/offline" -warnaserror
  cp -R "$b/out/bin/RoslynProject/release" "$b/approved/csharp"
  cp -R "$b/approved/csharp" "$b/artifact/"
  shasum -a 256 "$b"/dist/*.whl "$b/approved/csharp/RoslynProject.dll"
  (cd "$b/approved/csharp" && dotnet RoslynProject.dll --info)
  "$py" --version
  dotnet --version
  find "$b/approved/csharp" -type f |wc -l
  uv run --offline --no-sync --with tiktoken==0.14.0 python -u \
    -m research.navigation.native90 "$b" > "$logs/final.log" 2> "$logs/final-server.log"
  grep -E '^(restore|csharp|project|preserved|rejected|doctor)' "$logs/final.log"
)
.venv/bin/python -m pytest -q tests/core/semantics/test_roslyn.py tests/core/watch/test_watch_backend.py research/navigation/test_native89.py tests/core/semantics/test_pyright.py tests/core/semantics/test_typescript.py tests/core/watch/test_typescript.py research/navigation/test_native88.py research/navigation/test_native61.py tests/core/semantics/test_rust_scip.py research/navigation/test_native86.py research/navigation/test_native60.py research/navigation/test_native85.py research/navigation/test_native84.py research/navigation/test_native63.py tests/cli/test_doctor.py tests/core/watch/test_project.py tests/core/watch/test_semantic.py tests/core/semantics/test_go.py tests/core/navigation/test_backend_path.py tests/mcp/test_server.py
```

The focused suite passed 280 tests with the existing AnyIO pytest
deprecation warning. Ruff and strict mypy passed on the research
changes, worktree source and tests.
