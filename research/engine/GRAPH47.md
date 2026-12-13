# Cycle 47 · Call paths in four more languages

The [cycle 46 search](GRAPH46.md) returned a shortest path for **8,494
of 8,494 pairs** in each of four index states. All replies were
byte-identical across those states. The older search missed two Dapper
pairs on the clean index. Reversing relation rowids changed 53 old
replies and 14 statuses. The two misses became hits and twelve other
pairs went missing, four in Gin and eight in Dapper.

## Coverage

The [replay](graph47.py) uses the [cycle 45 corpus](MULTI45.md).
Select stored exact or scoped references that the recorded language
classifies as calls. Require the site to be in the caller's file and
span and both endpoints to exist. An independent breadth-first walk
over this full graph enumerates every distinct ordered pair at
distances one through five. Self pairs are excluded.

| Project | Pairs | Direct | Returned hops | Wide start | Popular end | Edited endpoint |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Click | 538 | 238 | 1,067 | 0 | 0 | 278 |
| pytest internals | 2,516 | 1,062 | 5,351 | 0 | 0 | 147 |
| Gin | 680 | 443 | 1,017 | 6 | 35 | 33 |
| Cobra | 577 | 382 | 813 | 0 | 90 | 24 |
| serde_json | 126 | 98 | 164 | 0 | 0 | 2 |
| ripgrep | 80 | 75 | 85 | 0 | 0 | 3 |
| Dapper | 3,119 | 999 | 6,891 | 48 | 80 | 1,629 |
| MediatR | 858 | 491 | 1,433 | 13 | 47 | 7 |
| Total | 8,494 | 3,788 | 16,821 | 67 | 252 | 2,123 |

Wide starts have over 128 raw outgoing rows. Popular ends have over
128 raw incoming rows. These counts describe the endpoints. The search
can meet a limit elsewhere or finish without expanding a popular end.
An edited endpoint is a caller or destination declared in the file
selected for the append. The categories can overlap.

Check a clean build, an in-memory backup with every relation rowid
negated, a watch append of the [probe declaration](multi45.py) alone,
then removal. Assert identical trusted graphs. Check every returned
hop's handles, file, line, usage, resolution and confidence, plus reply
and node bounds. The Gin and Cobra appends to `context.go` and
`command.go` left all 1,257 replies unchanged for both searches despite
the [reference rewrites](RELATIONS46.md). Reversal stresses order
beyond ordinary writes. Neither this test nor the prior VS Code replay
measures parser recall or runtime execution.

## Cost and limits

A uses the path module from `6e804b2`, B uses `c505d1f`. Repeated
whole runs in BAAB order gave identical counts per version but varied
in load. The median of B's 24 on-disk project and state medians ranged
from 163 to 303 microseconds. To reduce drift, run ABBA for **each
pair** within a single clean read session per project. Time only
`inspect_call_path` with handles and 2,400 tokens, without source,
readiness or MCP. Each cell gives median / p95 in microseconds on the
shared macOS arm64 host. A version's own `limits_hit` determines its
capped calls.

| Calls per version | Wall A | Wall B | Process CPU A | Process CPU B |
| --- | ---: | ---: | ---: | ---: |
| All 16,988 | 453 / 1,713 | 473 / 1,694 | 381 / 1,182 | 407 / 1,284 |
| No caps, 16,808 | 448 / 1,632 | 467 / 1,619 | 377 / 1,130 | 403 / 1,221 |
| Capped, 180 | 1,676 / 3,894 | 1,904 / 3,684 | 1,445 / 2,442 | 1,663 / 2,754 |

Most queries here encounter small lists. B spends an extra query
probing degree before reading them. Test a single read for small lists
next, retaining bounded work on very popular nodes. The measured median
CPU increase does not isolate the cost of the probe.

The maximum raw caller degree was 438 in Dapper. The largest incoming
list had 576 rows in ripgrep. No real caller exceeded 1,024. A separate
[synthetic Python control](test_graph47.py) adds 1,024 unresolved uses
before a direct call with 128 other incoming sites. The search misses
that pair consistently and reports both limits. These projects provide
no evidence for an additional persistent index. Seek real cases with
both limits before revisiting that tradeoff.

## Reproduce

Use Python 3.14.4, the locked dev and events extras, installed grammars
and the six local archives from [cycle 45](MULTI45.md). Run from the
repository root. Each invocation creates disposable workspaces.

```sh
export PYTHONHASHSEED=0
old=$(mktemp -d)
git archive c505d1f src | tar -xf - -C "$old"
git show 6e804b2:src/synapse/core/navigation/call_path.py > "$old/src/synapse/core/navigation/call_path.py"
for source in "$PWD/src" "$old/src" "$old/src" "$PWD/src"
do
    PYTHONPATH="$source" python -m research.engine.graph47 "$archives"
done
PYTHONPATH="$PWD/src" python -m pytest -q research/engine/test_graph47.py
```

For paired timings, copy that same old module as `legacy.py` in a
temporary import directory and run with B's source. Use the same
`prepare`, force build and clean session as `replay`. Iterate
`distances(graph(reads.connection))` in insertion order. For each
pair, call the old, current, current and old functions consecutively.
Take `perf_counter_ns` then `process_time_ns` immediately before each
call and read them in reverse order afterward. Parse coverage after
each timing. Pool by version across projects and use sorted index
`int(0.95 * n)` for p95.
