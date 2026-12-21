# 0.9 cycle 14 · Internal path inspection with live evidence

The [cycle 13 replay](NATIVE-0.9-13.md) rewrote relations in disposable
SQLite copies. Internal navigation now reads verified calls from an
explicitly running semantic workspace. It uses the structural database
read-only and never starts a provider. The default MCP tools, ordinary
path inspection and the writer contract are unchanged.

## From publication to a path

The [host](../../src/synapse/core/watch/semantic.py) publishes an
immutable [call batch](../../src/synapse/core/semantics/calls.py)
alongside point evidence. Validation rejects a mixed generation or
misplaced fact before publication. Duplicate facts, missing destinations,
inactive sites and implementation candidates cannot enter the call
lists. Candidate ranges are sorted by declaration positions in each
direction. This lets a query examine bounded neighborhoods without
holding the publication lock.

[Internal inspection](../../src/synapse/core/navigation/inspection.py)
takes one batch and one structural read snapshot. The existing
[directed search](../../src/synapse/core/navigation/call_path.py)
binds the owner, target and unique indexed reference on demand. A
conflict, invalid range, mismatched caller or stale source cannot
supply an edge. A rejected site has no structural bypass. The provider
supplies call identity and the index supplies the stable declaration
handles and site coordinates.

The inspection reports provider, version and generation once. A hop
carries `res="backend"` and its one-based byte column. It carries no
structural confidence label. Coverage distinguishes batch-wide site
exclusions from binding gaps observed during the search. Exclusions
refer only to supplied positions. A miss remains non-exhaustive.

Depth, node, fan-in and outgoing scan limits are unchanged. The provider
counts candidates in the indexed declaration range before binding.
Nested functions can consume part of that allowance. The owner check
prevents their calls from becoming edges of an enclosing function.
There is no partial route on overflow. A generation change before the
final check discards the entire response, including source excerpts.

## Fixed replay

[Driver](paths14.py), macOS arm64, rustc and rust-analyzer 1.92.0.
The experiment uses the [same ordered questions](NATIVE-0.9-13.md#fixed-sample-and-scoring),
build settings and source edit. A real workspace worker runs the local
SCIP export and call hierarchy queries. It stays active across both
memchr transitions. The driver uses polling, explicitly updates the
structural index after the edit and waits for publication between
cases. Ordinary inspection never waits for the producer.

| Case | Pairs | Structural paths | Live verified | Live misses | Hop occurrences verified | Unsupported returned paths |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| memchr 2.8.3, Apple arm64 | 32 | 1 | 32 | 0 | 77 | 0 |
| memchr after removing the call at 135 | 32 | 1 | 28 | 4 | 67 | 0 |
| Edited memchr, Windows x86-64 target | 32 | 1 | 28 | 4 | 67 | 0 |
| matchit 0.8.4, Apple arm64 | 56 | 1 | 56 | 0 | 128 | 0 |

All 88 original positive pairs returned verified paths. The two
additional rows reuse 32 of those pairs. The edit withdrew four paths
to `do_packed_search`. Cross-compilation restored them through line 80
and removed four paths to `neon`. The two sets of misses are disjoint.

The scorer captured independent Cargo HIR and THIR labels after each
search. It checked the caller, static destination, file, line and byte
column at every hop. Normalized route files matched all eight cycle 13
files byte for byte, including structural controls. Provider metadata
was checked separately. Ordinary path results also matched after each
workspace stopped.

## Races and negative controls

The [tests](../../tests/core/navigation/test_backend_path.py) change
a dependency or the requested build inside a live reference lookup.
Both return `stale` without nodes, hops or source. A new generation
can answer again. While a producer is pending, the provider operation
returns `unavailable` and ordinary paths remain readable.

A structural two-hop route cannot leak through absent, ambiguous,
inactive, candidate, unverified, conflicting or targetless evidence.
A mixed batch fails publication. Tests also cover direction, a required
intermediate, a capped expansion, the minimum source budget, stable
responses and shutdown.

## Reproduction and limits

Prepare the [cycle 13 inputs and reference results](NATIVE-0.9-13.md#reproduction),
including trusted offline crates, the pinned Rust targets and decoder
modules. Use a separate scratch directory. The explicit local producer
can run project build scripts.

```sh
b="$PWD/.ai/cycle14"
mkdir -p "$b"
cp research/navigation/scip10.mjs "$b/"
ln -s "$PWD/.ai/cycle13/node_modules" "$b/node_modules"
export CARGO_NET_OFFLINE=true CARGO_TARGET_DIR="$b/target"
export SYNAPSE_DATA_DIR="$b/data" SYNAPSE_NO_IGNORE_BOOTSTRAP=1
export SYNAPSE_SHARED_WATCH=0 SYNAPSE_WATCH_EVENTS=0
.venv/bin/python -m pytest -q tests/core/navigation/test_backend_path.py \
  tests/core/semantics tests/core/watch/test_semantic.py
.venv/bin/python -m research.navigation.paths14 "$b" "$(command -v rust-analyzer)" \
  "$PWD/.ai/cycle09/routes.jsonl" "$PWD/.ai/cycle13"
```

These short paths start with known handles in two crates. The replay
uses a selected file inventory, frozen external inputs and explicit
build settings. It cannot establish general recall, default project
readiness or agent task savings. Rust process launch, decoder setup
and input selection still live in research. Full inventory checks and
repeated binding have not been tuned. Keep public activation separate
from the next internal provider integration.
