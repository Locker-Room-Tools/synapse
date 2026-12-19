# 0.9 cycle 47 · C# target framework selection

**Keep automatic selection limited to one restored and evaluated target.**
Two independently compiled targets used the same project, C# source
and restore bytes. At one physical call site they selected different
overloads. One target also omitted a call. The installed host has no
signal identifying which of these builds the caller intends.

## Independent builds

The [replay](native47.py) restored both targets together from a local
source. It built each separately in Debug with `--no-restore -f` and ran
each assembly. The explicit Roslyn control supplied the target to
MSBuild. The managed control let MSBuild evaluate the project without
forcing that choice. It returned `unsupported SDK project` for both
requests. The assets file remained byte-identical across the two builds.

| Checked evidence | net9.0 | net11.0 |
| --- | --- | --- |
| Program output | `1 11 0` | `1 22 40` |
| Same → Common at line 8 | Common at 9 | Common at 9 |
| Choose → Pick at line 10 | Pick(int) at 11 | Pick(long) at 12 |
| Optional → Extra at line 16 | Excluded by compilation | Extra at 21 |
| Direct calls bound, including three in Main | 5/5 | 6/6 |
| Language and target symbol | CSharp13, NET9_0 | CSharp14, NET11_0 |
| Reference identity digest prefix | A321BA895BAF2107 | 281FF35857142F08 |

The target controls the type alias used in `Pick(default(Key))` at
byte offset 184. Both overloads exist in both compilations. The second
build's evidence was stale against the first snapshot. The external
Console.WriteLine call was unavailable in both.

Each explicit description captured App.csproj, Program.cs,
obj/App.csproj.nuget.g.props, obj/App.csproj.nuget.g.targets and
two files under `obj/Debug/<target>`, the framework assembly attributes
and App.AssemblyInfo.cs. Both used Debug optimization, nullable disabled
and no project references. The driver prints the full reference digest
and defines. It checks the restore file separately. The installed
selector also tracks restore assets as project inputs.

## Installed lifecycle

The [cycle 46 wheel and helper](NATIVE-0.9-46.md#reproduction) ran
over stdio against a separate copy. Only the driver changed the project
and restored assets. Program.cs stayed unchanged.

| Input | Already selected server | New session at that point |
| --- | --- | --- |
| Single net11.0 | Generation 1, long and Extra | Verified |
| Delete project.assets.json | Old route unavailable | Structural, file stayed missing |
| Replace exact assets | Generation 2, long and Extra | |
| Restore both targets | All four queries unavailable | Same four replies as the structural peer |
| Restore only net9.0 | Generation 3, int, no long or Extra | |
| Restore only net11.0 | Generation 4, long and Extra, no int | |

Each generation retained the common path. The four wrong overload
checks and the net9.0 Extra check returned no path without hitting a
traversal limit. Project edits withdrew the old answer before the
matching restore. A session started with two
targets stayed structural after the project narrowed to one target.
Restart such a session to repeat startup selection. The structural
peer continued to return its original common path throughout.

## Prepared Serilog control

The [single-target preparation](native29.py) removes packaging
dependencies from a disposable copy of Serilog 4.2.0. The replay
restored net8.0 and net9.0 together on this copy. Both compiled
offline. Roslyn selected CSharp14 and 121 inputs in each, with
reference digest prefixes A258E571FFA067B0 and A321BA895BAF2107.
All **581** direct sites matched by file, byte offset, caller and
target handle. This agreement is specific to these builds. It does
not establish which framework is active on another project.

## Regression controls

The [constructor control](native36.py) retained twelve exclusions
in each of five generations and withdrew evidence on CS0121 and
CS0103. The [shared-body control](native46.py) retained three
generations and bound 581/581 and 562/562 direct calls on the
prepared single-target Serilog copies.

The [five-language replay](native34.py) matched all 159 recorded
rows from cycle 46, covering 146 ordered cases, three depth limits
and ten batch and site summaries. It retained 131/136 verified
pairs, 75/136 structural pairs and 215/221 labelled sites. The first
run reached the 90-second wait limit for Rust during concurrent C#
work. The retry passed with the original limit and case order.
The cause of the timeout remains unconfirmed.

Ruff and strict mypy passed on the new driver. The focused Roslyn,
project selection, semantic watch and path suites passed 103 tests
with one AnyIO pytest deprecation warning.

## Decision

The [selector](../../src/synapse/core/watch/project.py) reads
`originalTargetFrameworks` as a restore inventory. Neither list order
nor a successful build authorizes a default. Combining the two graphs
would report an impossible overload on each target. Taking only the
intersection would lose valid target-specific paths. Leave managed
selection unchanged until the host supplies a trustworthy active
build identity and invalidates it on changes. Keep this decision
internal to Synapse and preserve both MCP tools.

## Reproduction

Use the [cycle 46 prerequisites](NATIVE-0.9-46.md#reproduction),
including its locally built wheel, helper, corpus and complete offline
Cargo home. This macOS run used Python 3.14.4, SDK 11.0.100 and
installed targeting packs for .NET 8, 9 and 11. Run only on trusted
inputs. The driver executes the fixture assemblies and MSBuild targets.

```sh
umask 077
b="$PWD/.ai/cycle47"
prev="$PWD/.ai/cycle46"
mkdir -p "$b"
helper="$prev/csharp/out/bin/RoslynProject/release"
export SYNAPSE_DATA_DIR="$b/data" SYNAPSE_NO_IGNORE_BOOTSTRAP=1
export SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1
export DOTNET_NOLOGO=1 MSBUILDDISABLENODEREUSE=1 GOPROXY=off GOSUMDB=off
export CARGO_HOME="$PWD/.ai/cycle43/complete" CARGO_TARGET_DIR="$b/full-target"
export RUSTUP_TOOLCHAIN=stable CARGO_NET_OFFLINE=true CARGO_BUILD_JOBS=4
export CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
export DYLD_LIBRARY_PATH="$(rustc --print sysroot)/lib"
replay_cycle() {
  module="research.navigation.native$1"
  shift
  uv run --offline --no-sync --with tiktoken==0.14.0 python -m "$module" "$@"
}
replay_cycle 47 "$prev"
replay_cycle 36 "$prev"
replay_cycle 46 "$PWD/.ai"
replay_cycle 34 "$PWD/.ai" "$prev/venv/bin/python" "$helper"
.venv/bin/python -m pytest -q tests/core/watch/test_project.py \
  tests/core/watch/test_semantic.py tests/core/semantics/test_roslyn.py \
  tests/core/navigation/test_backend_path.py tests/core/navigation/test_call_path.py \
  tests/core/navigation/test_path_source.py
```

[Cycle 48](../NEXT.md#09-cycle-48--python-environment-selection)
will check how interpreter environments affect Python import selection.
