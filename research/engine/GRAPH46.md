# Cycle 46 · Stable bounded call paths

Moving two files earlier in the VS Code index changed 12 misses to hits
without changing a single edge. The old search could accept a join from
the first 128 incoming rows **before** discarding a truncated reverse
layer. Sorting only the retained rows could not stabilize that choice.
Reversing the storage order within wide callers also exposed dependence
on the outgoing prefix.

## Decision

[Path reads](../../src/synapse/core/index/reads.py) count a limited
endpoint index range within the same snapshot as the search. If the
whole list fits in 128 rows, the [search](../../src/synapse/core/navigation/call_path.py)
orders eligible sites by evidence as before, with the unique relation ID
breaking ties. Otherwise the two directions have different costs.

- Skip the entire incoming list on overflow and report `fanin`. A probe
  at degree 170 took 1,049 SQLite VM instructions. At 56,530 it took
  1,050. Both plans used the covering target index and stopped after the
  sentinel.
- For 129–1,024 outgoing rows, rank exact and scoped sites first, prefer
  endpoints already reached from the destination, then order by line
  and relation ID. Take at most 128. Language, usage, trust, file and
  caller span checks still apply. The 957-row case used the caller
  index and a temporary sort, taking 32,814 VM instructions with one
  target. No new persistent index, schema or writer change.
- Above 1,024 outgoing rows, skip that caller. The covering probe took
  8,218 instructions at degree 2,229. Both outgoing caps report `fanout`.
  If a capped forward search runs out of candidates and the reverse
  side has not hit its limit, allow one final reverse join before stopping.
  This can recover a direct call from a huge caller without loading any
  further symbols. [Tests](../../tests/core/navigation/test_call_path.py)
  include a direct miss with **both** lists over their scan limits.

Only two of 335 wide callers exceeded 1,024 rows, and neither contained
a trusted call on this graph. Keeping the old outgoing prefix while
skipping incomplete incoming lists lost 11 hits on a pilot of 160
two-hop queries. Ranking trusted sites without preferring reachable
endpoints still missed two of the full 296. The five-hop and 64-symbol
limits remain shared. Coverage now includes `max_outgoing_scan`.

## Replay

CPython 3.14.4, macOS arm64, [full VS Code checkout](MAP44.md),
16,734 files, 508,305 declarations and 2,499,731 relations. Compare
`6e804b2` and `7e75bbf` on the same closed index. Enumerate ordered
pairs from all exact or scoped invocation and object-creation edges
between symbols. Use distinct vertices and keep destinations with
more than 128 incoming raw rows. Draw each sample with a fresh
`random.Random(46).sample(sorted(pairs), 296)`.

- Direct controls come from 28,886 pairs.
- The two-hop set contains all 296 pairs without a direct edge where
  the start calls multiple targets and a middle symbol has over 128
  outgoing raw rows. These reach 45 destinations.
- For three hops, use starts with multiple targets, exclude direct
  calls and shortcuts along the selected chain. Sample from 3,230
  pairs. A different two-hop route can still exist.

Use a separate clone per history and update only relation rowids.
The [caller](OFFSETS45.md) history moves all 5,152 references in
`copilotAgentSession.ts` to the end. Early moves every row from
`automationDialog.ts` and `aiCustomizationManagementEditor.fixture.ts`
before the rest, preserving order within each file. Late moves references
from `chatWidget.fixture.ts` and `sessionsListTestUtils.ts` to the end,
in that order. These stress cases were selected from baseline misses
and early joins respectively. For the last case negate rowids of the
83,217 rows belonging to callers above 128. This deliberately disturbs
within-file order beyond normal writer behavior.

| History | Old direct | Old two-hop | Old three-hop | Old replies changed vs clean | New hits per group |
| --- | ---: | ---: | ---: | ---: | ---: |
| Clean | 296 | 265 | 293 | 0 | 296 |
| Caller last | 296 | 265 | 293 | 0 | 296 |
| Early | 296 | 277 | 293 | 15 | 296 |
| Late | 296 | 265 | 293 | 50 | 296 |
| Reversed wide callers | 296 | 284 | 291 | 204 | 296 |

The new replies were byte-identical across all five histories for
888 queries (887 distinct pairs). All 1,751 returned hops matched
stored endpoints, file, line, usage, resolution, confidence, caller
span and language call kinds. Of 296 three-hop queries, 25 returned
a two-hop witness. This measures traversal recall on the indexed graph.
It cannot validate extraction accuracy or runtime dispatch.

## Query cost

Call `inspect_call_path` on one read-only snapshot per block, stable IDs,
2,400 tokens, no source. Pool two clean runs per version in ABBA order
with the other histories between the two B runs. Each cell gives
median / nearest-rank p95 milliseconds over 592 calls. Shared host load
varied, particularly on direct controls. These timings exclude readiness
and transport.

| Group | Old wall | New wall | Old process CPU | New process CPU |
| --- | ---: | ---: | ---: | ---: |
| Direct | 0.68 / 2.48 | 0.76 / 2.24 | 0.40 / 1.17 | 0.36 / 1.15 |
| Two-hop | 3.95 / 20.28 | 3.88 / 12.08 | 3.43 / 8.19 | 3.13 / 6.71 |
| Three-hop | 5.24 / 18.26 | 3.35 / 9.31 | 3.95 / 8.14 | 1.98 / 6.69 |

Next, test projects with real trusted callers above 1,024 rows and
measure misses when both endpoints exceed the scan limits before
considering another index. Path misses remain non-exhaustive.
