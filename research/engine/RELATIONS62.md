# Cycle 62 · Validating relation enums

The [cycle 61 mapper](RELATIONS61.md) still called three enum constructors
for almost every reference. All three take strings. Using
`functools.cache` on each constructor preserves its validation and
returns the same enum member for later occurrences. Exceptions never
populate a cache. Across all workspaces the current enums admit only
four relation kinds, three confidence levels and five resolution methods.
No rows, identifiers or source text are cached.

## High-degree reads

Using the [cycle 59 replay](INSPECT59.md#reproduce) at `60d2ebf`, collect
the SQLite rows mapped by each call to `_relations_for_symbols`. Keep
each direction separately and count both anchors together. A read with
at least 100 rows qualifies. This selected 148 outgoing reads (27,229
rows, maximum 463) and ten incoming reads (1,222 rows, maximum 181).
Repeated requests retain their original weight.

For each trial, change one part of `_map_relation` in isolation. Feed
the same 28,451 rows to each variant in replay order and discard the
return values. Warm each variant once, disable cyclic GC, rotate the
starting variant each pass and take 21 process CPU timings per variant.
The table reports median nanoseconds per row and median within-pass
savings relative to the baseline. This excludes SQL and row fetching.

| Mapper | ns per row | CPU saved per row, ns |
| --- | ---: | ---: |
| Cycle 61 | 2,205 | — |
| Reuse validated enums | 1,931 | 286 |
| Leave enum strings unvalidated | 1,839 | 367 |
| Look up fields by integer offset | 1,502 | 702 |
| Construct a plain tuple | 1,319 | 891 |
| Pass fields to `Relation` positionally | 1,901 | 307 |
| Plain tuple, offsets and no validation | 320 | 1,888 |

These differences estimate costs and need not add up. Reusing validated
enums saved 12.95% of mapper CPU. The offsets assume a fixed
`SELECT *` column order. Positional construction makes it easy to swap
similar fields in a 14-argument call. A tuple drops the frozen model's
interface and raw strings bypass validation. Keep named fields and
keyword arguments.

## Equivalence

Compare the complete ordered relation lists for both revisions in one
snapshot per request, including identity checks on all three enum fields.
All 46,971 incoming and 151,588 outgoing relations matched. The 6,849
replies also matched the cycle 61 file byte for byte (41,089,905 bytes
including LF after each reply). SHA-256 remains
`018379ad2c780262d1cfde91c1fa0f06e2d1edf8cd93850fd91929f93c91218f`.

Repeat the [shuffled projection check](RELATIONS61.md#equivalence),
also corrupting kind and confidence independently. The 243 combinations
of absent, NULL or populated optional columns times six cases each
produced identical relations or identical conversion errors. The test
suite also checks invalid enum values on a real index after a valid read.

## Paired inspections

Follow the [cycle 61 paired procedure](RELATIONS61.md#reproduce) for
`60d2ebf` and `0c64c38` on read-only copies of the frozen indexes.
Switch the two implementations inside one process, keep each revision's
module globals and alternate the first revision on each request.
Reverse the starting arm on each of four passes. Time `inspect_symbols`
alone on a shared Apple M4 with Python 3.14.4 and SQLite 3.50.4.
Report medians across passes and the median of the four paired changes.

| Core measurement | Before | After | Median paired change |
| --- | ---: | ---: | ---: |
| Total elapsed, s | 10.887 | 10.885 | −0.68% |
| Process CPU, s | 10.388 | 10.340 | −0.81% |
| p50 per call, ms | 1.445 | 1.431 | −0.67% |
| p95 per call, ms | 2.616 | 2.611 | −0.87% |
| C# elapsed, s | 7.506 | 7.496 | −0.92% |
| Go elapsed, s | 0.088 | 0.082 | −1.77% |
| Rust elapsed, s | 3.298 | 3.299 | −0.40% |

Process CPU fell in all four passes by 1.15%, 0.53%, 1.09% and 0.40%.
Elapsed time ranged from 1.78% faster to 0.05% slower and p95 from 2.59%
faster to 0.58% slower. Load varied, so the results do not establish a
consistent wall-time gain. Only 59 calls used Go alongside 2,420 Rust
and 4,370 C# calls.

Next, measure how many relation objects reach the final evidence groups
and where the others drop out. Check ordering, omitted counts and site
ranking before considering any change that defers construction.

## Where the sites disappear

A separate instrumented pass on the same 6,849 requests retained the
digest above. Counts follow the two directions of each call independently.
They measure rows and site occurrences across requests, including repeats.

| Stage | Incoming | Outgoing | Total |
| --- | ---: | ---: | ---: |
| Rows from _relations_for_symbols | 46,971 | 151,588 | 198,559 |
| Reference sites in _build_groups | 37,505 | 151,275 | 188,780 |
| Sites in groups kept by _build_selected | 27,834 | 95,386 | 123,220 |
| Sites in final reply groups | 26,266 | 89,821 | 116,087 |

Count the length of each read result, then sum each group's site count at
group construction and again on return from selection, before trimming.
For the final step sum the lengths of field 4 (zero-based) across callers,
refs_in, callees and refs_out. Count hypotheses separately from these groups.
The first transition excludes non-reference rows such as containment.

Group selection accounts for 65,560 of the 72,693 omitted reference sites
(90.19%). Another 7,133 disappear between selection and the final reply.
A site omitted from the wire can still influence counts, ordering or test
diversity. A useful next experiment is to delay constructing full Python
objects until after ranking, retaining the inputs needed to reproduce
those decisions. A SQL LIMIT alone could silently change the evidence.
