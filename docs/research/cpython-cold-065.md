# Cold indexing on CPython with Synapse 0.6.4 and 0.6.5

On the pinned CPython tree, building a fresh index took an average of 301.8 s on 0.6.4 and 259.1 s on 0.6.5 (14.2% less elapsed time). Average peak process RSS moved from 973.4 MiB to 1054.4 MiB (+8.3%). Two observations per version describe this machine and workload.

| Run order | Synapse | Time | Peak RSS | Indexed files | Symbols |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1 | 0.6.4 | 294.800 s | 967.2 MiB | 3,590 | 172,084 |
| 2 | 0.6.5 | 277.761 s | 1049.9 MiB | 3,594 | 172,166 |
| 3 | 0.6.5 | 240.384 s | 1058.9 MiB | 3,594 | 172,166 |
| 4 | 0.6.4 | 308.759 s | 979.5 MiB | 3,590 | 172,084 |

## Scope and method

We used the complete archive for [CPython commit 203e49a](https://github.com/python/cpython/tree/203e49aa3fbde9afa8521208552a27b971873621). The workspace path and source tree were shared across four sequential runs. Each run used a new Python interpreter, an empty Synapse data directory and isolated user configuration. The timed interval covers the call to `index_workspace`, including database creation and reference resolution. It excludes process startup and imports. Peak resident memory is the process-lifetime maximum from macOS `getrusage` and includes imports. The operating system file cache was left intact. The machine was shared with release preparation and normal background activity. The order was reversed for the second pair. Timing improvements were 17.0 s and 68.4 s in the two pairs. Both versions ran on macOS 27.0.1 arm64, CPython 3.14.4, tree-sitter 0.26.1 and tree-sitter-language-pack 1.14.3 using the same offline installed parsers.

The 0.6.4 sources were exported from release commit `001706b`. The 0.6.5 sources were checked byte for byte against the release-candidate wheel built from `4642ce5`, using that distribution’s 0.6.5 metadata. The final v0.6.5 tag at `309b9bc` has the same Git tree as this candidate. The baseline uses writer contract 8, the candidate uses contract 9. The baseline indexed 11 languages and the release indexed 12. The additional language is fish. The release comparison includes both the compiled-query cache and the expanded coverage of the venv package. [Raw runs](cpython-cold-065.csv)

## Index comparison

Both repeats of each version matched row for row for files, symbols and relations (omitting file indexing timestamps). The same normalized 0.6.5 rows also matched an independently built writer-9 index from `9cf64cd`, which includes the venv discovery fix and uses the uncached parser. All common file paths and content hashes matched across releases. All 172,084 previously indexed symbol rows matched including their handles. The 82 added symbols came from these four newly indexed source paths.

- `Lib/venv/__init__.py`
- `Lib/venv/__main__.py`
- `Lib/venv/scripts/common/Activate.ps1`
- `Lib/venv/scripts/common/activate.fish`

The four files contributed 476 relation rows. Across common paths, 806,019 rows were identical. The other 46 existing references were all in `Lib/test/test_venv.py`. Each gained an endpoint defined in one of the newly included files. We paired each site by its source location, enclosing symbol and extraction fields, since resolving its target changes the stored reference ID. Only the ID, target, confidence or resolution fields differed within these pairs.

| Resolution before | Resolution after | Sites |
| --- | --- | ---: |
| ambiguous | exact | 14 |
| unresolved | exact | 7 |
| unresolved | unique-name | 25 |

All four builds reported zero failures. Timing and peak-memory differences describe the release as a whole on this corpus.
