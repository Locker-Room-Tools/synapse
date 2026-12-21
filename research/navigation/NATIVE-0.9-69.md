# 0.9 cycle 69 · TypeScript and TSX program membership

Trusted TypeScript paths now report `outside-build` when the selected
program excludes a requested file. An import can put a file back in
scope without changing its source. Structural inspection remains
available throughout. The two default tools and their parameters stay
unchanged.

## Compiler comparison

The [replay](native69.py) compared `tsc --showConfig` and
`tsc --noEmit --listFiles` with the [helper](../../backends/typescript/calls.cjs)
on the same project. An unused file in node_modules pushed the second
copy over 8 MiB to trigger selective discovery. Each row matched the
compiler's exact local file set.

| Capture | Import extra.tsx | Roots | Local program files | Captured outside program |
| --- | --- | ---: | ---: | --- |
| Ordinary | Off | 4 | 8 | Three JSON inputs and extra.tsx |
| Ordinary | On | 4 | 9 | Three JSON inputs |
| Selective | Off | 4 | 8 | Three JSON inputs |
| Selective | On | 4 | 9 | Three JSON inputs |

The roots were entry.ts, switch.ts, quiet.ts and local.d.ts. Entry
imported view.tsx, which imported render.tsx, which imported leaf.ts.
Both TSX files matched `exclude`. A type import in switch.ts brought
in node_modules/pkg/index.d.ts. All four lists also contained 63
external compiler libraries. The three JSON inputs were tsconfig.json
and the two package manifests.

The helper exports sorted workspace paths from `program.getSourceFiles()`
alongside the calls from that program. The [adapter](../../src/synapse/core/semantics/typescript.py)
checks each path against the captured inputs and each call location
against the selection. Declarations can belong to the program but
cannot supply call sites or targets. Both watchers publish the set
with the call generation and keep their original freshness checks.
An absent list leaves membership unknown. An explicit empty list
selects no files.

## Installed checks

The same wheel ran with the previous and current helper in both
layouts. The [path checks](native65.py) used fixed handles, requested
source and verified the generation. Only switch.ts changed.

| Query or edit | Previous helper | Updated helper |
| --- | --- | --- |
| Entry to blue through view and render | Three hops | Three hops |
| Quiet to blue, no calls in quiet.ts | `not-found` | `not-found` |
| Extra outside program as start, via or end | `not-found` | `outside-build` with the corresponding role |
| Add import of extra.tsx | One hop on line 3 | One hop on line 3 |
| Replace import with an invalid call | `unavailable` on refresh | `unavailable` on refresh |
| Restore initial switch.ts | `not-found` | `outside-build` |

Each run published three distinct successful generations. The 12
exclusion responses carried no path nodes, hops or source. Direct
source reads still showed `blue()`. An immediate withdrawal checks
freshness. The [invalid TSX replay](native51.py) separately exercises
compiler failure and repair.

The [alias replay](native31.py) checked that an unselected target
changed status while three selected negative controls kept ordinary
misses. Declaration dependencies, large input discovery, cancellation
and replacement before publication passed in [38](native38.py),
[42](native42.py) and [54](native54.py). The [C#](native68.py) and
[Go](native67.py) controls retained all 16 Serilog and 50 UUID outcomes,
including the separate mixed workspace checks.

Hosts need the updated external helper and a restart for this coverage.
The tests used TypeScript 6.0.3 on macOS arm64. Other compiler versions,
project references, linked packages, non-POSIX layouts and narrower
invalidation remain separate. [Cycle 70](NATIVE-0.9-70.md)
found a Rust counterexample involving `include!`.

## Reproduction

Run in the development worktree with Python 3.14.4, Node 26.13.0,
local grammars and cached packages. The [cycle 31 cache](NATIVE-0.9-31.md#reproduction)
supplies TypeScript and the package fixtures. The last two controls
reuse the [cycle 68 build and caches](NATIVE-0.9-68.md#reproduction).
Keep assertions enabled. The temporary links direct older drivers to
the new wheel without changing earlier installations.

```sh
(
  set -eu
  umask 077
  b=$(mktemp -d "$PWD/.ai/cycle69.XXXXXX")
  py="$b/venv/bin/python"
  export SYNAPSE_DATA_DIR="$b/data" SYNAPSE_NO_IGNORE_BOOTSTRAP=1 SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
  export NODE_COMPILE_CACHE="$b/node-cache"
  export GOTOOLCHAIN=local GOWORK=off GOPROXY=off GOSUMDB=off CGO_ENABLED=0 GOENV=off GOFLAGS=""
  export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1 DOTNET_NOLOGO=1 MSBUILDDISABLENODEREUSE=1
  git show 7e2f74c:backends/typescript/calls.cjs > "$b/old.cjs"
  uv build --offline --wheel --out-dir "$b/dist"
  uv venv --offline --python .venv/bin/python "$b/venv"
  uv pip install --offline --python "$py" "$b"/dist/*.whl watchfiles > "$b/install.log" 2>&1
  run_cycle() {
    number="$1"
    shift
    uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m "research.navigation.native$number" "$@"
  }
  run_cycle 69 "$b"
  cache=$(mktemp -d "$b/controls.XXXXXX")
  ln -s "$PWD/.ai/cycle31" "$cache/cycle31"
  for n in 38 42 51; do
    mkdir "$cache/cycle$n"
    ln -s "$b/venv" "$cache/cycle$n/venv"
  done
  run_cycle 31 "$py" "$(command -v node)" "$PWD/.ai/cycle31/tools/node_modules" --membership
  for n in 38 42 51; do run_cycle "$n" "$cache"; done
  run_cycle 54 "$PWD/.ai"
  ln -s "$PWD/.ai/cycle68/csharp" "$b/csharp"
  run_cycle 68 "$b" "$PWD/.ai/cycle46/csharp/out/bin/RoslynProject/release"
  run_cycle 67 "$PWD/.ai" "$PWD/.ai/cycle64/venv/bin/python" "$PWD/.ai/cycle66/venv/bin/python" "$py"
)
.venv/bin/python -m pytest -q tests research/navigation
.venv/bin/python -m mypy --strict src tests
```
