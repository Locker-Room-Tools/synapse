# 0.9 cycle 46 · C# conditional signatures

On the prepared Serilog 4.2.0 net9.0 project, Synapse bound **581/581**
direct calls exported by Roslyn, up from 568/581. All 13 recovered
sites shared a method body across two conditional signatures. The
denominator excludes 179 declarations and 544 unavailable facts.
The result says nothing about completeness across the original
project's target frameworks.

## Where the calls went

With FEATURE_SPAN enabled, Roslyn selected the first signature.
The structural parser ended that method at its header and attached
the block after `#endif` to the method under `#else`. The two methods
had different handles. Rejecting calls outside the indexed caller's
range accounted for every invalid binding in the batch.

| Method in Capturing/ | Enabled header | Alternate header | Block | Call lines |
| --- | ---: | ---: | --- | --- |
| MessageTemplateProcessor.Process | 30 | 32 | 34–37 | 35, 36 |
| PropertyBinder.ConstructProperties | 38 | 40 | 42–55 | 46, 52, 54 |
| PropertyBinder.ConstructPositionalProperties | 58 | 60 | 62–92 | 66, 69, 71, 78, 86 |
| PropertyBinder.ConstructNamedProperties | 95 | 97 | 99–125 | 108, 116, 121 |

The [helper](../../backends/roslyn-project/CallFact.cs) supplies an
optional block range for direct calls in the active method. Roslyn
still selects both endpoints. The [adapter](../../src/synapse/core/semantics/roslyn.py)
converts UTF-16 positions to byte offsets against the captured bytes.
When a call falls outside its indexed owner, [binding](../../src/synapse/core/semantics/evidence.py)
requires the same file, container, method name, exact indexed site,
adjacent `#else` and `#endif` boundaries and an exact match between
the compiler block and the alternate method's parsed block.

Only the in-memory edge uses the active caller ID. Path traversal
and source excerpts use the verified block extent for that edge.
The structural index, public handles and two MCP tools stay unchanged.
Withholding the range reproduced all 13 rejections. An older helper
therefore retains the previous gap. Comments between the checked
boundaries, more complex directives and expression bodies are outside
this recovery rule.

## Configuration changes

The [replay](native46.py) compiled a separate copy of a net11.0
fixture and observed 11 with FEATURE_SPAN and 22 without it. The
installed stdio session changed only the project file. The C# bytes
retained their BOM, CRLF and non-BMP character before the call.

| Generation | FEATURE_SPAN | Start → Run → Pick declaration lines | Hop lines | Excluded pairs |
| ---: | --- | --- | --- | ---: |
| 1 | On | 15 → 5 → 13 | 15, 10 | 5/5 |
| 2 | Off | 15 → 7 → 14 | 15, 10 | 5/5 |
| 3 | On | 15 → 5 → 13 | 15, 10 | 5/5 |

Both edits withdrew the prior route before publishing a new generation.
The site stayed at 10:27. With the first signature active, source focus
returned lines 9–11. The structural peer returned the same path payload
throughout. No exclusion hit a traversal limit.

The Serilog audit repeated all 13 owner checks in both configurations.
Disabling FEATURE_SPAN changed the exported inventory to 562 calls.
All 562 bound through the regular range check. A separate installed
Serilog session followed Process → ConstructProperties →
ConstructNamedProperties from headers 30/38/95 to 32/40/97. Both
routes used lines 36 and 54. The inactive Process produced no path.

## Controls

The five-language comparison against the cycle 45 wheel and cycle 36
helper preserved all 146 ordered cases, including ten exclusions, and
the three depth limits. Only the Serilog batch binding count changed.
All 13 sites were outside the fixed labels. The prepared projects
retained 75/136 structural pairs, 131/136 verified pairs and 215/221
bound labelled sites. Serilog retained 14/14 verified pairs and 23/23
labelled sites.

The project-reference control retained its overload choices. The
constructor control passed all twelve exclusions in each of five
generations and withdrew paths on CS0121 and CS0103.
The [installed lifecycle control](native29.py) stopped at the blocked
helper handshake during a concurrent test run. An isolated rerun passed
withdrawal on missing assets, worker cancellation, peer continuity and
restart with unchanged assets. The cause of the first handshake failure
remains unconfirmed.

The helper built with zero warnings. Ruff, formatting and strict
mypy passed. The full tests and research/navigation run passed
3,244 tests with 20 skips and one AnyIO pytest deprecation warning.
This includes the structural review code that calls the two-argument
form of the path range check.

## Reproduction

Use the [cycle 45 offline corpus](NATIVE-0.9-45.md#reproduction),
the [restored C# prerequisites](NATIVE-0.9-29.md#reproduce) and trusted
inputs only. The fixture runs local C# code. This run used .NET SDK
11.0.100 and Python 3.14.4 on macOS. The local development wheel still
declares version 0.8.0. Rebuild the helper alongside it.

```sh
umask 077
b="$PWD/.ai/cycle46"
mkdir -p "$b/csharp/offline"
export SYNAPSE_DATA_DIR="$b/data" SYNAPSE_NO_IGNORE_BOOTSTRAP=1
export SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1
export DOTNET_NOLOGO=1 MSBUILDDISABLENODEREUSE=1 GOPROXY=off GOSUMDB=off
export CARGO_HOME="$PWD/.ai/cycle43/complete" CARGO_TARGET_DIR="$b/full-target"
export RUSTUP_TOOLCHAIN=stable CARGO_NET_OFFLINE=true CARGO_BUILD_JOBS=4
export CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
export DYLD_LIBRARY_PATH="$(rustc --print sysroot)/lib"
dotnet build backends/roslyn-project -c Release --artifacts-path "$b/csharp/out" \
  --source "$b/csharp/offline" -warnaserror
helper="$b/csharp/out/bin/RoslynProject/release"
uv build --offline --wheel --out-dir "$b/dist"
uv venv --offline --python .venv/bin/python "$b/venv"
py="$b/venv/bin/python"
uv pip install --offline --python "$py" "$b"/dist/*.whl watchfiles
replay_cycle() {
  module="research.navigation.native$1"
  shift
  uv run --offline --no-sync --with tiktoken==0.14.0 python -m "$module" "$@"
}
replay_cycle 46 "$PWD/.ai"
replay_cycle 36 "$b"
replay_cycle 28 "$(command -v dotnet)" "$helper/RoslynProject.dll"
replay_cycle 29 "$py" "$(command -v dotnet)" "$helper/RoslynProject.dll" \
  "$PWD/.ai/cycle05/roots/serilog-4.2.0"
replay_cycle 34 "$PWD/.ai" "$py" "$helper"
```

[Cycle 47](../NEXT.md#09-cycle-47--c-target-framework-selection)
will compare independently restored C# targets and check whether
the host can identify an active framework before widening selection.
