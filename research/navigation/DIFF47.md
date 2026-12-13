# Cycle 47 · Checkout consistency and whole-file recovery

The [offline review](change_impact.py) now resumes files that did not
fit. It repeats checkout discovery before returning results and checks
the bytes behind test witnesses. Batching old blobs reduced Git commands
from 105 to 48 on 32 edited modules. Four historical files still cost
20 commands and ran slightly slower. Keep review offline.

## Accuracy and reply cost

The [six pinned reviews](review_cases.py) still recover **19/22 strict
paths**. The two factory leads and the direct name hint at `6a561db`
remain unverified. The printed [replay](review_accuracy.py) summaries
matched the integrated `c505d1f` baseline exactly, including the mixed
checkout. This baseline already costs one fewer call than the
[cycle 46 branch](DIFF46.md). The cost difference predates batching.

| Scope | Lines matched | Calls | Reply tokens | Selector tokens |
| --- | ---: | ---: | ---: | ---: |
| Six reviews, original 28 rows | 317/317 | 13 | 20,528 | 107 |
| Six reviews, all 37/37 declarations | 416/416 | 17 | 25,031 | 219 |
| Mixed checkout, all 15/15 declarations | 74/74 | 4 | 2,878 | 45 |

The same simulated costs round characters divided by four up per
reply or selector string. An optional factory probe at the known
miss adds one call, 184 reply tokens and nine selector tokens.

## Recovering skipped files

In the [35-file control](test_change_impact.py), the first 32 untracked
modules have one function each. Of the last three, two have one each
and the last has 34. Recovering all 68 declaration labels takes three
compact replies, with 1,114, 903 and 297 estimated tokens. Each
continuation adds ten selector tokens. This control measures labels
only. Opening source costs extra.

1. Pass the single `next_files` value to `--page` to read the next
   contiguous file range. A page is limited to 32 files and 32 symbol
   rows. The compact wire budget can shorten either list. A file row
   too large for a whole reply sets `file_gap` and advances past it.
2. Recover remaining declarations separately with comma-separated
   `next_symbols` cursors. Use each reply's own file and symbol tables.
   Repeat the same `--page` argument when opening its source or paths.
   `coverage.files_omitted` counts all files outside the reply, including
   previously shown files. `files_skipped` counts prior files on a
   resumed file range. A symbol-only page has no file continuation.
3. Restart on a stale cursor. State includes the resolved base, a
   digest of Git's staged listing, all ordered deltas, relevant Git
   attributes, automatic line conversion, file metadata for both
   names of each delta and the index's content hashes. The digest
   checks consistency only. Even touching a file can invalidate it.

## Consistency controls

Five edits injected during hunk comparison were rejected. They added
an untracked path, restored a deletion, changed an omitted file's
attributes, rewrote an omitted file or staged its existing bytes.
A same-length edit to a file outside the first page invalidated its
continuation without reindexing. A stale test outside the page also
rejected review when the graph still offered its old call.

Discovery is limited to 1,024 deltas. A larger checkout change rejects
the request before serving any pages. Up to 128 distinct witness files
are checked against indexed hashes, including paths retained for later
replies. The existing 512 KiB file limit, 4 MiB Git stdout cap per
command, 64 MiB total and shared ten-second Git deadline still apply.
The [reader](review_git.py) checks sizes first, then packs whole blobs
in bounded batches. Tests exercise split batches, duplicate content,
empty blobs, newline paths, malformed framing, overflow and simulated
non-POSIX rejection.

## Warm wall time

| Checkout | Pairs | Git commands before → after | Median ms before → after | Median paired change | Faster pairs |
| --- | ---: | ---: | ---: | ---: | ---: |
| `6a561db` against its first parent | 8 | 21 → 20 | 705 → 763 | +86 ms | 2/8 |
| 32 one-line modules | 6 | 105 → 48 | 2,211 → 1,158 | −1,122 ms | 5/6 |

For the second row, commit `mod00.py` through `mod31.py` with
`def f00(): return 1` and corresponding names. Change every return
to 2 without staging. For both rows, index once and alternate the
two versions of `change_impact.py` and `review_git.py` against the
same read-only index. Discard one warm-up pair. Count subprocesses
and time fresh `Details(python_sources={})`, `impact` and `compact`
together. All non-cursor report fields agreed. Concurrent work made
wall times noisy. The slowest new 32-file run took 4.63 s. The CLI
still reindexes each invocation.

Run on a trusted quiet checkout with local grammars. This replay used
Python 3.14.4 and Git 2.54.0 on macOS.

```sh
PYTHONPATH=src python -m research.navigation.review_accuracy
PYTHONPATH=src python -m pytest -q research/navigation
PYTHONPATH=src python -m research.navigation.change_impact . --base HEAD --compact
PYTHONPATH=src python -m research.navigation.change_impact . --base HEAD --compact --page "$next_files"
```

The two observations cannot guarantee an atomic snapshot. A change
that is reverted between probes or lands after the final check can
escape detection. Omitted file bodies rely on metadata until selected
or cited. Rechecking cited files does not establish that all import
dependencies or unvisited callers are current. The runner still
requires POSIX and trusts the Git environment. Next measure one
bounded hunk batch across files and test consistency under sustained
edits before considering an MCP request.
