# Watch latency after single-file saves on Roslyn

In the pinned Roslyn compiler syntax subtree, saves to the class referenced by 14 other files produced a median of 1.676 s until correct source and relations were observable in Synapse. Saves to the class referenced by one other file took 1.230 s. Every one of the 24 settled index states matched its fresh-build oracle.

| Source class | Distinct other files with a resolved incoming reference | Other files matching any declared name in edited file | Total bytes in those other files | Saves | Median save through verified inspection | p95 save through inspection | Median reconcile sweep |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| LambdaExpressionSyntax | 1 | 4 | 27,357 | 12 | 1.230 s | 1.403 s | 0.472 s |
| ParameterListSyntax | 14 | 14 | 261,880 | 12 | 1.676 s | 2.064 s | 1.410 s |

Synapse 0.6.4 ran its foreground polling watcher with a one-second interval on a temporary copy of the 139-file CSharp/Portable/Syntax subtree from Roslyn commit 3b97f1916f6b909b5534224aea0659ee52e9672b. Each edit renamed a class declaration or restored its original name while keeping all original usages. Both edited files were small (816 and 901 bytes). The intermediate edits model a partially completed editor rename. Six rename/restore pairs per class were interleaved by round and class order. The observer checked the index about every 50 ms.

The timed endpoint included the correct declaration in the bounded inspect source, correct incoming/outgoing totals, and the complete indexed reference rows for both names matching the oracle. The baseline and both renamed states each had an independently built fresh database on the same workspace path. After every transition the file inventory and content hashes, all symbol rows and all relation rows matched the fresh database (time stamps excluded). The initial inventory contained 2,709 symbols and 13,736 relations. Original source was restored and the foreground watcher stopped.

The p95 values use nearest rank and are the largest observations at n=12. Sweep durations were read from actual watcher-status timestamps, separately from wake-up and inspection latency. The two real targets differed in both the number and total byte size of candidate dependents. This single-pair observation does not separate their effects or estimate a universal timing slope. Sampling used controlled save delays; the medians describe this schedule.
