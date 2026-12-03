# Where Roslyn watch reconciliation spends its time

On the same four [matched-volume Roslyn edits](roslyn-watch-matched-volume.md), we timed the production watcher's synchronous reconciliation function. Three arms used the same installed Synapse 0.6.4 code: plain execution, timers around selected functions, and a process-local cache for compiled tree-sitter queries. These measurements start after saving and end when reconciliation returns. They exclude the polling wait and verification.

## Time by stage

Medians in seconds across three renames and three restores per class. Stage durations are exclusive: the parser column excludes query compilation. Independent medians need not sum to the median total. “Write refs” measures preparing rows and issuing reference replacements; additional SQLite reads, writes and transaction commit are included in other stages or the remainder.

| Edited class | Compilations per sweep | Compile queries | Other parsing and extraction | Resolve references and build facts | Write refs | Refresh repository map | Remainder | Profiled total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| IndexerDeclarationSyntax | 16 | 0.564 | 0.093 | 0.051 | 0.177 | 0.011 | 0.039 | 0.948 |
| ContinueStatementSyntax | 114 | 3.987 | 0.110 | 0.055 | 0.290 | 0.011 | 0.045 | 4.522 |
| MethodDeclarationSyntax | 18 | 0.616 | 0.101 | 0.051 | 0.192 | 0.010 | 0.038 | 1.012 |
| ExpressionStatementSyntax | 118 | 4.098 | 0.116 | 0.057 | 0.294 | 0.012 | 0.042 | 4.610 |

## Paired cache experiment

The cache arm wrapped only the query constructor with a bounded 32-entry LRU keyed by the tree-sitter language and query text. It reused compiled queries across files and sweeps in this single process. Across the 24 cached sweeps there were two cache misses and 1,594 hits. Each extraction still created its own cursor and ran its predicates on the current source tree. No parsed trees, symbols, references or SQLite results were cached.

| Edited class | Plain median | Cached median | Median paired saving | Lower cached time |
| --- | ---: | ---: | ---: | ---: |
| IndexerDeclarationSyntax | 0.949 s | 0.370 s | 0.559 s | 6/6 |
| ContinueStatementSyntax | 4.458 s | 0.473 s | 3.986 s | 6/6 |
| MethodDeclarationSyntax | 1.038 s | 0.407 s | 0.635 s | 6/6 |
| ExpressionStatementSyntax | 4.627 s | 0.490 s | 4.125 s | 6/6 |

## Method and interpretation

The isolated workspace held the pinned 139-file Roslyn syntax subtree at `3b97f1916f6b909b5534224aea0659ee52e9672b`. We replayed the same class-token edits on Synapse commit `37aa24a` with C# extraction. A single process rotated the class and arm order over three rounds. Each visit ran a rename immediately followed by its restore. Order was not fully counterbalanced by class. Cache timing includes the first cold query pair and subsequent warm uses; it is not an independent cold-start benchmark.

After every one of the 72 sweeps, we compared file identity and content hashes, all symbol and relation rows, the expected source in the edited handle’s inspection, incoming and outgoing totals and reference rows for both names with independently built indexes for the five possible states. All matched. Timestamps and SQLite bookkeeping were excluded. [Individual sweep measurements](roslyn-watch-stages.csv)

The measured cost and the isolated cache experiment support optimizing compiled-query reuse before changing invalidation or SQLite writes. The observed speedups apply to these sequential C# edits. Before shipping, verify language isolation, independent cursors across concurrent extractions, and preservation of the process-local packaged query snapshot during upgrades.
