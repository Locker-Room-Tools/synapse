# Cycle 20 · Indexing cost since 0.7.0

## Cumulative result through cycle 19

Forced indexing of 3,016 files across six snapshots took **12.46 s**
elapsed at `9f47d3c`, down from **29.85 s** at `v0.7.0` (`36e710a`).
Every project used less CPU and elapsed time in each of four pairs.
The six SQLite databases grew from 370.9 to 393.7 MB (+6.2%).

| Snapshot | Files | CPU seconds | Elapsed seconds | Elapsed change | Database MB |
| --- | ---: | ---: | ---: | ---: | ---: |
| VS Code base and editor · TypeScript | 1,447 | 14.805 → 5.903 | 15.595 → 6.446 | −58.7% | 212.5 → 228.1 |
| Synapse · Python | 174 | 1.983 → 1.064 | 2.028 → 1.081 | −46.7% | 18.2 → 19.1 |
| Scriban · C# | 222 | 3.160 → 1.271 | 3.237 → 1.309 | −59.5% | 43.4 → 45.0 |
| Prometheus client · Go | 166 | 1.184 → 0.556 | 1.233 → 0.576 | −53.3% | 14.9 → 20.9 |
| Tokio · Rust | 813 | 4.254 → 1.821 | 4.402 → 1.901 | −56.8% | 49.9 → 58.5 |
| curl · C | 194 | 3.182 → 0.938 | 3.265 → 0.965 | −70.5% | 31.9 → 22.2 |
| Whole pass | 3,016 | 28.460 → 11.542 | 29.847 → 12.461 | −58.2% | 370.9 → 393.7 |

Sum the six projects per pass before taking medians. Peak RSS on the
largest snapshot fell from 188.7 to 168.4 MB. Four smaller roots used
more memory. The Go database grew by 40.5%. These source sets exercise
different language features and omit parts of the upstream repositories.
No language-wide speedup or improvement in target accuracy follows from
these timings.

### Where CPU time went

| Instrumented phase | 0.7.0 | Cycle 19 |
| --- | ---: | ---: |
| Parse sources | 5.867 s | 5.518 s |
| Replace symbols and structural relations | 7.580 s | 0.896 s |
| Reconcile references including writes | 13.293 s | 2.394 s |
| ↳ Build reference relations | 1.052 s | 0.674 s |
| ↳ Write reference relations | 11.752 s | 1.462 s |
| Finalize deferred indexes and FTS | Included in writes | 0.983 s |

The largest difference is in writes. Part of that work moved to
[finalization](BUILDS.md). Nested timings overlap. Parsing on TypeScript,
Go and Rust took longer than in 0.7.0 as language coverage changed. The
comparison includes all intervening changes and cannot isolate one cause.

### Reproduce

Use the [cycle 17 roots](CYCLE17.md#inputs-and-verification) for the first
five entries and the [cycle 14 curl root](../navigation/C14.md) for C.
Use the same interpreter, installed grammars and project paths in both
arms. This run used Python 3.14.4 and SQLite 3.50.4. Extract `src` with
`git archive` at each revision. From the current research checkout run

```sh
python -m research.engine.cold_pair --cross-version \
  "$release/src" "$cycle19/src" "$vs" "$synapse" "$scriban" "$go" "$tokio" "$curl"
```

[The runner](cold_pair.py) alternates AB, BA, BA, AB per project.
Each invocation of [cold10](cold10.py) uses a fresh process and data
directory. Time `index_workspace(force=True)` with phase probes enabled.
Filesystem caches remain warm between runs. Process startup, validation,
MCP transport and navigation are outside the timed interval.

All 48 builds passed SQLite quick checks, foreign key checks and FTS
integrity validation. The runner compares a digest of indexed paths,
languages and content hashes across all runs. By default it also requires
identical graph, map and ranked search digests across revisions. Use
`--cross-version` only for intentional output changes. It still checks
all three digests across repeats of each revision.

## Cycle 20 · Reuse immutable resolution outcomes

A missing or ambiguous target carries only a null ID, low confidence and
a resolution method. Reuse those two frozen values. Keep all candidate
lookups, site-specific guards, positive targets and relation IDs local.

Replay each file's `build_reference_relations` with the cycle 19 and
current resolution functions on identical arguments, alternating ABBA
and BAAB by file. Compare all four returned lists. All **286,687** sites
matched across the six roots. They included 112,247 ambiguous and 79,727
unresolved references. The sum of process CPU divided by two fell from
849.8 to 797.1 ms (−6.2%). All six roots improved in this replay. This
measures relation construction alone and is separate from the cumulative
timings above. Fresh indexes also matched cycle 19 on graph, map and
sampled FTS results. On VS Code, run [burst](burst.py) with
`--cross-file --verify` to edit and revert one and then two callers.
All four watch snapshots matched the corresponding forced rebuild and
the cycle 19 graph and repository map.

## SQLite experiments

Replay 192,639 VS Code relation rows in rowid order, grouping consecutive
rows by file and reference versus structural kind. Load the file table
in a fresh deferred schema. Time the inserts, then include all remaining
index creation, commit and close. Exclude input reads and grouping.
Each variant ran four times in rotating order. Times are median CPU
seconds. This isolates relation writes and omits symbol population,
per-file replacement checks and parsing.

| Variant | Insert only | Through close |
| --- | ---: | ---: |
| Current 64-row cap and default cache | 1.040 | 1.709 |
| 8 MiB page cache target | 1.031 | 1.726 |
| 32 MiB page cache target | 0.956 | 1.640 |
| Build the file and kind index after inserts | 0.881 | 1.684 |
| Add 128 and 256 row batches | 1.007 | 1.730 |

Keep the current SQLite settings. The 32 MiB target won three of four
comparisons through close and raises the cache target by about 30 MiB per
connection. Delaying the file and kind index also won two of four and
requires a separate write path to avoid scanning for previous relations
on every file. Larger batches increased median cost through close.

## Navigation guard

On the separate [16-project panel](../benchmarks/PRIMARY.md), compare
0.7.0 and cycle 20 by repository, path, start line, name and kind. Of
256 sampled declarations per version, 241 matched. The remaining 15
per version were excluded. Count both orientation and direct handle
inspection with `o200k_base`. The harness uses the known handle even when
orientation misses.

| Language | Shared probes | Tokens in 0.7.0 | Tokens in cycle 20 |
| --- | ---: | ---: | ---: |
| C | 57 | 61,640 | 60,049 |
| C# | 64 | 84,153 | 84,070 |
| Go | 59 | 65,190 | 53,240 |
| Rust | 61 | 72,986 | 74,833 |
| Total | 241 | 283,969 | 272,192 |

Token cost fell 4.1%, mostly in Go. Rust rose 2.5%. Both versions found
231 targets in orientation. Displayed relation sites fell from 1,273
to 1,263. Source characters rose from 97,843 to 97,847. This measures
fixed probes and cannot establish total agent task cost. Against cycle
19 all 256 pairs of compact JSON responses matched byte for byte.
