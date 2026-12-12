# Cycle 21 · Local calls, Go storage and Rust navigation

## Go and Rust parsing

Profiling the six cycle 20 roots pointed to repeated syntax ancestor walks in
`local_function_targets`. The resolver walked up from every shadowing
pattern and bare call even when the file declared no matching function.

Start with an exact spelling check against the file's eligible functions.
The final lookup still requires a unique target in the caller's package
or module. Check shadow patterns against the surviving call names before
walking up to the owner. For shadowing, retain NFC normalization and Rust
raw identifier handling. Attributes, indirect calls and barriers retain
their existing checks. A discarded candidate still produces a neutral
reference. Schema, writer, extraction fingerprint and MCP stay unchanged.

### Paired results against cycle 20

Use the four Go and four Rust [cycle 17 roots](CYCLE17.md#inputs-and-verification)
and [cold_pair](cold_pair.py) in its default strict mode. Compare the
`src` tree at `6f28348` with the candidate using the same interpreter and
grammar binaries. Run AB, BA, BA, AB per project with a fresh process
and database per build. Sum projects within each pass before taking the
median. Times are seconds. CPU includes all forced indexing phases.

| Snapshot | Files | Parse CPU | Total CPU | Elapsed | Elapsed change |
| --- | ---: | ---: | ---: | ---: | ---: |
| Go | 392 | 0.979 → 0.754 | 2.000 → 1.753 | 2.129 → 1.902 | −10.7% |
| Rust | 1,327 | 3.563 → 3.009 | 6.424 → 5.862 | 6.872 → 6.318 | −8.1% |
| Both | 1,719 | 4.541 → 3.763 | 8.423 → 7.615 | 9.001 → 8.220 | −8.7% |

Each language aggregate improved in all four pairs on all three metrics.
Individual projects varied. Total CPU fell in 25 of 32 project pairs.
Across the four passes the combined elapsed reduction ranged from 5.4%
to 11.1%. The largest observed process RSS was 92.3 MB before and
89.7 MB after. The [cycle 20 six-root result](CYCLE20.md) measures a
different workload. Its reduction cannot be added to these percentages.

To isolate the lookup, wrap `parser.local_function_targets` and call
the old and new implementations on identical symbols, captures and
scope types, alternating ABBA and BAAB on successive invocations. Time
only the function with `process_time_ns`, sum and divide by two. All
returned maps matched across 1,104 invocations and 2,369 call targets.
Go fell from 184.8 to 36.1 ms, Rust from 297.0 to 84.5 ms.

### Equivalence

- All 64 forced builds passed SQLite, foreign key and FTS integrity
  checks. Inputs, symbol and relation rows, repository maps and sampled
  ranked FTS results matched between revisions for every root.
- [parser11](parser11.py) with local snapshots and `--verify` matched
  complete parsed values on the six cycle 20 roots, covering 3,016 files,
  82,967 symbols and 286,687 reference sites.
- On the [16-project panel](../benchmarks/PRIMARY.md), compare graph
  digests and SHA-256 of each compact orientation and inspection response
  before JSON decoding. All 256 pairs of responses matched cycle 20.
- Tests cover a decomposed Unicode binding in a Rust tuple pattern, a raw
  identifier in a separate caller and a Go file with no free function.

## Go database growth since 0.7.0

Build each root with `force=True` at `v0.7.0` and `6f28348`. Match every
indexed path and content hash. Compare `sum(pgsize)` grouped by name in
SQLite `dbstat`, and row counts grouped by relation kind. MB are decimal.

| Go root | Files | Database MB | Growth | Unresolved index MB | Containment rows |
| --- | ---: | ---: | ---: | ---: | ---: |
| Gin | 99 | 8.70 → 11.70 | 34.4% | 1.00 | 668 → 3,010 |
| Chi | 91 | 4.12 → 5.60 | 36.0% | 0.45 | 299 → 1,317 |
| Cobra | 36 | 4.02 → 5.19 | 28.9% | 0.32 | 180 → 1,058 |
| Prometheus client | 166 | 14.87 → 20.89 | 40.5% | 1.94 | 1,155 → 4,244 |
| Total | 392 | 31.72 → 43.38 | 36.8% | 3.72 | 2,302 → 9,629 |

The four projects kept exactly 33,988 reference rows and 2,068 import
edges. Only containment increased the relation count. Go package clauses
now scope declarations throughout the file. Joining `contains` edges to
their source symbols identified 3,003 package edges on Prometheus alone.
Its method count rose from 597 to 679, and qualified method names from
5,616 to 20,838 characters in total. The relation table grew by 1.95 MB,
its primary key index by 0.86 MB and the partial unresolved-reference
index by 1.94 MB. The latter accounts for 32.2% of the 6.02 MB increase.

### Does the partial index help?

Run [sql_replay](sql_replay.py) with `--sql-counts` on temporary copies
of the current indexes. Each project has 70 warm single-handle probes
per pass, including ten frequent unresolved names. Four passes per arm
give 280 samples per arm per project. Responses matched byte for byte.
SQLite selected the partial index for the bounded lookup on all four
roots. Each selected symbol performs this lookup during inspection.

| Median ms without → with index | All probes | Frequent unresolved names |
| --- | ---: | ---: |
| Gin | 3.08 → 3.03 | 2.14 → 1.78 |
| Chi | 2.55 → 2.50 | 1.59 → 1.40 |
| Cobra | 3.17 → 3.12 | 1.80 → 1.92 |
| Prometheus client | 3.42 → 3.28 | 2.97 → 2.34 |

Overall differences are small. Three of four p95 values increased.
Other verification work ran concurrently, so treat these as exploratory
timings. Preserve the index given the [large workspace results](LOOKUPS5.md).
A future storage experiment could target duplication of stable IDs in
relation keys while checking lookup order and watch consistency.

## Rust context cost since 0.7.0

Use the cycle 20 panel and `o200k_base`. Match both versions by repo,
path, start line, name and kind. Of 64 samples per revision, 61 matched.
Orientation found 59 of those targets in each version. Inspection uses
the known handle even on a miss. Displayed relation sites changed from
292 to 290 and source characters from 25,969 to 25,971.

| Component | Additional tokens across 61 probes |
| --- | ---: |
| Orientation | 585 |
| Inspection extraction coverage | 1,037 |
| Remaining inspection fields | 225 |
| Total | 1,847 |

Count each original JSON response. Replace just `coverage.extraction` in
the current inspection with the corresponding old value, serialize with
compact separators and count again. The difference is 17 tokens per
inspection. Rust now advertises invocation evidence and the boundaries
of same-module lookup, receiver dispatch, macros and conditional
compilation. Preserve this disclosure.

The `len` and `mul` orientation responses cost 400 and 198 extra tokens
respectively. They returned eight and four additional weak candidates.
The remaining 59 orientation responses together saved 13 tokens.
The aggregate change from 72,986 to 74,833 tokens (+2.5%) is specific
to these fixed probes. It does not measure total task cost or establish
whether agents benefit from each additional weak candidate.
