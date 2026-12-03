# Roslyn watch latency at matched dependent-source volume

This follow-up compares two preselected pairs of edits in the Roslyn C# compiler syntax subtree. The classes within each pair differ in the number of files selected by incremental reference reconciliation, with closely matched combined byte sizes.

| Pair | Edited class | Edited bytes | Direct external class referrers | External files selected by all declared names | Bytes in those files | Median save to correct inspection | p95 save to inspection | Median reconcile sweep |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | IndexerDeclarationSyntax | 1,775 | 3 | 7 | 302,125 | 1.578 s | 1.889 s | 0.931 s |
| 1 | ContinueStatementSyntax | 1,649 | 1 | 56 | 307,449 | 5.046 s | 5.254 s | 4.344 s |
| 2 | MethodDeclarationSyntax | 1,698 | 4 | 8 | 338,970 | 1.652 s | 1.939 s | 1.026 s |
| 2 | ExpressionStatementSyntax | 1,499 | 1 | 58 | 346,111 | 5.197 s | 5.707 s | 4.506 s |

## Within-round differences

Both classes in each pair received the same save-delay schedule. The rows below subtract the lower-count class from the higher-count class within the same round and edit direction. Each row represents 16 matched differences.

| Pair | Median save-to-inspection difference (range) | Median sweep difference (range) | Longer high-count sweeps |
| --- | ---: | ---: | ---: |
| 1 | +3.410 s (+3.357 to +3.973) | +3.405 s (+3.344 to +3.934) | 16/16 |
| 2 | +3.469 s (+3.424 to +4.037) | +3.487 s (+3.432 to +4.111) | 16/16 |

## Method and coverage

Synapse 0.6.4 ran on macOS 27.0.1 arm64. The workspace contained the 139 indexed C# files under Roslyn src/Compilers/CSharp/Portable/Syntax at commit 3b97f1916f6b909b5534224aea0659ee52e9672b. Each input blob matched the public Git tree. The baseline had 2,709 symbols and 13,736 relations.

Before collecting timings, we enumerated 61 root-level files with a filename-matched partial class, one replaceable declaration and at least one resolved external class reference. For each file we looked up every referring file by the simple and qualified names of all declarations in the edited file, using the same name lookup as incremental reconciliation. We excluded the edited file from dependent counts and volume. We allowed candidate-byte ratios up to 1.10 and edited-file byte ratios up to 1.25. We selected the two disjoint pairs with the largest candidate-count ratios, breaking ties by closer volume, closer edited size and lexical class names.

The higher-count class in each pair has just one direct external class referrer. Other declarations in its file bring additional paths into reconciliation. Candidate bytes differ by 1.8% and 2.1%, and edited bytes by factors of 1.08 and 1.13. Candidate files had 4,013 versus 4,215 stored reference rows in pair 1 and 4,550 versus 4,772 in pair 2. The corresponding symbol counts were 490 versus 786 and 518 versus 840. Each pair shares SyntaxFactory.cs, which contributes 154,507 bytes.

Each of eight rounds renamed and restored each class once with references left in place. A balanced four-class ordering ran twice. Edits followed matched delays of 50, 250, 450 or 650 ms with a one-second foreground polling interval. We observed the index approximately every 50 ms. End-to-end timing stopped when inspect showed the expected declaration and incoming/outgoing totals, and indexed reference rows for both names matched a fresh build. Sweep times came from watcher timestamps. For each save, we compared file paths and content hashes, all symbol rows and all relation rows against independently built databases for the baseline and four renamed states. Timestamps and SQLite bookkeeping were excluded. All 64 checks passed. Original sources were restored and the watcher stopped. The nearest-rank p95 is the maximum of 16 observations per class.

These natural pairs separate most of the byte-volume difference seen in the earlier pilot. Syntax structure, number of symbols, reference workload and path composition still vary together with candidate count. Repeated saves on the same four files measure timing variation on this machine; they do not supply independent project-level replication.

The [64 individual measurements](roslyn-watch-matched-volume.csv) include the save delay, time through verified inspection, time until the sweep began, sweep duration, and parity with a fresh build. The [original pilot](roslyn-watch-latency.md) used two classes with very different candidate byte volumes.
