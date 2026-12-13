# Cycle 43 · Independent Git review labels and lost tables

The [offline review](change_impact.py) found 35 of 37 labelled Python
changes and 19 of 22 selected test call chains. After simulated loss of
the decoding tables, page-local tables saved 4,996 estimated reply
tokens (17.0%) and four calls over restarting. Keep shared tables while
they are available. No change to MCP.

## What a reviewer could verify

The [labels](review_cases.py) were committed at `0b9a380` before running
the prototype on this set. Five new first-parent reviews and one
previously measured larger patch come from the Synapse history.
Read the production Git hunks to label additions, body edits and
signature changes of top-level functions and immediate methods under
`src/`. Pin specific test paths by the file and line of every call,
including intermediate calls. Each pinned path ends at a changed
declaration. A repeated call from a test counts once at the selected site.

| Patch | Review focus | Labels | Selected rows | Git lines matched / expected | Test chains |
| --- | --- | ---: | ---: | ---: | ---: |
| `a724be6` | Rust field filter in the Python parser | 1/1 | 1 | 6/6 | — |
| `6a561db` | Native wake filtering and file removal | 3/3 | 3 | 46/46 | 1/4 |
| `90e1e5b` | Idle marker and navigation wake | 6/6 | 6 | 62/64 | 5/5 |
| `8150322` | Concurrent readers and the small workspace check | 5/5 | 5 | 56/56 | 5/5 |
| `1f48e20` | Shared event setting | 5/5 | 5 | 11/11 | 2/2 |
| `a1e2318` vs `d5abebe` | Indexing, crawling and sweep delay | 15/17 | 8 | 134/134 | 6/6 |
| Total | | 35/37 | 28 | 315/317 | 19/22 |

- The compact replies had no extra labels within scope. The 32-symbol
  cap on the large review left out `PythonImportBatch._follow` and
  `ReadProjections.relation_names_containing`. Research files also
  compete for the available rows. Counts exclude classes, nested
  helpers, imports, tests and non-Python files.
- The [replay](review_accuracy.py) selects labelled chain targets first,
  then fills up to eight production rows in compact order. It intersects
  zero-context Git Myers hunks with standard-library AST declaration
  spans on each side. Of 319 returned lines, 315 matched by declaration,
  side, line number and content. At `90e1e5b`, Git pairs the old
  `try` and `except` with those in the new `_last_use`. The prototype's
  `SequenceMatcher` pairs the identical `_idle` headers instead. This
  loses two header locations and adds four other locations relative
  to Git. The [cycle 42](DIFF42.md) check used the prototype's own
  line selection and could not detect this difference.
- Only exact or scoped invocation paths count. At `6a561db`, the call
  to `_needs_sweep` at `tests/core/watch/test_watch_backend.py:99`
  appeared only as a unique-name hint. Neither the factory-created
  receiver's `wake.wait` at line 73 nor its path via
  `src/synapse/core/watch/backend.py:124` matched. The labels sample
  positive structural relationships. Precision on other witnesses,
  runtime behavior and coverage of unrelated projects remain unknown.

## Table loss

Assume the reviewer retains the snapshot, row identities, cursor if
present and findings already read, but loses the shared site and group
tables. Simulate this immediately after every compact reply. Restart
cost adds one repeat of each compact reply to the ordinary run. The
alternative sends `--local-tables` once with the next batch. Each path
page then carries all its own sites and groups, numbered from zero.
Discard both tables between pages. No consumed paths or earlier source
are replayed. Full loss of the snapshot or row mapping still requires
a restart.

| Six reviews | Calls | Estimated reply tokens | Selector tokens |
| --- | ---: | ---: | ---: |
| Shared tables retained | 14 | 21,485 | 129 |
| Tables lost, repeat compact | 20 | 29,472 | 147 |
| Tables lost, local tables | 16 | 24,476 | 191 |

Both decoding strategies returned the same 319 lines and ordered test
site locations, including 450 additional paths. Two reviews needed an
extra page with local tables. In a separate late-loss trial on the
large review, switching at the first path cursor kept the same four
calls and raised reply tokens from 7,566 to 7,943. Tests also cover
switching after a shared page, a stale snapshot and altered cursor mode.

Estimate tokens by rounding characters divided by four up per reply
or request. Count `--compact`, `--review`, the snapshot, selectors,
cursors and recovery flag. Exclude invariant CLI arguments, indexing,
verification and reasoning. These are simulated calls on a fixed
snapshot. The CLI rebuilds each time. No latency claims.

## Reproduce

Run in this repository with Python 3.14.4, Git 2.54.0 and local grammars.
The replay uses a disposable local clone and one fresh index per revision.

```sh
PYTHONPATH=src python -m research.navigation.review_accuracy
python -m pytest -q research/navigation
```

In an existing [review](DIFF42.md), pass either the selected rows or a
valid pending cursor. A returned `local:` cursor retains the recovery
mode. Use the same quiet checkout and base throughout.

```sh
python -m research.navigation.change_impact . --base HEAD --local-tables --review "$snapshot" 0 1
python -m research.navigation.change_impact . --base HEAD --review "$snapshot" "$next_paths"
```

Next compare Git hunk coordinates with the current matcher on moves,
deletions and untracked files. Measure the cost of revisiting omitted
declarations before raising the symbol cap.
