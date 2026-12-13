# Cycle 52 · Compiler-derived navigation tasks

Can a client asking how one declaration reaches another get a verified
chain with fewer calls? The [replay](flows52.py) uses 1,164 cross-file
questions from three Go projects. The compiler supplies the task graph
before either Synapse index is queried. Every returned chain passed
the caller, target, file and line checks.

| Arm | Verified paths | Unresolved | Tool calls | Reply tokens |
| --- | ---: | ---: | ---: | ---: |
| 0.8.0rc2 | 0 | 1,164 | 3,494 | 2,142,890 |
| Cycle 51 | 973 | 191 | 2,521 | 1,199,545 |
| Cycle 52 | 979 | 185 | 2,515 | 1,189,618 |

This is a deterministic client simulation. It measures the cost of the
specified query sequence. It cannot measure a model's answer quality,
manual file reads or total session context. Unresolved pairs contribute
their full request counts and reply tokens. RC2 had no trusted cross-file
calls in these [Go compiler inputs](../engine/RC50.md#context-and-graph),
so its zero score on cross-file questions is expected.

## What moved

| Input | Questions | Cycle 51 → 52 verified | Calls in 52 | Reply tokens in 52 |
| --- | ---: | ---: | ---: | ---: |
| Chi and middleware | 189 | 39 → 39 | 528 | 342,190 |
| Cobra | 312 | 271 → 277 | 659 | 325,233 |
| pflag | 663 | 663 → 663 | 1,328 | 522,195 |

The original fixed 32-question sample per project solved 74/96 in
both cycles 51 and 52. We expanded to **all** eligible pairs to check
whether the new [Go chains](../engine/GO52.md) reached other tasks.
Six Cobra paths became available. All 973 previous paths remained
verifiable. The six avoided follow-ups account for six calls and
9,873 of the 9,927 fewer reply tokens across the workflow. From cycle
51 the overall change is −0.24% calls and −0.83% reply tokens. From
RC2 the cumulative change is −28.0% and −44.5% respectively. More than
half the questions involve pflag. Chi accounts for 150 of the 185
remaining misses.

## Protocol

1. Read only compiler fields and physical sites from the [Go
   manifests](../engine/GRAPH48.md). Use physical file and declaration
   start byte as node identity. Select every ordered pair in different
   files at shortest compiler distance two or three. Exclude direct
   pairs, cycles back to the same declaration and duplicate pairs.
2. Provide both endpoint names to orient. Retry a missing name once
   scoped to its given file. Use the known physical endpoints to
   select from the returned handles. The replay never inserts a handle
   that orientation failed to supply.
3. Inspect the two handles in path mode. Validate each returned hop
   against compiler edges and physical call lines. If no chain is
   returned, spend one additional ordinary batch inspect on both
   endpoints and leave the question unresolved. This fixed fallback
   determines the savings in tool calls.
4. Count `o200k_base` tokens in all serialized replies, excluding
   request arguments, transport framing and tool metadata. No model or
   external evaluation service participates.

Use the same [five-input setup](../engine/GRAPH48.md#reproduce) for
all versions. Under `ROOTS`, retain the extracted Go workspaces named
`go-chi_chi`, `spf13_cobra` and `pflag`. Under `SITES`, save
`graph48 --sites` output for each as `NAME.sites`. From this checkout,
set `source` to an exported package source directory for each arm.
Run without `--all` for the fixed sample. The default sample spreads
questions across callers before taking more from a single caller.

```sh
PYTHONHASHSEED=0 PYTHONPATH="$source:$PWD" \
  uv run --offline --frozen --extra dev --extra events --with tiktoken==0.14.0 \
  python -m research.navigation.flows52 "$ROOTS" "$SITES" --all
```

## The most useful missing edge

In Chi, 101 of the 150 unresolved pairs have a path of at most three
calls with a single shared gap. At `mux.go:450`, the expression
`mx.tree.InsertRoute(method, pattern, h)` selects the declaration at
byte 3152 in `tree.go`. The caller starts at byte 13994 in `mux.go`.

To reproduce, build an adjacency set of all caller and callee pairs
labelled `call-hit` in the cycle 52 [Go join](../engine/GO52.md).
For each unresolved question, enumerate compiler paths up to three
edges. If a path lacks exactly one trusted pair, count that pair once
per question, even when alternative paths share it. The top Chi pair
is the one above. Adding that pair to a temporary adjacency set and
repeating reachability recovers 101 pairs. This is potential coverage
before search limits. The experiment leaves the actual index untouched.

Prioritize evidence for a field's declared type, with embedded fields,
shadowing, pointer types and incremental updates as controls. Long
chains through a popular declaration also explain why one new edge can
matter more to navigation than a large number of leaf calls.
