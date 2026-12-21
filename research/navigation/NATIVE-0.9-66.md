# 0.9 cycle 66 · Go build membership

The [cycle 65](NATIVE-0.9-65.md) ambiguity is reproducible and
avoidable. The installed control returned identical JSON for a
missing reverse path and a real call in a nested module. A
[research patch](go66.patch) distinguished all seven requests
involving files outside the selected build. Cycle 66 left the shipped code,
helper protocol, trust rules and two tools unchanged.

## Where the file set was lost

The [Go helper](../../backends/go/main.go) returns the package files
from `CompiledGoFiles`. The [producer](../../src/synapse/core/semantics/go.py)
checks those paths against captured inputs, requires the exported
build to match the description and validates locations against the
selected files. The cycle 64 wheel then returned only site evidence. Neither input
hashes nor the edges in the published graph recover the selection.
The inventory includes excluded files and a selected file can have
no outgoing calls.

In the patched copy the producer also returns the validated file set.
The [watcher](../../src/synapse/core/watch/semantic.py) publishes it
as a frozen set in the same [call batch](../../src/synapse/core/semantics/calls.py)
as the edges. Other producers leave membership unspecified.
[Path inspection](../../src/synapse/core/navigation/call_path.py)
checks resolved, distinct selectors before traversal. An excluded
selector yields `unavailable` and an ordered `coverage.outside_build`
list drawn from `start`, `via` and `end`. The response retains provider
and generation, reports zero visited nodes, sets `exhaustive` and
`payload_complete` to false and omits the chain and source. The final
generation check still applies. No structural path is substituted.

## Paired observations

The [driver](native66.py) runs the original wheel first, then a patched
copy on fresh fixtures in the same order. Local `go list -compiled`
independently checked the outer and inner selections with workspace
mode and cgo disabled. A build constraint toggled one file without
changing the caller's handle.

| Case | Control | Patched copy |
|---|---|---|
| Inner Start → inner Leaf, before and after enabling the tagged file | Two misses | Both report start and end outside |
| Tagged → Start, initially and after restoring the constraint | Two misses | Both report start outside |
| Outer Start → inner Leaf | Miss | End outside |
| Entry → Tagged → Leaf with Tagged excluded | Miss | Via outside |
| Inner Start → Tagged → inner Leaf | Miss | All three outside |
| Tagged → Start → Leaf after inclusion | Verified | Verified in the new generation |
| Quiet in a selected file without calls, as start, end or via | Three misses | Three misses |

Ten controls matched byte for byte after replacing only the generation
ID. They included the three Quiet cases, a reverse miss, four verified
paths, a repeated symbol and an unknown handle. The separate
[google/uuid v1.6.0 comparison](NATIVE-0.9-34.md) preserved all 50
individual outcomes, with 48 direct hits and two misses. A miss does
not establish absence.

Each synthetic run logged one startup probe and four description/export
pairs. The initial path matrix launched no additional helper commands.
Adding a second manifest withdrew the generation. Structural source
still refreshed after a save. On removing that manifest a test wrapper
returned a forced gap at export after successful description. Queries
returned neither a generation nor an exclusion claim. Restoring the
constraint triggered a successful export and returned fresh source.

## Decision

Keep membership tied to publication. The remaining issue is how to
signal a stable exclusion. The [route loop](native27.py) and
[benchmark client](native34.py) retry every unavailable or stale
response. A file outside a published build would keep such a client
polling until timeout. This follows from the retry conditions. The
paired replay used single requests for exclusions and did not time
a timeout. [Cycle 67](NATIVE-0.9-67.md)
compared stopping behavior and adopted a distinct status.

The experiment covers Go file membership only. It does not establish
symbol-level activity, route between modules, reduce watcher inputs
or test other toolchains and operating systems.

## Reproduction

Use the [cycle 64 wheel and control environment](NATIVE-0.9-64.md#reproduction),
the cached cycle 33 Go helper, cycle 21 UUID checkout and local Go
grammar. This run used macOS arm64, Go 1.26.2 and Python 3.14.4.
Keep assertions enabled. Apply the patch only to the disposable copy.

```sh
(
  set -eu
  umask 077
  b=$(mktemp -d "$PWD/.ai/cycle66.XXXXXX")
  py="$PWD/.ai/cycle64/venv/bin/python"
  candidate="$b/venv/bin/python"
  uv venv --offline --python .venv/bin/python "$b/venv"
  uv pip install --offline --python "$candidate" .ai/cycle64/dist/*.whl watchfiles
  pkg=$("$candidate" -I -c 'from pathlib import Path; import synapse; print(Path(synapse.__file__).parent)')
  patch -p1 -d "$pkg" < research/navigation/go66.patch
  export SYNAPSE_NO_IGNORE_BOOTSTRAP=1 SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
  export GOTOOLCHAIN=local GOWORK=off GOPROXY=off GOSUMDB=off CGO_ENABLED=0 GOENV=off GOFLAGS=""
  uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m research.navigation.native66 \
    "$py" "$candidate" "$PWD/.ai/cycle33/go/go-evidence" "$PWD/.ai/cycle21/roots/uuid" \
    > "$b/replay.log" 2>&1 || { tail -38 "$b/replay.log"; exit 1; }
  grep -v '^Processing' "$b/replay.log"
)
```

With the patched package first on the test import path, 221 focused
tests passed. Ruff and strict mypy passed on the replay and the
patched core. The test run emitted one AnyIO pytest deprecation warning.
