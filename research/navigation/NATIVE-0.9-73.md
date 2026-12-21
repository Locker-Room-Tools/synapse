# 0.9 cycle 73 · Python re-export reassignment

**Decision.** Withhold an imported call when Pyright confirms a
possible assignment to the same module attribute. In a paired replay
the new wheel avoided two incorrect destinations and withheld one
valid call through an inactive branch. It never reported the fallback
as a verified destination.

## Which binding changed

The [replay](native73.py) kept client.entry and its import fixed.
Both package.bridge and package.other re-exported core.leaf as
forward. The initializer read or changed one of those attributes.
References on the imported name in client.py included all three
sites. Definition queries on the attribute itself returned core.leaf
in each case.

| Initializer expression | Highlight at forward | Definition of receiver | Result for entry → leaf |
| --- | --- | --- | --- |
| `seen = bridge.forward` | Read (2) | package/bridge.py | Found |
| `other.forward = slower` | Write (3) | package/other.py | Found |
| `bridge.forward = slower` | Write (3) | package/bridge.py | Withheld |

The [adapter](../../src/synapse/core/semantics/pyright.py) records
the UTF-16 ranges of the attribute and receiver in direct assignments.
For each imported name, it checks whether any Pyright reference lands
on one of those attributes in captured source. Only then does it ask
for the receiver's definition. The unique definition must match the
imported module location. A write highlight must cover that exact
attribute. A write marker elsewhere in the highlight list is insufficient.

The extra requests run in the background Pyright session. Ordinary
structural navigation, the project-wide diagnostic check and the two
default MCP tools are unchanged. The check covers simple identifier
receivers. Dynamic mutation, including `setattr`, and more complex
assignment forms remain outside this evidence.

## Installed comparison

Each wheel ran the same ordered edits in one trusted session. An
isolated CPython process profiled each call for each state. Only the
generated reference program executed fixture code. Each generation
also verified direct.direct → core.leaf and local.stable → local.fixed.
The table shows the remaining query for client.entry → core.leaf.

| State | CPython callee | Cycle 72 | Cycle 73 |
| --- | --- | --- | --- |
| Ordinary re-export | core.leaf | Found | Found |
| Read alias | core.leaf | Found | Found |
| Write through other module | core.leaf | Found | Found |
| Unconditional write | fallback.slower | Found | Withheld |
| Conditional write, ready true | core.leaf | Found | Withheld |
| Conditional write, ready false | fallback.slower | Found | Withheld |
| Remove assignment | core.leaf | Found | Found |

Across 21 queries per wheel, the previous version returned 19 correct
and two incorrect targets. The current version returned 18 correct
targets, no incorrect targets and three `not-found` responses. One
correct path was lost because the branch did not execute. These fixed
cases measure the tradeoff on this fixture only. In every state the
separate fallback query returned `not-found`, direct source inspection
showed the unchanged call and both independent paths used the same
generation. Removing the assignment restored the original hop.

## Regression controls

The [diagnostic replay](native72.py) repeated all 18 faults and
repairs with both wheels. Each installed server withheld all 54
post-probe queries, as well as the immediate withdrawal check per
fault. The new server restored both independent calls after each
repair. The possible assignment remained in the initializer throughout.

The separate research filter from [cycle 72](NATIVE-0.9-72.md)
previously kept 42 calls with 39 runtime matches, two wrong targets
and one blocked import. With reassignment checks it kept 33 matches
across the same 54 queries, comprising 18 local calls and 15 direct
imports. This result does not establish general diagnostic isolation.

The [external import](native49.py), [package](native50.py),
[search path](native71.py), [method](native35.py) and [installed idna](native33.py)
controls passed. Unit tests cover UTF-16 coordinates, reads, different
module locations, ambiguous definitions and unrelated write marks.
The full suite passed 3,296 tests with 20 skips and one AnyIO
pytest deprecation warning. Ruff and strict mypy passed.

[Cycle 74](NATIVE-0.9-74.md) compared all five families against the
fixed installed baseline.

## Reproduction

Run on macOS arm64 with Python 3.14.4, Node 26.13.0, Pyright 1.1.414,
local grammars and the [cycle 72 wheel and caches](NATIVE-0.9-72.md#controls-and-reproduction).
Keep assertions enabled. The old diagnostic probe uses the old
site-packages for its in-process adapter. Installed servers use
isolated Python. Keep the experiment's environment inside the subshell
so the full suite can exercise ignore-file bootstrap.

```sh
(
  set -eu
  umask 077
  b=$(mktemp -d "$PWD/.ai/cycle73.XXXXXX")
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
  old="$PWD/.ai/cycle72"
  site=$("$old/venv/bin/python" -I -c 'import sysconfig; print(sysconfig.get_path("purelib"))')
  PYTHONPATH="$site" replay_cycle 72 "$old"
  replay_cycle 73 "$b"
  replay_cycle 72 "$b" --guarded
  cache=$(mktemp -d "$b/controls.XXXXXX")
  ln -s "$PWD/.ai/cycle32" "$cache/cycle32"
  ln -s "$b" "$cache/cycle49"
  replay_cycle 49 "$cache"
  "$py" -I research/navigation/native50.py "$PWD/.ai"
  replay_cycle 71 "$b"
  replay_cycle 35 "$PWD/.ai" "$py"
  replay_cycle 33 "$py" "$(command -v node)" "$PWD/.ai/cycle32/tools/node_modules/pyright" "$PWD/.ai/cycle33/real/idna"
)
.venv/bin/python -m pytest -q tests research/navigation
.venv/bin/python -m mypy --strict src tests
```
