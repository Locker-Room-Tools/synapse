# Cycle 18 · Collect scope facts once and look up bindings by name

Starting point `2648bfc`. This implements the [cycle 17 experiment](CYCLE17.md)
and removes a second traversal of the syntax tree. The two changes were
measured together.

## Implementation

- `FileScope` groups bindings by exact spelling in declaration order. Each
  lookup still checks byte ranges, including both endpoints. Type evidence
  still fails on conflicting declarations or a conflicting nested binding
  in the same frame. A parameter alone still does not count as reassignment.
  The groups contain references to the original bindings. They are derived
  per snapshot and excluded from construction, representation and equality.
- In the Scriban baseline profile, `_build_file_scope` took 703 ms, including
  433 ms in the recursive walk. Over 422,000 nodes passed through that walk.
  The combined tree-sitter query now has one extra pattern generated from
  the scope-relevant node types in `ReferenceSyntax`. The pattern captures
  just those nodes in traversal order. Its pattern index separates them
  from symbol and usage matches. The same scope rules process those captures.
- Python and C# supply this metadata. TypeScript uses separate module
  bindings and serves as a control. No persistent index, schema, writer,
  reference semantics or MCP contract changed.

## Forced indexing

Use [the cycle 17 snapshots and paired runner](CYCLE17.md#reproduction).
Compare an archive of `2648bfc` with the cycle 18 sources. Pass the seven
roots in the order below. Each pair uses a fresh process and empty data
directory per root, alternating AB, BA, BA, AB. Each cell reports the
median of four measurements per version. RSS is process high-water memory
at the end of indexing in decimal MB. OS caches and host load can vary.

| Root | Files | CPU ms | Elapsed ms | Peak RSS MB | CPU wins |
| --- | ---: | ---: | ---: | ---: | ---: |
| Synapse | 174 | 1,721 → 1,375 | 1,819 → 1,435 | 69.5 → 70.4 | 3/4 |
| Dapper | 165 | 1,477 → 1,054 | 1,621 → 1,094 | 88.5 → 86.6 | 4/4 |
| MediatR | 160 | 700 → 646 | 725 → 684 | 75.3 → 74.6 | 4/4 |
| Scriban | 222 | 1,991 → 1,581 | 2,070 → 1,684 | 93.9 → 93.5 | 4/4 |
| fast-member | 15 | 222 → 199 | 239 → 225 | 62.4 → 61.5 | 4/4 |
| CPython standard library | 655 | 9,741 → 7,806 | 10,312 → 8,458 | 147.7 → 154.7 | 4/4 |
| VS Code base and editor | 1,447 | 8,698 → 8,019 | 9,490 → 8,532 | 170.0 → 170.7 | 1/4 |

Sum projects within a pass before computing each group median. C# CPU
fell from 4,390 to 3,481 ms (20.7%) and elapsed time from 4,654 to
3,687 ms (20.8%). Python CPU fell from 11,454 to 9,484 ms (17.2%)
and elapsed time from 12,131 to 9,917 ms (18.2%). Both groups improved in
all four CPU pairs. The VS Code median reflects one particularly slow
baseline run. Three of four pairs favored the baseline. This experiment
does not establish a TypeScript speedup.

| Group | Parse CPU ms | Reference construction CPU ms |
| --- | ---: | ---: |
| C# | 2,328 → 1,645 | 771 → 463 |
| Python | 4,552 → 2,949 | 1,326 → 444 |

CPython had 98,884 bindings. Its peak RSS grew in every pair, with a
median increase of 7 MB (4.8%). All database sizes stayed unchanged.
Scope groups live in memory while the pipeline retains the parsed scopes.

## Equivalence

All 56 builds passed SQLite, foreign key and FTS integrity checks.
Graph, repository map and ranked search digests matched within every root.
Compare the representations of symbols, raw references and scopes from
both parsers on the same bytes across all 2,838 files. The original scope
tuples matched, including binding order and frame boundaries. The derived
lookup dictionary is excluded from that comparison.

For the two examples in [the scope tests](../../tests/core/indexing/test_file_scope.py),
compare parsed results after truncation at each byte and after deleting
each individual byte. All 442 Python and 424 C# comparisons matched.
The [cycle 16 replay](C16.md) of 16 projects also retained all 512
orientation and inspection response hashes and graph digests.

## Watch

Use disposable copies of the three roots below. For each, save a SQLite
backup of a baseline forced build. Run another forced build after the edit.
Keep both expected graph and map digests. Start a fresh interpreter on a
copy of the backup per arm, using ABBA BAAB order. Apply the edit, then
revert it in the same worker. Time synchronous `WatchWorker.apply_batch`
including the transaction with the same phase probes as full indexing.
Check the graph and map outside the timed interval after every operation.

- In Scriban's `src/Scriban/TemplateContext.cs`, change
  `_cultures.Push(culture);` to
  `CultureInfo local = culture; _cultures.Push(local);`.
- In CPython's `zipfile/__init__.py`, extract the argument from
  `fp.seek(sum(_handle_prepended_data(endrec)))` into a local named
  `offset` on the same line and call `fp.seek(offset)`.
- In VS Code's `base/browser/animatedValue.ts`, change the comparison
  of `nowMs` and `this.startTimeMs + this.durationMs` from `>=` to `>`.

All 48 batches matched their forced builds. Each median pools four edits
and four reverts per arm. These observations are correlated.

| Root | CPU ms | Elapsed ms | Peak RSS MB |
| --- | ---: | ---: | ---: |
| Scriban | 249.0 → 242.1 | 304.8 → 281.6 | 66.9 → 66.2 |
| CPython | 249.3 → 193.1 | 261.2 → 205.9 | 64.4 → 63.1 |
| VS Code | 160.1 → 156.3 | 164.8 → 160.9 | 61.6 → 61.5 |

The first Scriban edit regressed from 286 to 316 ms CPU. The revert
fell from 140 to 131 ms. Six isolated compilations of the combined C#
query gave median CPU times of 117 and 111 ms. Compiling it on the first
use is expensive in both arms. With four edit/revert cycles per worker
and ABBA process order, discarding the first cycle left 12 batches per
arm. Their median CPU rose from 93.3 to 101.2 ms even as parse time fell
from 18.5 to 13.5 ms. Symbol replacement and map refresh both took longer.

To control for process drift, use one worker with both parser modules
loaded. Switch `pipeline.parse_source` for each edit/revert cycle so that
the resolver receives the corresponding FileScope implementation. Warm
both once, then use ABBA BAAB three times. All 48 measured batches matched
the forced graphs and maps. Median CPU fell from 90.2 to 81.0 ms with 20
of 24 paired wins. Elapsed time fell from 94.8 to 86.2 ms. Parsing fell
from 18.0 to 11.0 ms and reference construction from 8.0 to 6.5 ms.
The modified stages consistently improved in this comparison. Whole-worker
Scriban timings remain sensitive to the process and sample order.

The [watch tests](../../tests/core/watch/test_incremental_facts.py) also
switch a receiver between two types with identically named methods and
equal-length type names. Both Python and C# retarget the call at the
same byte offset and restore it on revert.
