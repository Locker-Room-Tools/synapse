# Cycle 60 · Evidence selection after a path miss

All 6,849 ordinary two-handle inspections from the [cycle 59 replay](INSPECT59.md)
matched byte for byte between `b28e384` and `0e3547f`. The same 41,089,905
bytes, including one LF per reply, also matched the saved cycle 59 output.
The SHA-256 stays
`018379ad2c780262d1cfde91c1fa0f06e2d1edf8cd93850fd91929f93c91218f`.

## Where selection spends time

Profile every tenth request per language, starting at zero. In 685 calls
to `inspect_symbols`, `_build_selected` took 1.326 of 1.969 seconds before
the change and 1.106 of 1.741 seconds after. The table groups cumulative
cProfile times under selection by direct child function. Each row includes
fetching and materializing its results. SQL counts are SQLite `execute`
calls in each family, identical in both runs.

| Family | SQL calls | Before, ms | Share before | After, ms |
| --- | ---: | ---: | ---: | ---: |
| Incoming and outgoing relations | 1,370 | 372 | 28.1% | 360 |
| Verified source windows | 0 | 316 | 23.8% | 140 |
| Selected and endpoint declarations | 1,357 | 164 | 12.3% | 159 |
| Unresolved references by name | 1,981 | 157 | 11.8% | 150 |
| Top-level declarations and counts | 2,740 | 152 | 11.5% | 149 |
| Relation grouping and limits | 0 | 65 | 4.9% | 65 |
| File hashes and language metadata | 1,946 | 45 | 3.4% | 41 |
| Remaining selection work | 0 | 55 | 4.2% | 42 |
| Total | 9,394 | 1,326 | 100% | 1,106 |

Each run executed 14,323 SQL statements overall. The rest were connection
setup, snapshot handling and class peer queries. Profile timings vary with
system load. The paired measurements below isolate the source change.

## Verified windows

Of the original 316 ms across 1,370 windows, whole-file CRLF replacement
and splitting took 180 ms. The reader still reads and hashes the entire
file on every request. It now iterates over those same bytes by LF,
skips preceding lines and collects at most one row beyond the requested
limit to detect truncation. Only the returned lines undergo UTF-8 decoding
and CRLF normalization. Reading late windows still scans the prefix.

The regression test checks invalid UTF-8, bare CR, a Unicode line separator,
CRLF, a blank line and the distinction between truncation and the end
of the declaration. A separate local comparison matched 25,000 generated
windows with varied line endings, invalid bytes, empty input, out-of-range
starts, nonnegative declaration ends and small or oversized line limits.

## Paired timing

Four passes on a shared Apple M4 with Python 3.14.4 and SQLite 3.50.4.
Each column gives the median across passes. Changes use the ratio within
each pair before taking the median. Other jobs ran concurrently.

| Core measurement | Before | After | Median paired change |
| --- | ---: | ---: | ---: |
| Total elapsed, s | 20.671 | 17.543 | −15.21% |
| Process CPU, s | 17.948 | 15.451 | −15.30% |
| p50 per call, ms | 2.504 | 2.142 | −14.37% |
| p95 per call, ms | 5.355 | 4.360 | −17.91% |
| C# elapsed, s | 13.221 | 11.708 | −11.45% |
| Go elapsed, s | 0.106 | 0.098 | −5.54% |
| Rust elapsed, s | 5.131 | 3.947 | −22.88% |

Baseline elapsed times ranged from 12.70 to 28.40 seconds. Within each
pair, elapsed time fell by 10.88% to 15.62% and process CPU by 12.85%
to 15.76%. The 59 Go calls make a small sample compared with 2,420
Rust and 4,370 C# calls.

## Reproduce

1. Reuse the frozen indexes and the ordered Go, Rust and C# handle pairs
   from the [cycle 59 procedure](INSPECT59.md#reproduce). Set
   `PYTHONHASHSEED=0`, `SYNAPSE_NO_IGNORE_BOOTSTRAP=1` and an isolated
   `SYNAPSE_DATA_DIR`. Run each revision in its own process for the
   byte comparison. Compare the concatenated UTF-8 replies with one LF
   after each.
2. Run cProfile separately on the sample. Group direct callees of
   `_build_selected` and attribute `sqlite3.Connection.execute` counts
   using their callers. Group the two symbol lookups together. File
   metadata includes content hashes, usage languages and workspace
   languages. Relation processing includes `_build_groups` and
   `_limit_incoming`.
3. For paired timings switch only `inspection.read_verified_source_window`
   between the two revisions in the same process, keeping each reader's
   original module globals. Run both arms for each request, alternating
   order and reversing the starting arm on the next pass. Time the entire
   `inspect_symbols` call with `perf_counter_ns` and `process_time_ns`.
   Use the median and nearest-rank p95 for elapsed time per call.
   This excludes indexing, readiness checks, orientation, the path request,
   MCP transport and model work.

Next, profile row retrieval and conversion in `_relations_for_symbols`.
One-hop reads now take about a third of sampled selection time. Keep
incoming and outgoing ordering and stored evidence intact.
