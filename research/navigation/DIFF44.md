# Cycle 44 · Git hunk coordinates and omitted declarations

The [offline review](change_impact.py) now matches all 317 selected
Git lines in the [six cycle 43 reviews](DIFF43.md). One extra compact
page recovered the last missing declaration. Opening that page and its
source cost two calls, 561 estimated reply tokens and 74 selector tokens.
Keep the 32-symbol limit and the existing MCP surface.

## Paired results

The [replay](review_accuracy.py) checks name, change category and file
against [pinned labels](review_cases.py). For the six commits it compares
each returned line by declaration, side, line number and content with
zero-context repository Git hunks intersected with Python AST spans.
The original selection gives priority to the same test chains, then
fills up to eight production rows per review.

| Six reviews | Labels | Source rows | Matched / expected lines | Extra lines | Calls | Reply tokens | Selector tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Cycle 43, original selection | 35/37 | 28 | 315/317 | 4 | 14 | 21,485 | 129 |
| Git, original selection | 36/37 | 28 | 317/317 | 0 | 14 | 21,590 | 129 |
| Git, all visible functions and methods | 36/37 | 36 | 408/408 | 0 | 16 | 25,532 | 167 |
| Git, including omitted rows | 37/37 | 37 | 416/416 | 0 | 18 | 26,093 | 241 |

- At `90e1e5b`, matching the two `try` blocks restores the two
  `_idle` headers and eliminates the four extra lines. At `a1e2318`
  against `d5abebe`, `PythonImportBatch._follow` now appears on the
  first page. Reopening every listed `src/` file with omissions reveals
  `ReadProjections.relation_names_containing` for 386 reply tokens.
  Its eight changed lines cost another 175.
- There were no extra in-scope change labels. The six cases cover
  top-level functions and immediate methods under `src/`. They still
  match 19/22 pinned exact or scoped invocation chains. The [three
  misses](DIFF43.md) at `6a561db` persist. No inference about runtime
  behavior or precision on unlabelled paths follows from these checks.

## Mixed working tree

[Labels pinned before replay](review_cases.py) in `e1f662c` use explicit
coordinates from historical blobs. This is one constructed checkout,
not a seventh historical commit. It stages the unchanged crawler move
from `a848f5f` and the edited budget move from `7419b35`, leaves the
deletion of `context/keywords.py` from `7419b35` unstaged, and writes
the `a848f5f` grammar installer as an untracked file. The changed budget
includes a signature edit and a function rename scored as deletion
plus addition. Five unchanged moved functions have no hunks.

| Scope | Labels | Matched / expected lines | Calls | Reply tokens | Selector tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Cycle 43 matcher and compact reply | 13/15 | 74/74 | 3 | 2,268 | 26 |
| Git and compact reply | 13/15 | 74/74 | 3 | 2,290 | 26 |
| Git including omitted rows | 15/15 | 74/74 | 4 | 2,878 | 45 |

Both matchers returned exactly 19 lines for the edited move, 45 for
the deletion and 10 for the untracked addition. The extra page found
`estimate_tokens` and `serialize` as moves. No extra labels or source
lines appeared. For the baseline, run the mixed setup and first-page
scoring with `change_impact.py` from `0da1d5f`, stopping before recovery.

## How to resume

```sh
PYTHONPATH=src python -m research.navigation.review_accuracy
python -m pytest -q research/navigation

python -m research.navigation.change_impact . --base HEAD --compact
python -m research.navigation.change_impact . --base HEAD --page "$cursors" --compact
python -m research.navigation.change_impact . --base HEAD --page "$cursors" --review "$snapshot" 0
```

1. On a quiet checkout, select one or more values of `next_symbols`
   by compact file index. Join the values with commas in `cursors`.
   Use the same checkout and base. Each cursor binds a file and offset
   to the base commit, bounded file list, delta count and indexed hashes.
   This checks consistency, with no authentication guarantee.
2. Start a fresh set of row numbers and decoding tables for the new
   compact page. Its `coverage.skipped` counts prior rows in file order.
   File omissions count remaining declarations. Other files count toward
   `files_omitted`. Use the new snapshot and repeat the same `--page`
   argument for `--review`, `--follow` and any path continuations.
3. Restart on a stale cursor. Only displayed files are resumable. A
   declaration that exceeds a whole page can block later rows in that
   file. A resumed page with files and no fitting rows reports
   `symbol_gap` and stops. File gaps and the 32-file cap still apply.

Git compares verified old and current bytes in a private temporary
directory with `--no-index --diff-algorithm=myers -U0`. It skips equal
bytes and counts all lines on the populated side of additions and
deletions. It disables text conversion, external diff, automatic CRLF
conversion and user attributes for this comparison. Repository filters
can produce different hunks. Git failures leave explicit file gaps.

Measured with Python 3.14.4, Git 2.54.0 and local grammars. Round
characters divided by four up per simulated reply or selector string.
Include snapshots, cursors and page arguments. Exclude invariant CLI
arguments, indexing, verification and reasoning. Each CLI invocation
rebuilds the index. The added subprocess per changed file pair and
temporary I/O need separate latency measurements.

Next test filtered checkouts and edits spanning nested declarations.
Measure recovery for entire omitted files before increasing the file cap.
