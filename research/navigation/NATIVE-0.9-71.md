# 0.9 cycle 71 · Python analysis scope

**Decision.** Leave Python file membership unknown. Changing
`extraPaths` redirected a client import between two copies of
delivery.py. Both copies still supplied verified calls, including
the one whose directory had been removed from the search path.
An `outside-build` response for that module would contradict the
evidence in the same generation.

## Three views of the project

The [replay](native71.py) used a generated local fixture. No project
code runs in the Synapse adapter. Only the separate reference process
imported the fixture.

| Observation | Result |
| --- | --- |
| Watch inputs | Five Python sources, one stub and pyrightconfig.json |
| Pyright session | All six documents opened with the captured text and checked for diagnostics in each valid state |
| Isolated CPython | The client imported one delivery module and quiet.py. The separate spare.py was absent from sys.modules |
| Valid call export | Four sites, one from the client, one in each delivery module and one in spare.py |

The replay observed the real [adapter](../../src/synapse/core/semantics/pyright.py)
sending `didOpen` and receiving diagnostic reports. It checked the
caller file, destination and function name in each export. A separate
installed stdio session verified physical path handles and source
lines with the same two public tools throughout.

The reference used a fresh CPython process with `-I -B -S` for each
state. It inserted the project root and the ordered search directories
into sys.path explicitly. CPython does not read pyrightconfig.json.
It reported the filename of the imported function and executed
`entry()` and `quiet_value()`. Only the configuration changed during
the search path comparison.

## Installed results

| extraPaths in order | CPython entry result | Verified path from entry | Verified local dispatch → leaf |
| --- | ---: | --- | --- |
| left, right | 11 | left/dispatch → left/leaf | Both modules |
| right, left | 22 | right/dispatch → right/leaf | Both modules |
| right | 22 | right/dispatch → right/leaf | Both modules |
| right after repair | 22 | right/dispatch → right/leaf | Both modules |
| left, right restored | 11 | left/dispatch → left/leaf | Both modules |

All five generations were distinct. In each, the client queries for
the other dispatch and leaf returned `not-found` without exclusion
roles. The imported quiet function returned 7 and had no calls. Its
path to entry was also `not-found`. The unimported spare function
had a verified path to spare_leaf in all five generations. Source
inspection returned the distinct values from both delivery modules.

## Diagnostic failure and recovery

With only right configured, the replay changed spare_leaf's declared
integer result from 33 to a string. CPython still selected right and
returned 22. Pyright reported one `reportReturnType` error in spare.py.
The adapter rejected the generation before collecting calls. The
installed client-to-dispatch path returned `unavailable` immediately
after the edit and again after the independent diagnostic check.
Structural reads showed the broken source and the unchanged caller.
Repairing spare.py restored the path with fresh evidence.

The [import controls](NATIVE-0.9-49.md) retained the external
re-export exclusions and local recovery. The [package controls](NATIVE-0.9-50.md)
kept both idna CLI sites unverified and reproduced the relative
import disagreement. The [method](native35.py) and [installed project](native33.py)
replays also passed. The full suite passed 3,289 tests with 20 skips
and one AnyIO pytest deprecation warning. Ruff and strict mypy passed.

These results apply to the supported local configuration and pinned
interpreter. No production changes. [Cycle 72](NATIVE-0.9-72.md)
tested the effect of retaining calls across errors in other files.

## Reproduction

Run from the development worktree with macOS arm64, CPython 3.14.4,
Node 26.13.0, Pyright 1.1.414, cached wheels and local grammars. The
[cycle 49 setup](NATIVE-0.9-49.md#reproduction) supplies the cached
Pyright package and idna 3.18 fixture. Temporary links point the old
import replay at the new wheel. Keep assertions enabled.

```sh
(
  set -eu
  umask 077
  b=$(mktemp -d "$PWD/.ai/cycle71.XXXXXX")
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
  replay_cycle 71 "$b"
  cache=$(mktemp -d "$b/controls.XXXXXX")
  ln -s "$PWD/.ai/cycle32" "$cache/cycle32"
  ln -s "$b" "$cache/cycle49"
  replay_cycle 49 "$cache"
  "$py" -I research/navigation/native50.py "$PWD/.ai"
  replay_cycle 35 "$PWD/.ai" "$py"
  replay_cycle 33 "$py" "$(command -v node)" "$PWD/.ai/cycle32/tools/node_modules/pyright" "$PWD/.ai/cycle33/real/idna"
)
.venv/bin/python -m pytest -q tests research/navigation
.venv/bin/python -m mypy --strict src tests
```
