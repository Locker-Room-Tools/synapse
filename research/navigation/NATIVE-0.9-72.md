# 0.9 cycle 72 · Python diagnostic isolation

**Decision.** Keep the project-wide Pyright diagnostic check. A
research filter kept calls if their caller, intervening imports and
target had no diagnostic errors. Of 42 calls retained, 39 matched
CPython, two ran a different function and one caller failed to import.
A separate clean configuration exposed the same target disagreement
in the installed server.

## Fixed comparison

The [replay](native72.py) used three single-hop queries in a generated
project. The first call passes through a re-export, the second imports
the same function directly and the third calls a local function.

| Site | Binding files observed in the clean export | Baseline target |
| --- | --- | --- |
| client.entry | client.py, package/bridge.py, core.py | core.leaf |
| direct.direct | direct.py, core.py | core.leaf |
| local.stable | local.py | local.fixed |

The driver changed one file at a time in the order below. Each file
received an assignment type error, a missing import and a syntax error
in separate runs. Each run ended with a repair. Counts refer to
site queries across these states, with three queries per state.

| Fault location | Queries | Candidate kept | CPython agreed | Other target | Import failed among kept |
| --- | ---: | ---: | ---: | ---: | ---: |
| spare.py, unimported | 9 | 9 | 9 | 0 | 0 |
| client.py, caller | 9 | 6 | 6 | 0 | 0 |
| core.py, shared target | 9 | 3 | 3 | 0 | 0 |
| package/bridge.py, re-export | 9 | 6 | 6 | 0 | 0 |
| api.pyi, unrelated stub | 9 | 9 | 9 | 0 | 0 |
| package/speed.py, package setting | 9 | 9 | 6 | 2 | 1 |
| **Total** | **54** | **42** | **39** | **2** | **1** |

The installed wheel ran unmodified over stdio. Every fault withdrew
the independent local path on the first request. All 54 queries after
the diagnostic probe returned `unavailable` without stale evidence.
Structural reads still showed the local caller. Each repair restored
all three original paths together in a fresh generation.

## What remained observable

A separate disposable worker recorded full diagnostic reports and
let the [adapter](../../src/synapse/core/semantics/pyright.py) continue
to call hierarchy queries. It supplied no declarations for a source
that failed syntax parsing. The usual highlight, definition, reference
and physical location checks still applied. The driver recorded the
modules returned by definition requests and verified the expected
binding files for each offered site. It discarded any offer touching
an erroneous document. Every comparison used a fresh export and the
same captured bytes throughout. No candidate batch entered the server.

| Fault | Sites | Adapter offers before filtering | Kept | CPython executed across all sites | Kept and matched |
| --- | ---: | ---: | ---: | ---: | ---: |
| Assignment type | 18 | 18 | 14 | 18 | 13 |
| Missing import | 18 | 18 | 14 | 14 | 13 |
| Syntax | 18 | 14 | 14 | 13 | 13 |
| **Total** | **54** | **50** | **42** | **45** | **39** |

Only the offline reference executed the generated fixture. An isolated
CPython process per query profiled the callee's physical file and
function name. The comparison used the declaration bytes at the
exported destination because the hierarchy can display the imported
alias `forward` for `leaf`. An import failure counts separately from
an executed call with a different destination.

## Counterexample

The initializer of package imports bridge and speed. It replaces
`bridge.forward` with `fallback.slower` if speed is unavailable or
its ready flag is false. Neither the initializer nor speed.py belongs
to the observed binding chain for client.entry.

| Change to speed.py | CPython for client.entry | Filtered static path |
| --- | --- | --- |
| Assign an empty string to the boolean flag | fallback.slower | core.leaf |
| Import an absent module | fallback.slower | core.leaf |
| Introduce invalid syntax | SyntaxError during import | core.leaf |

The direct import and local call still matched CPython in all three
states. The fixture shows why a clean binding chain alone cannot
prove independence from another file's diagnostics.

**Clean control.** Changing only `ready: bool = True` to
`ready: bool = False` produced no Pyright errors. CPython called
fallback.slower. The installed server still found core.leaf and
returned `not-found` for fallback.slower. Restoring the flag brought
the total to 21 distinct successful generations, including the
initial state and 18 fault repairs. This control is outside the fault
totals. The path describes static evidence, with no runtime branch
guarantee. [Cycle 73](NATIVE-0.9-73.md)
confirmed a possible write to the alias and withheld this hop.

## Controls and reproduction

The [external import](native49.py), [package and idna](native50.py)
and [search path](native71.py) controls passed. The full suite passed
3,289 tests with 20 skips and one AnyIO pytest deprecation warning.
Ruff and strict mypy passed. No production or MCP changes.

These commands use the cycle 72 sources. For the later adapter, see
the [paired reproduction](NATIVE-0.9-73.md#reproduction).

Run from the development worktree on macOS arm64 with Python 3.14.4,
Node 26.13.0, Pyright 1.1.414, local grammars and the
[cycle 71 caches](NATIVE-0.9-71.md#reproduction). Keep assertions enabled.
The temporary links direct the older import control to this wheel.

```sh
(
  set -eu
  umask 077
  b=$(mktemp -d "$PWD/.ai/cycle72.XXXXXX")
  py="$b/venv/bin/python"
  export SYNAPSE_DATA_DIR="$b/data" SYNAPSE_NO_IGNORE_BOOTSTRAP=1
  export SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
  export NODE_COMPILE_CACHE="$b/node-cache"
  uv build --offline --wheel --out-dir "$b/dist"
  uv venv --offline --python .venv/bin/python "$b/venv"
  uv pip install --offline --python "$py" "$b"/dist/*.whl watchfiles > "$b/install.log" 2>&1
  replay_cycle() {
    module="research.navigation.native$1"
    shift
    uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m "$module" "$@"
  }
  replay_cycle 72 "$b"
  cache=$(mktemp -d "$b/controls.XXXXXX")
  ln -s "$PWD/.ai/cycle32" "$cache/cycle32"
  ln -s "$b" "$cache/cycle49"
  replay_cycle 49 "$cache"
  "$py" -I research/navigation/native50.py "$PWD/.ai"
  replay_cycle 71 "$b"
)
.venv/bin/python -m pytest -q tests research/navigation
.venv/bin/python -m mypy --strict src tests
```
