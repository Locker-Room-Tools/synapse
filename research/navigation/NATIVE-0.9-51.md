# 0.9 cycle 51 · TSX call evidence

**One TypeScript provider now serves TS and TSX together.** The
[cycle 50 probe](NATIVE-0.9-50.md#tsx-probe) reproduced the selection
gap on the cycle 49 wheel. The compiler could already identify an
ordinary invocation inside a JSX expression. Adding .tsx support
required changes to capture, evidence validation and path routing.
The compiler helper, structural schema and two MCP tools stayed the same.

## What changed

- [Whole-project capture](../../src/synapse/core/watch/project.py)
  now includes .tsx. The [POSIX inventory](../../src/synapse/core/watch/typescript.py)
  counts it towards the 8 MiB threshold for compiler-selected reads.
  Both still reject local JS and JSX inputs.
- The [decoder](../../src/synapse/core/semantics/typescript.py) accepts
  physical .ts and .tsx spans for the owner, site and target. UTF-16
  conversion, spelling checks, declaration exclusions and package
  boundaries still apply.
- The internal workspace declares `path_languages`. The
  [path reader](../../src/synapse/core/navigation/call_path.py)
  checks both endpoints and the optional intermediate symbol. All
  selected languages must belong to one provider to use its graph.
  Partial overlap yields `unavailable`. Disjoint selections stay
  structural. The adapter supplies the languages, so navigation
  needs no TypeScript-specific rule.

## Installed replay

The [driver](native51.py) built a trusted four-file fixture with a
local JSX factory. The factory forwards the numeric property and the
outer element forwards its child. The component, callback and function
named like the intrinsic tag throw if invoked. A separate tsc process
checked the selected files, compiled the fixture to a temporary directory
and Node ran its entry point. Only this test executes fixture code.

The installed wheel served `entry.ts → view.tsx → render.tsx → leaf.ts`.
An emoji before the call tested coordinate conversion. A second layout
added an unselected .tsx file larger than 8 MiB. Both layouts produced
the following sequence.

| render.tsx expression | Compiler and runtime | Verified target | Structural source |
| --- | --- | --- | --- |
| `blue()` | 11 | blue | Available |
| `green()` | 22 | green | Updated |
| `missing()` | TS2304 | Unavailable | Updated |
| `blue()` | 11 | blue | Updated |

The driver checked withdrawal immediately after each save and again
after the failed compilation. A separate structural client observed
each edit. Each valid state had a distinct generation within its session.
All six passed a three-hop path with source, a TSX-only pair and a
route constrained through render. All 24 negative checks returned
`not-found` in the corresponding generation. These covered the unused
leaf, the component tag, the callback value and the intrinsic tag's
namesake. The fixture establishes ordinary calls only. It makes no
claim about rendering or event dispatch in a framework.

## Language Service probe

A [single TypeScript 6.0.3 Language Service](service51.cjs) saw four
in-memory versions of render.tsx in the small fixture. Definition lookup
selected blue at offset 16, green at 53, no target on TS2304 and blue
at 16 again. It also resolved the component name and callback value
in every version. Neither use proves a call.

This feasibility check used the generated fixture and a disk-backed
test host. It did not exercise a production service, measure speed or
verify changes to dependencies. [Cycle 52](../NEXT.md#09-cycle-52--typescript-language-service)
will compare full captured generations before any decision to swap workers.

## Regression controls

The [five-language replay](native34.py) matched all 158 comparison rows
from cycle 50, including 146 ordered cases, two depth limits and ten
batch and site summaries. The totals stayed at 131/136 verified pairs,
75/136 structural pairs and 215/221 labelled sites. The TypeScript
batch retained 115 bound calls and 40 labelled sites.

The focused suites passed 66 tests. Ruff and strict mypy passed for
the 15 touched Python files. Node syntax checking passed for the probe.
The full suite passed 3,260 tests with 20 skips and one AnyIO pytest
deprecation warning. The first run inherited the benchmark's ignore
bootstrap opt-out, breaking three lifecycle tests. A clean run isolated
the remaining cycle 40 expectation. Its test now checks the historical
prototype separately from current TSX capture.

## Reproduction

Use the [cycle 49 prerequisites](NATIVE-0.9-49.md#reproduction),
including the cycle 31 compiler cache, cycle 46 Roslyn helper and
offline build caches. The replay ran on macOS with Python 3.14.4.
Keep the benchmark exports local to the replay. Run pytest in a
clean shell with ignore bootstrap enabled.

```sh
umask 077
b="$PWD/.ai/cycle51"
mkdir -p "$b"
uv build --offline --wheel --out-dir "$b/dist"
uv venv --offline --python .venv/bin/python "$b/venv"
py="$b/venv/bin/python"
uv pip install --offline --python "$py" "$b"/dist/*.whl watchfiles
(
  export SYNAPSE_DATA_DIR="$b/data" SYNAPSE_NO_IGNORE_BOOTSTRAP=1
  export SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
  export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1
  export DOTNET_NOLOGO=1 MSBUILDDISABLENODEREUSE=1 GOPROXY=off GOSUMDB=off
  export CARGO_HOME="$PWD/.ai/cycle43/complete" CARGO_TARGET_DIR="$b/full-target"
  export RUSTUP_TOOLCHAIN=stable CARGO_NET_OFFLINE=true CARGO_BUILD_JOBS=4
  export CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
  export DYLD_LIBRARY_PATH="$(rustc --print sysroot)/lib"
  export NODE_COMPILE_CACHE="$b/node-cache"
  uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native51 "$PWD/.ai"
  uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native34 \
    "$PWD/.ai" "$py" "$PWD/.ai/cycle46/csharp/out/bin/RoslynProject/release"
)
.venv/bin/python -m pytest -q tests research/navigation
```
