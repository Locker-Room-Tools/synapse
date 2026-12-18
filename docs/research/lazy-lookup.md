---
title: First declaration source before global indexing
---
# First declaration source before global indexing

On the 174-file Synapse snapshot at `b6ee279`, the offline probe returned a first verified source window in **25–95 ms** for six exact names. Building a new global index and fetching the first source window took **3.65 s**. Five of the six successful lookups required content search. The probe also intentionally missed a known declaration when limited to two files and returned one of twelve declarations for a repeated name.

The earlier `origin/research/vscode-lazy-class-lookup` experiment prioritized exact, case-folded filename stems. It found `MainThreadCommands` early, found four of eight `Range` declarations, and missed `DisposableStore`. This [research probe](../../research/lazy_lookup.py) retains the filename priority, then uses a case-sensitive UTF-8 byte match across other source files to select candidates. Synapse's parser must verify an exact declaration name before source can be returned. Comments, call sites, and imports can consume candidate work without producing a match.

For the indexed handoff and results on CPython and VS Code, see [large repositories](large-lookup.md).

## Measured comparisons

These are medians from three fresh Python 3.14.4 processes on macOS arm64 with filesystem caches left intact. Each process searched the names in the order shown, then built a fresh eager index in a temporary data directory. Lookup timing includes full repository discovery, candidate scanning, parsing, and digest-checked source retrieval. Eager timing includes the forced index build, definition lookup, and the first digest-checked source window. Both timings exclude Python startup, JSON serialization, and the parity assertions. The earlier probes warm parser and filesystem caches for the eager build. The queries are selected examples from a single snapshot.

| Exact name | Files scanned | Files parsed | Probe matches | Eager matches | Probe elapsed (ms) | Eager to source (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `Symbol` | 1 | 1 | 1 | 1 | 39.82 | 3649.38 |
| `SymbolIndex` | 39 | 5 | 1 | 1 | 72.45 | 3649.46 |
| `SourceSlice` | 38 | 2 | 1 | 1 | 24.67 | 3649.59 |
| `FileScope` | 43 | 2 | 1 | 1 | 65.73 | 3649.56 |
| `ensure_navigation_ready` | 24 | 1 | 1 | 1 | 30.29 | 3649.37 |
| `__init__` | 51 | 1 | 1 | 12 | 95.01 | 3649.46 |
| `SynapseMissingFixture` | 174 | 0 | 0 | 0 | 52.86 | — |

With `--scan-limit 2`, `SymbolIndex` returned a partial empty result in 14.88 ms with `stop=scan-limit`. That single run's eager index still found the declaration and opened it at 2983.44 ms. The made-up name exhausted the candidate list but retained partial coverage. Across the three default-budget runs, all 18 returned declarations matched the eager index by persisted handle, stable ID, path, lines, and file digest. Their verified source windows also matched.

## Coverage and handoff

The probe scans up to 512 files of up to 256 KiB and parses up to 24 literal hits per name. It returns up to eight exact declarations from the first file with verified source. Each preview is limited to six lines and 1,200 characters. The response exposes the stop reason and counts for discovery, scans, parses, oversized or unavailable files, missing grammars, and omitted matches in the selected file. All responses are partial, including empty responses. Names represented with alternate encodings or escape spellings can bypass the literal filter. Discovery still walks the full eligible tree, so larger repositories may spend substantial time there.

Source is re-read and hashed before the probe returns it. Reopening an entry uses the same digest. The [focused tests](../../research/test_lazy_lookup.py) cover a shifted declaration whose old preview reports `stale`, unavailable source after deletion or parent-directory replacement, a new preview after repeating lookup, and both file and parse limits. The reads require POSIX directory descriptors and no-follow flags. Measurements and tests ran on macOS.

Both incoming and outgoing relations remain `pending` throughout the probe. For a future handoff, the normal readiness path would build the global index with its existing integrity and provenance checks. Once ready, indexed inspection could resolve the same handle for the same declaration and use the persisted digest for source verification. The indexed relation groups would then supply callers, callees, and other references with their normal coverage. If a changed declaration no longer resolves under the original handle, repeat orientation against the ready index. The experiment keeps probe entries in memory, and the eager comparison writes to a throwaway data directory.

## Reproduce

Use the local parsers for the corpus and a clean source snapshot extracted from `git archive b6ee279`. The commands below assume it is in `.ai/corpus`. Run the comparison three times in fresh processes to reproduce the median calculation.

```sh
.venv/bin/python research/lazy_lookup.py .ai/corpus \
  Symbol SymbolIndex SourceSlice FileScope ensure_navigation_ready __init__ SynapseMissingFixture
.venv/bin/python research/lazy_lookup.py .ai/corpus --scan-limit 2 SymbolIndex
.venv/bin/python research/lazy_lookup.py .ai/corpus --probe-only SymbolIndex
.venv/bin/python -m pytest -q research/test_lazy_lookup.py
```
