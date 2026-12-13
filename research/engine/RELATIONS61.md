# Cycle 61 · Reading relation evidence

The [cycle 60 profile](SELECT60.md) put incoming and outgoing relation
reads at about a third of evidence selection time. The shared relation
mapper rebuilt the list of SQLite column names for each of five optional
fields. A current row has all five columns, even when their values are
NULL. Reading each by name and handling a missing column with
`IndexError` removes those lists. Integer and enum conversion still
raise on invalid data. SQL, indexes, batching and ordering are unchanged.

## Equivalence

Across the [cycle 59 replay](INSPECT59.md#reproduce), `e39c742` and
`f840152` produced identical lists of **198,559 relations** across
13,698 one-hop reads (46,971 incoming and 151,588 outgoing relations).
Comparing the complete lists checks order and every field, including
confidence and usage, even when the response budget drops evidence.
All 6,849 replies also matched the cycle 60 output byte for byte.
The 41,089,905 bytes include one LF per reply.
SHA-256 stays
`018379ad2c780262d1cfde91c1fa0f06e2d1edf8cd93850fd91929f93c91218f`.

The regression test reads a v2 database before migration and compares
the result with the migrated row. A separate local comparison matched
972 shuffled projections. For each of the 243 combinations of absent,
NULL and populated optional columns, test the row as given and with
each of the two integer fields and the resolution replaced in turn by
invalid text. Compare either the complete relation or the conversion
error.

## Where the time goes

Mean cumulative milliseconds over four cProfile passes per revision.
Each pass sampled every tenth request per language starting at zero.
The 685 inspections made 1,370 queries and mapped 19,148 rows in
`_relations_for_symbols`, avoiding 95,740 column lists per sample.
SQLite starts stepping the query during `execute` and finishes during
`fetchall`, so both rows include database work.

| Work | Before, ms | After, ms |
| --- | ---: | ---: |
| SQLite `execute` | 69.8 | 65.8 |
| Cursor `fetchall` | 51.8 | 52.8 |
| Row conversion in `_map_relation` | 186.6 | 165.1 |
| Batch and list handling | 20.1 | 23.0 |
| Total relation reads | 328.2 | 306.7 |

The profile attributes about 57% of baseline relation read time to
row conversion. Treat these samples as a breakdown of work. Profile
totals vary with machine load and include profiler overhead. Use the
paired runs below to estimate the CPU change.

A separate trial compared SQL variants on the same sample with the new
mapper. This used a local copy opened in the default connection mode.
Within each open snapshot, rotate the order of four
implementations over four repetitions per direction, time only the
relation reads with the process CPU clock and check complete list
equality. The original implementation took 538 ms total. Direct
column lookup took 457 ms, sorting in Python instead of SQLite took
456 ms and issuing a separate ordered query per endpoint took 491 ms.
Neither SQL change justified replacing the batched ordered query.

## Paired timings

Four full passes on a shared Apple M4 with Python 3.14.4 and SQLite
3.50.4. The table shows medians across passes. The change column uses
the median of within-pass ratios. Other jobs ran concurrently.

| Core measurement | Before | After | Median paired change |
| --- | ---: | ---: | ---: |
| Total elapsed, s | 28.083 | 27.711 | −1.46% |
| Process CPU, s | 23.934 | 23.582 | −1.56% |
| p50 per call, ms | 3.502 | 3.466 | −1.56% |
| p95 per call, ms | 8.669 | 8.546 | −0.35% |
| C# elapsed, s | 21.671 | 21.284 | −1.95% |
| Go elapsed, s | 0.182 | 0.171 | −0.84% |
| Rust elapsed, s | 7.088 | 7.055 | −2.49% |

Process CPU fell in every pass, by 1.36% to 1.69%. The baseline took
19.99 to 46.98 seconds as load changed. Within pairs, elapsed time
ranged from 3.89% faster to 9.20% slower and p95 from 3.14% faster to
1.31% slower. Neither measure establishes a reliable wall-time gain.
Go contributes just 59 calls alongside 2,420 Rust and 4,370 C# calls.

## Reproduce

1. Reuse the frozen indexes and ordered handle pairs from the
   [cycle 59 procedure](INSPECT59.md#reproduce). Open each with
   `SymbolIndex(db_file_path(root), read_only=True)`. Compare replies in
   separate processes. Separately run both `_relations_for_symbols`
   implementations against the same snapshot with the same arguments
   and compare each pair of lists.
2. Run cProfile separately, alternating revision order each pass.
   Attribute `execute` and `fetchall` to `_relations_for_symbols`
   and count only `_map_relation` calls from its generator. The mapper
   also serves other queries.
3. For paired timings switch `reads._map_relation` and
   `ReadProjections._relations_for_symbols` between revisions in one
   process, retaining each revision's globals. Alternate order on each
   request and reverse the starting order on the next pass. Time the
   whole `inspect_symbols` call with `perf_counter_ns` and
   `process_time_ns`, using nearest-rank p95. Compare both replies
   outside the timer. This excludes the path request, indexing,
   readiness checks, MCP transport and model work.

Next, break down row conversion by enum validation, field lookup and
object construction. Keep invalid-value errors and legacy reads intact.
