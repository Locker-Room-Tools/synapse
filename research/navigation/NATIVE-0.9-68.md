# 0.9 cycle 68 · C# build membership

The [updated Roslyn helper](../../backends/roslyn-project/Program.cs)
reports the source documents of the loaded solution. Trusted C# path
requests now use the [same coverage check as Go](NATIVE-0.9-67.md).
The [installed replay](native68.py) switched a caller from
`outside-build` to `found` and back by editing only App.csproj.

## Which files count

The previous build inventory combines documents, project files, restore
assets and local MSBuild imports. The fixture imports XML from
Metadata.cs and removes it from Compile. The file remains a hashed
input in both configurations. Filtering that inventory by extension
would incorrectly include it.

The helper collects the sorted union of Roslyn project documents in
the same loop used to verify source text. Both description and export
carry this list. The [adapter](../../src/synapse/core/semantics/roslyn.py)
checks that each entry is a captured C# file in the build inventory
and validates call locations against the document set. An export must
match the described build before publication. The watcher still
tracks the full candidate inventory.

We compared every path against the union of MSBuild Compile items
after the Compile target in design-time mode for App.csproj and
Lib/Lib.csproj. Both projects used Debug and net11.0. Matching counts
include four SDK-generated documents.

| App project setting | Hashed inputs | Roslyn documents | MSBuild Compile paths | Set difference |
|---|---:|---:|---:|---:|
| Include Removed.cs | 17 | 8 | 8 | 0 |
| Remove Removed.cs | 16 | 7 | 7 | 0 |

## Installed results

The same wheel ran with the cycle 46 helper and the new helper in
separate managed slots. Each session exposed the two default tools.

| Request | Earlier helper, excluded | Updated helper, excluded | Updated helper, included |
|---|---|---|---|
| Entry.Start to Library.Leaf across a project reference | found | found | found |
| Extra.Hidden to Library.Leaf | not-found | outside-build | found |
| Quiet.Silent to Library.Leaf, no outgoing calls | not-found | not-found | not-found |
| Entry.Inactive in a disabled branch to Library.Leaf | not-found | not-found | not-found |

With the updated helper, the excluded file was identified in all three
roles before inclusion and again after removal. Each edit withdrew the
old graph and produced a distinct generation. Structural inspection
returned the hidden caller's source throughout. All fixture source
files stayed unchanged.

Older helpers omit the document field, so membership remains unknown.
An explicitly empty document set is distinct from an absent field.
[Protocol tests](../../tests/core/semantics/test_roslyn.py) reject
invalid inventories, changed exports and sites outside the selected
documents. A [watch test](../../tests/core/watch/test_semantic.py)
supersedes a delayed export, fails its replacement and verifies that
only the final successful generation republishes membership.

The check operates at file level across the loaded solution. It cannot
establish which conditional declaration is active, distinguish the
same document compiled under two different projects or grant trust
to another workspace. The experiment did not change watch inputs,
project routing or how the host provisions tools.

## Regression controls

- The fixed Serilog comparison preserved all 16 outcomes, including
  14 direct hits and two misses. One miss reached the depth limit.
- Cycles 28, 29, 36, 46 and 47 passed with the updated helper. They
  exercised project references, overloads, failed imports, compiler
  errors, shared bodies and target changes.
- The installed cycle 67 replay preserved all 50 UUID outcomes and ten
  normalized controls. Excluded Go paths stopped the status-only
  client after one request. Both mixed workspace passes succeeded.

The full run passed 3,281 tests with 20 skips and one AnyIO pytest
deprecation warning. The helper built with zero warnings. Ruff and
strict mypy passed. A second clean build reproduced the document
sets, live project edits and all Serilog outcomes.

[Cycle 69](NATIVE-0.9-69.md) compared the TypeScript program with
its captured inputs.

## Reproduction

Run from the worktree on macOS arm64 with Python 3.14.4, SDK 11.0.100,
cached dependencies, local grammars, the [cycle 46 helper](NATIVE-0.9-46.md#reproduction)
and the cycle 05 Serilog checkout. The Go and mixed controls also
require the [cycle 67 caches](NATIVE-0.9-67.md#reproduction) and
the cycle 66 prototype environment. Keep assertions enabled.
The temporary cache links let the original cycle 46 driver use the
new build without overwriting the old one.

```sh
(
  set -eu
  umask 077
  b=$(mktemp -d "$PWD/.ai/cycle68.XXXXXX")
  mkdir -p "$b/csharp/offline"
  py="$b/venv/bin/python"
  old="$PWD/.ai/cycle46/csharp/out/bin/RoslynProject/release"
  helper="$b/csharp/out/bin/RoslynProject/release"
  export SYNAPSE_DATA_DIR="$b/data" SYNAPSE_NO_IGNORE_BOOTSTRAP=1 SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
  export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1
  export DOTNET_NOLOGO=1 MSBUILDDISABLENODEREUSE=1 GOTOOLCHAIN=local GOWORK=off GOPROXY=off GOSUMDB=off CGO_ENABLED=0 GOENV=off GOFLAGS=""
  dotnet build backends/roslyn-project -c Release --artifacts-path "$b/csharp/out" --source "$b/csharp/offline" -warnaserror
  uv build --offline --wheel --out-dir "$b/dist"
  uv venv --offline --python .venv/bin/python "$b/venv"
  uv pip install --offline --python "$py" "$b"/dist/*.whl watchfiles > "$b/install.log" 2>&1
  run_cycle() {
    number="$1"
    shift
    uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m "research.navigation.native$number" "$@" > "$b/replay$number.log" 2>&1 || { tail -32 "$b/replay$number.log"; exit 1; }
    echo "Cycle $number passed"
    grep -v '^Processing' "$b/replay$number.log" | tail -6
  }
  run_cycle 68 "$b" "$old"
  run_cycle 28 "$(command -v dotnet)" "$helper/RoslynProject.dll"
  run_cycle 29 "$py" "$(command -v dotnet)" "$helper/RoslynProject.dll" \
    "$PWD/.ai/cycle05/roots/serilog-4.2.0"
  run_cycle 36 "$b"
  run_cycle 47 "$b"
  cache=$(mktemp -d "$PWD/.ai/cache68.XXXXXX")
  ln -s "$b" "$cache/cycle46"
  ln -s "$PWD/.ai/cycle05" "$cache/cycle05"
  run_cycle 46 "$cache"
  unlink "$cache/cycle46"
  unlink "$cache/cycle05"
  rmdir "$cache"
  run_cycle 67 "$PWD/.ai" "$PWD/.ai/cycle64/venv/bin/python" "$PWD/.ai/cycle66/venv/bin/python" "$py"
)
.venv/bin/python -m pytest -q tests research/navigation
.venv/bin/python -m mypy --strict src tests
```
