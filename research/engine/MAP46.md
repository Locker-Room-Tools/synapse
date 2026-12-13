# Cycle 46 · Warm edit costs in the full VS Code index

On 32 paired edits of the [cycle 45 file](MAP45.md), median wall time
fell by 23.9% and process CPU by 23.2%. Compare the two builds within
this replay. Host load varied and even the baseline was slower than in
the previous cycle.

## Where the time went

Profile one sequence of four warm edits using cProfile after a separate
warm-up sequence. Medians in milliseconds include nested work. Each
line is measured independently and the times overlap.

| Operation | Cycle 45 | Map and resolution changes |
| --- | ---: | ---: |
| Parse and extract source | 301 | 341 |
| Gather incremental resolution facts | 231 | 204 |
| Build suffix tables inside that step | 137 | 98 |
| Read indexed files by path | 77 | 89 |
| Read both map snapshots | 110 | 28 |
| Refresh an isolated file in the map | 160 | 10 |
| Select entrypoints inside that refresh | 144 | 0 |

These profiles include instrumentation overhead and run on a shared
machine. The separate paired replay below times uninstrumented calls.
The second profile isolates the map and resolution changes, without
the [relation writer](RELATIONS46.md).

- [Map snapshots](../../src/synapse/core/index/reads.py) previously
  read all 1,253 declarations and 6,272 relations twice and sorted by ID.
  The watch projection now takes the declaration fields used by the
  map, 941 containment edges, 179 imports and 667 trusted references.
  It leaves all other evidence in the database. A separate warm read
  took 38.0 ms for the full graph and 7.7 ms for the map projection
  across ten measurements per method after two warm-ups.
- [Isolated map refresh](../../src/synapse/core/index/repo_map.py)
  can reuse entrypoints when neither the filename nor the old or new
  declaration names can contribute. Check simple and qualified names,
  including capitalized variants. This avoids scanning all paths,
  resolving twelve spellings and loading declarations in candidate files.
  Existing safeguards for area changes, anchor ranking and bridges apply.
- [Resolution](../../src/synapse/core/indexing/resolution.py) previously
  searched the entire list before appending each declaration to a suffix
  bucket. The input mapping contains each ID once and each subsequent
  suffix is shorter. Appending directly removes quadratic scans for
  common names. Sorting by ID and all ambiguity checks remain in place.
  This optimization also applies to the full build. Cold timing was
  outside the comparison.

## Paired replay

Build a fresh cycle 45 index at `6e804b2` from the same 16,734 source
files as [cycle 44](MAP44.md). Use CPython 3.14.4 on macOS arm64.
Clone the closed SQLite store on APFS for each worker. Compare A
(`6e804b2`) with B (`72e4514`, including `8273abe`). Run the four
edits in the same order as [cycle 45](MAP45.md). Each worker has its
own process. Write the same bytes before each call. Wait for one worker
to finish before issuing the other call. Discard a warm-up sequence.
Use AB, BA, BA, AB, BA, AB, AB, BA for the eight measured sequences.
Time only `WatchWorker.apply_batch`. Each batch reindexes one path.

| Edit | Median wall ms A / B | Median CPU ms A / B | Lower wall in B | Lower CPU in B |
| --- | ---: | ---: | ---: | ---: |
| Body and restoration | 1,288 / 926 | 1,031 / 810 | 14/16 | 16/16 |
| Export addition and removal | 1,044 / 790 | 844 / 651 | 13/16 | 14/16 |
| All edits | 1,113 / 847 | 921 / 707 | 27/32 | 30/32 |

Wall times ranged from 606 to 6,562 ms in A and 510 to 6,262 in B.
Retain all samples. The median paired reduction was 227 ms wall and
195 ms CPU. The measurement excludes filesystem events and MCP latency.

## Eight-project replay

Use the [cycle 45 paired follow-up](MULTI45.md) with A and B as defined
above. Each project contributes 16 observations per build. The four
sequences run in AB, BA, BA, AB order, switching workers at each edit.
All 32 intermediate states matched forced builds and the previous writer,
including file and per-file graph hashes, import facts, metadata and
ranked search. Foreign keys and the external-content FTS checks passed.

| Project | Median wall ms A / B | Median CPU ms A / B | Lower wall in B | Lower CPU in B |
| --- | ---: | ---: | ---: | ---: |
| Click | 280.2 / 260.1 | 234.9 / 206.9 | 9/16 | 12/16 |
| pytest internals | 496.8 / 470.5 | 402.1 / 426.0 | 8/16 | 8/16 |
| Gin | 48.8 / 40.7 | 46.9 / 39.1 | 13/16 | 13/16 |
| Cobra | 57.6 / 38.9 | 54.0 / 37.6 | 16/16 | 16/16 |
| serde_json | 185.8 / 139.2 | 138.2 / 129.7 | 10/16 | 11/16 |
| ripgrep | 343.4 / 309.1 | 303.6 / 288.6 | 11/16 | 13/16 |
| Dapper | 704.6 / 807.1 | 642.2 / 688.6 | 9/16 | 12/16 |
| MediatR | 156.5 / 153.2 | 149.9 / 146.7 | 8/16 | 9/16 |
| All edits | 209.4 / 204.1 | 192.8 / 179.5 | 84/128 | 94/128 |

The median paired wall improvement was 7.6 ms. A second run of Dapper
and pytest repeated the higher Dapper wall median (523.4 / 536.3 ms)
and the higher pytest CPU median (298.3 / 301.0 ms). In that run B won
11/16 Dapper wall pairs and 12/16 pytest CPU pairs. The four edit types
have very different costs and load varied during both runs. Recheck
individual edit types on a quiet machine before drawing conclusions for
either project. The most consistent gains here were in Go.

## Full-index verification and next step

After each instrumented edit the stored repository map matched a fresh
computation on the same snapshot. The serialized map, symbol, relation,
import and ranked search digests matched the [cycle 45 checks](MAP45.md)
at all four steps. The changed file, its direct importer and 107 dependency
paths form the per-edit scope.

After restoring the original bytes, compare the entire paired B store
with the clean A store. All 508,305 symbols, 2,499,731 relations,
80,453 import facts, 16,734 file records excluding indexing timestamps
and all index metadata matched. The comparison omits SQLite rowids
and FTS internals. Foreign key and rank 1 FTS5 checks passed on both.

The next profile should separate parsing, query matching and binding
collection. Also test a narrower file listing while preserving file hashes
and visibility of competing imports. Reuse across edits would need a
strict memory bound and invalidation on index replacement or external writes.

Local scripts and logs in the cycle 46 worktree live under `.ai/`.
Use `profile46.py` for the worker profile, `compare.py` and `calc.py`
for the paired worker measurements, `paired.py` for the eight projects,
and `verify.sh` for the cross-build checks. These scripts depend on
local archives and the prior replay logs.
