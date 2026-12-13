# Cycle 63 · Reuse the order of one-hop evidence

Inspection already receives each direction sorted by kind, resolution,
confidence, line and unique relation ID. Filtering to references and
appending them to groups preserves site order. A group's first insertion
also ranks its best site. Incoming groups need no second sort. For
outgoing groups a stable sort by whether any site lies within the source
boundary keeps entirely hidden groups first. Caller diversity at the
cutoff, focus, site limits and omission accounting are unchanged.

## Paired replay

Use the [cycle 61 procedure](RELATIONS61.md#reproduce) at `05a4b94`
with the old and new `inspection._build_groups` in the same process.
Use each function's original globals. Alternate order on each request
and reverse the starting arm on the next pass. Compare complete strings
outside the timers. All 6,849 Go, Rust and C# batch replies matched on
all four passes. SHA-256 over replies with a newline after each was
`018379ad2c780262d1cfde91c1fa0f06e2d1edf8cd93850fd91929f93c91218f`.

| Pass | Baseline CPU, s | Reuse CPU, s | CPU change | Elapsed change |
| --- | ---: | ---: | ---: | ---: |
| 1 | 11.279 | 11.161 | −1.05% | −0.10% |
| 2 | 11.538 | 11.419 | −1.03% | −1.76% |
| 3 | 15.177 | 14.971 | −1.36% | −1.19% |
| 4 | 24.910 | 24.572 | −1.35% | −1.00% |

Median paired CPU fell 1.20% and elapsed time fell 1.09% on Python 3.14.
Host load varied substantially during concurrent tests. Treat the size of
the elapsed gain as uncertain. Keep the simpler grouping code.

For a separate equality check take every 40th pair starting at zero from
the concatenated Go, Rust and C# traces. Inspect the first handle alone
with all six focus options at 500 and 2,400 estimated tokens. All 2,064
additional replies matched byte for byte.

## Deferred objects

The [cycle 62 counts](RELATIONS62.md#where-the-sites-disappear) suggested
delaying full relation construction until after group selection. We tried
a temporary slotted record retaining the SQLite row, endpoint IDs and
paths, names, kind, usage, line, resolution, confidence and ID for ranking.
Run the original grouping logic, then map only sites in the four kept
group lists to full relations on return from selection. Replay the same
6,849 requests twice against the original implementation.

All replies matched. CPU moved −0.08% and +0.47%, elapsed −0.09% and
+0.63%. Ranking already needs most fields, and the retained rows must
be processed again. Drop this prototype. The next measurement should
isolate the cost of loading full endpoint symbols before selection.
