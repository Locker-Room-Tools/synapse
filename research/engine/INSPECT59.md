# Cycle 59 · Inspecting both endpoints after a path miss

All 6,849 [frozen path misses](../navigation/MISSES56.md) reproduced the
stored path reply exactly. Their ordinary two-handle inspections matched
byte for byte between `38ab594` and `0440cf6`. Each also matched its
recorded `o200k_base` cost. The total stays at 14,108,864 reply tokens.

## Where the time went

Profile every tenth fallback within each language, starting at zero.
Across 685 calls to `inspect_symbols`, the baseline spent 61% of cumulative
time building selected evidence, 15% adding class methods and 7% enforcing
the budget. The latter includes 816 assemblies, with 131 drops across
the sample. The extra class methods use the room left after the budget
pass. Their projection can change without altering the drop order.

For every candidate, the old projection serialized the entire reply to
estimate its token cost, then again to check the length with the updated
estimate. Now it measures only the new JSON fields or list element,
including escaping, separators and the change in estimate digits. It
checks the final wire string against the cap before returning it.
On this sample, full serializations inside the class method projection
fell from 5,941 to 423, plus 2,759 small candidate serializations.
Budget enforcement still made 1,503 full serializations in both runs.

A regression test covers exact fit and a one-character overflow with a
non-ASCII name, escaped characters and a change from three estimate
digits to four. A separate local comparison matched the original
projection on 2,000 generated cases with variable padding, duplicate
handles and up to four selected methods.

## Paired timing

Four paired passes on a shared Apple M4 with Python 3.14.4 and SQLite
3.50.4. The table shows medians across passes. Calculate percentage
changes within each pair before taking the median. This can differ
from comparing column medians, even in direction. Other jobs ran
concurrently.

| Core measurement | Before | After | Median paired change |
| --- | ---: | ---: | ---: |
| Total elapsed, s | 38.077 | 34.191 | −10.55% |
| Process CPU, s | 33.988 | 30.353 | −10.99% |
| p50 per call, ms | 4.761 | 4.357 | −8.58% |
| p95 per call, ms | 10.193 | 9.058 | −12.17% |
| C# elapsed, s | 25.989 | 22.161 | −14.62% |
| Go elapsed, s | 0.252 | 0.258 | +2.32% |
| Rust elapsed, s | 11.323 | 11.184 | +0.15% |

Total elapsed time fell by 9.91% to 11.08% across the four pairs.

Only C# exercised class method additions here. Of 4,370 C# fallbacks,
4,166 included a total of 19,422 peers. The 59 Go and 2,420 Rust
fallbacks serve as controls. Each control had both faster and slower
passes. These core measurements include reading
the index and verifying local source. They exclude indexing, workspace
readiness, orientation, the path request, MCP transport and model work.

## Reproduce

1. Use the [cycle 56 inputs](../navigation/MISSES56.md#reproduce),
   `PYTHONHASHSEED=0`, `SYNAPSE_NO_IGNORE_BOOTSTRAP=1` and an isolated
   `SYNAPSE_DATA_DIR`. Keep the indexes for the replay. Use the mapping
   in [misses56.measure](../navigation/misses56.py) through construction
   of `keys`. Match ordered compiler pairs against the diagnostic rows.
   For each `not-found` row, use the two `evidence.nodes[keys[n]]["handle"]`
   values in pair order. Check the path reply against `miss` separately.
2. Replay Chi, Cobra and pflag, then base64, bytes, hashbrown, httparse,
   httpdate, itoa, matchit, memchr, once_cell, ryu, slab and smallvec,
   then Dapper, MediatR, fast-member and Scriban. Run the normal
   `inspect_symbols(index, InspectRequest(handles), workspace_root=root)`.
   SHA-256 over the UTF-8 replies with one LF after each is
   `018379ad2c780262d1cfde91c1fa0f06e2d1edf8cd93850fd91929f93c91218f`.
3. Compare the two revisions in separate processes for wire equality.
   For timings, swap only `inspection._add_class_peers` between revisions
   in the same process, alternating which runs first on each request.
   Reverse the starting arm on the next pass. Time each call with
   `perf_counter_ns` and `process_time_ns`. Run cProfile separately.

Next, break down evidence collection into relation queries, source
verification and declaration reads. Keep freshness checks in place.
