# Cycle 52 · Scope narrowing on cold builds

A repeated name could trigger one qualified spelling construction
and dictionary read per candidate per namespace until a match.
The [resolver](../../src/synapse/core/indexing/resolution.py) now
builds the visible spellings once, then checks each candidate against
the set. The test for [repeated prefixes](../../tests/core/indexing/test_resolution.py)
distinguishes duplicate imports of a single declaration from overloads
and collisions with a nested namespace. The candidate tuple keeps
all symbol IDs.

## Isolating the change

Use the [cycle 51 driver and environment](COLD51.md#reproduction) on
Dapper, with A at `96f82e6` and B differing only in the narrowing
block of `resolve_reference` from `dfb4df2`. In particular, keep the
same writer and language rules in this comparison. Six fresh processes
per arm in ABBA BAAB ABBA order yielded these medians.

| Measure | A | B | Change |
| --- | ---: | ---: | ---: |
| Cold wall | 1,201 ms | 1,148 ms | −4.4% |
| Cold CPU | 1,126 ms | 1,085 ms | −3.7% |

Individual CPU times overlapped (994–1,295 versus 977–1,209 ms).
One separate profile per arm measured 11,950 calls to
`resolve_reference` in both versions. Cumulative profiled CPU fell
from 614 to 191 ms and total relation building from 1,230 to 756 ms.
The profiler charges every Python call. In particular it magnifies
the cost of the old generator expression. Only unprofiled end-to-end
timings support a speed comparison.

For Dapper, MediatR, pytest and Click, build fresh indexes in separate
data directories with hash seed zero. Compare [normalized snapshots](multi45.py)
including files, symbols, relations, stored import facts, metadata,
the extraction fingerprint and an FTS query. All four sets of hashes
matched. This parity check applies to the isolated optimization.
The graph changes in the combined writer deliberately alter persisted
relations.

## Integrated comparison

Repeat the same driver with all changes from cycle 52 (`fd6c8b2`).
For each project run four fresh processes per revision in ABBA BAAB
order. A uses writer 39 and B uses writer 40. Times are medians in ms.

| Project | Wall A → B | CPU A → B |
| --- | ---: | ---: |
| cJSON | 202.0 → 194.5 | 196.5 → 188.9 |
| Cobra | 179.5 → 174.4 | 172.0 → 168.2 |
| Dapper | 990.6 → 940.4 | 946.3 → 906.5 |

All three medians fell. CPU ranges overlapped on every project.
Even the Dapper baseline shifted between the two experiments. Compare
within a run and repeat on larger inputs before estimating a general
speedup. Include a large Rust crate to measure the new method checks.
