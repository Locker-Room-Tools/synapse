# 0.9 cycle 67 · Go path coverage and retries

Trusted Go path requests now return `outside-build` when a resolved
selector belongs to a file excluded from the current build. The
[tool contract](../../docs/tools.md) identifies the affected roles in
`coverage.outside_build`. Stop polling that generation. Ordinary source
inspection remains available.

## Retry experiment

The [driver](native67.py) compared the [cycle 66 prototype](NATIVE-0.9-66.md)
with a distinct status. Each run held the real Go export until the first
local path request, released it and checked the source on the verified
path. It repeated this sequence after a save. Once the graph was ready,
both policies queried the same nested module with a limit of six path
requests and 100 ms between retries.

| Response for the nested module | Phase | Local path until found | Excluded path, status only | Excluded path, also check roles |
|---|---|---:|---:|---:|
| `unavailable` plus roles | Cold | 2 | 6 (limit) | 1 |
| `unavailable` plus roles | Refresh | 2 | 6 (limit) | 1 |
| `outside-build` plus roles | Cold | 2 | 1 | 1 |
| `outside-build` plus roles | Refresh | 2 | 1 | 1 |

The status-only policy follows the [existing retry condition](native27.py)
for `unavailable` and `stale`. The second policy also stops on explicit
exclusion roles. Both policies agree on pending results, which carry no
roles. The local column measures this shared condition once per phase.
Counts exclude setup, orientation and structural source checks.
The six-call ceiling is experimental. These numbers describe the two
client policies. Actual agent behavior and latency remain unmeasured.

## Installed contract

The [Go producer](../../src/synapse/core/semantics/go.py) returns
the compiler-selected files with the validated facts. The
[workspace](../../src/synapse/core/watch/semantic.py) publishes both
in one immutable call batch. An adapter that supplies only facts
leaves membership unknown. No extra compiler request is needed.

[Inspection](../../src/synapse/core/navigation/call_path.py) preserves
unknown and repeated symbol handling. For distinct selectors, it checks
start, optional via and end before traversal. An exclusion retains
the generation, reports zero visits and returns no nodes, hops or
source. Coverage remains non-exhaustive. The final freshness check
discards even the exclusion roles on late invalidation. An ordinary
miss within the selected files still returns `not-found`.

The new status is visible to consumers of the experimental path mode.
Clients that enumerate statuses must accept it. The two tool schemas,
startup grant, watch inventory and structural graph are unchanged.
The file set cannot distinguish conditional declarations within a
selected file or authorize a second project.

## Regression checks

- The [cycle 66 replay](native66.py) distinguished all seven excluded
  requests, including a via symbol. Ten control responses matched after
  replacing generation IDs. The UUID fixture retained 48 direct hits
  and two misses in the same 50 cases.
- A build constraint moved a file into scope and back. A competing
  manifest and a forced export failure withdrew membership. Source
  updates remained visible while the graph was unavailable.
- The [cycle 65 replay](native65.py) passed all twelve sessions both
  directly and with passive launch logging. The outer session now
  distinguishes the real inner call from an absent reverse call.
  The separately granted inner session still verified its own path.
- [Navigation tests](../../tests/core/navigation/test_backend_path.py)
  cover late invalidation and selector roles. The [producer test](../../tests/core/semantics/test_go.py)
  retains a file without outgoing calls.

The full run passed 3,280 tests with 20 skips and one AnyIO pytest
deprecation warning. Ruff and strict mypy passed. A fresh installation
reproduced the polling counts and both mixed workspace passes.

[Cycle 68](NATIVE-0.9-68.md) verified the same check for evaluated
C# documents.

## Reproduction

Run from the worktree on macOS arm64 with the cached
[cycle 64 wheel and control environment](NATIVE-0.9-64.md#reproduction),
the cycle 33 Go helper, cycle 32 Pyright package, cycle 21 UUID checkout
and local grammars. This run used Python 3.14.4 and Go 1.26.2.
Only the temporary prototype receives the old patch.

```sh
(
  set -eu
  umask 077
  b=$(mktemp -d "$PWD/.ai/cycle67.XXXXXX")
  py="$PWD/.ai/cycle64/venv/bin/python"
  old="$b/prototype/bin/python"
  candidate="$b/venv/bin/python"
  uv venv --offline --python .venv/bin/python "$b/prototype"
  uv pip install --offline --python "$old" .ai/cycle64/dist/*.whl watchfiles
  pkg=$("$old" -I -c 'from pathlib import Path; import synapse; print(Path(synapse.__file__).parent)')
  patch -p1 -d "$pkg" < research/navigation/go66.patch
  uv build --offline --wheel --out-dir "$b/dist"
  uv venv --offline --python .venv/bin/python "$b/venv"
  uv pip install --offline --python "$candidate" "$b"/dist/*.whl watchfiles
  export SYNAPSE_NO_IGNORE_BOOTSTRAP=1 SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
  export GOTOOLCHAIN=local GOWORK=off GOPROXY=off GOSUMDB=off CGO_ENABLED=0 GOENV=off GOFLAGS=""
  uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m research.navigation.native67 \
    "$PWD/.ai" "$py" "$old" "$candidate" > "$b/installed.log" 2>&1 || { tail -32 "$b/installed.log"; exit 1; }
  grep -E 'excluded \[|unchanged|mixed workspace controls' "$b/installed.log"
)
.venv/bin/python -m pytest -q tests research/navigation
.venv/bin/python -m mypy --strict src tests
```
