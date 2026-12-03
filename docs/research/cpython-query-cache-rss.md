# CPython peak and retained memory with compiled query reuse

Both arms ran Synapse 0.6.5 (writer 9) on the same 3,594 files. The only intervention was bypassing the process-local LRU by calling its original query constructor. Average peak RSS was 902.6 MiB with reuse disabled and 805.5 MiB with reuse enabled, a signed change of -97.1 MiB. The two paired changes were -16.1 and -178.1 MiB.

| Order | Reuse | Build (s) | Initial RSS | Peak RSS | On return | After GC | After cache clear and GC |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | Off | 312.6 | 31.5 | 835.2 | 792.7 | 686.6 | 672.7 |
| 2 | On | 437.7 | 31.5 | 819.1 | 777.2 | 813.9 | 813.9 |
| 3 | On | 373.7 | 31.5 | 791.8 | 792.4 | 823.3 | 823.4 |
| 4 | Off | 306.1 | 31.5 | 970.0 | 790.6 | 818.2 | 818.2 |

Memory columns are MiB. Average post-GC RSS was 752.4 MiB off and 818.6 MiB on. Each enabled run retained 24 compiled query entries and recorded 7,164 hits and 24 misses. The last column measures resident pages after dropping cache entries and running GC again. Native allocators may retain freed pages. This snapshot covers the period just after building an index in a live process.

Mean build duration was 309.4 s off and 405.7 s on. The normalized file, symbol and relation tables matched across all four runs. Each run indexed 172,166 symbols with zero failed files. [Raw measurements](cpython-query-cache-rss.csv)

## Method and limits

The fixed corpus was the [CPython commit used in the release comparison](https://github.com/python/cpython/tree/203e49aa3fbde9afa8521208552a27b971873621). The Synapse 0.6.5 runtime, Python 3.14.4, tree-sitter 0.26.1, installed grammars and language pack were reused from the [release benchmark](cpython-cold-065.md). Each run used a fresh interpreter and an empty index. Off, on, on, off ordering reversed the second comparison. We left the OS file cache intact on the shared macOS arm64 host. Build time spans index_workspace. Peak RSS was sampled with getrusage(RUSAGE_SELF) immediately when indexing returned, before the post-build probes and explicit GC. The subsequent current RSS snapshots used macOS proc_pidinfo(PROC_PIDTASKINFO); they can exceed the earlier peak. The four builds used identical source paths and configuration. Database parity compared ordered file identities and hashes, plus all symbol and relation rows, omitting file timestamps.

The previous 81 MiB figure compared two whole releases. This experiment isolates cache policy within one release, with two repetitions per arm. The measurements do not establish memory growth over a long-running watcher session.

## Environment check

A preliminary run in the current global environment used tree-sitter 0.27.0 and produced 172,168 symbols on the same paths and content hashes. We excluded it from the memory comparison. A separate replay of Modules/socketmodule.c that changed only the tree-sitter package reproduced the two additional symbols: a real sock_finalize definition and a spurious function named if inside sock_repr. This difference is independent of the cache toggle in the four reported runs.
