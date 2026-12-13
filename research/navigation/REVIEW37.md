# Cycle 37 · Git review replay

The [offline prototype](change_impact.py) found all 35 hand-labeled Python
function and method changes across 12 first-parent patches. Its visible
one-hop exact/scoped results covered **7 of 62** known test–target pairs.
A further 39 appeared only as unique-name hints. Keep those hints separate.

| Local history | Reviews | Labels matched | Known pairs | One hop | Hints | Longer paths | Reply tokens | Patch tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Synapse | 6 | 15/15 | 48 | 5 | 27 | 21 | 7,349 | 8,161 |
| DietrichGebert/ponytail | 4 | 6/6 | 0 | 0 | 0 | 0 | 884 | 2,522 |
| ohmyzsh/ohmyzsh | 2 | 14/14 | 14 | 2 | 12 | 0 | 2,382 | 3,325 |
| Total | 12 | 35/35 | 62 | 7 | 39 | 21 | 10,615 | 14,008 |

With the Python import changes in `c6f4654`, label and direct-pair scores
held steady. Visible longer paths rose from 21 to 31 and estimated reply
tokens rose to 11,458. All ten additional paths came from `07ad4e9`.
Five tests reached `try_branch_switch` through `reconcile_branch_change`.
Five reached `touch_cache_file` through `ensure_navigation_ready` and
`record_workspace_use`. Each of the latter tests appeared under two
targets, so counting witnesses overstates the number of distinct tests.

## What counts

- The [replay](review_replay.py) pins a convenience sample of small edits,
  additions and a deletion. Compare qualified names and change labels in
  non-test Python files against manual patch readings. There were 18 additions,
  14 body edits, two signature edits and one deletion, with no extra labels.
  This excludes imports, line accuracy, moves and non-Python changes.
- Independently scan top-level synchronous `test_*` functions in Python files
  under `tests/` with the standard library AST. Count one pair per test path,
  test name and target leaf called anywhere inside the test, including nested
  helpers. Check imports and receivers manually. At `92edf38`, 84 tests call
  the unrelated CLI `main` instead of the watch entrypoint. Neither group
  returned any of these controls or any other direct pair outside the labels.
  Aliased spellings, fixtures and dynamic calls can escape this sample.
  Ponytail's JS tests and inline `selftest` are outside the denominator.
- A call is evidence of a structural relationship. Whether it executes or
  asserts the changed behavior remains open. The 21 longer witnesses were
  counted separately and excluded from direct precision and recall. At
  `683ce0b`, four newly added tests reach `_build_selected` through
  `_inspect → inspect_symbols → _inspect_in_session`, beyond three hops.
- Eleven traversals hit a limit. The five-per-group display cap hid 53
  candidates and 16 hints. At `e7a67d2` the change cap also omitted 18
  test-file symbols and one workflow file. The independent scan still found
  all 14 test pairs. Next compare ranking co-edited tests first on held-out
  reviews and audit indirect paths before relying on them for test selection.

## Reproduce

Run from the Synapse checkout with the development environment, installed
Python and JavaScript grammars and local Git histories containing the listed
commits. Set `PYTHONPATH` to the absolute `src` directory of the Synapse
revision under test. The script makes disposable local clones and invokes the prototype
once per commit, with a fresh index. It does not execute the projects' tests.

```sh
python -m research.navigation.review_replay /path/to/ponytail /path/to/ohmyzsh
```

Baseline `b7c100c`, Python 3.14.4, Git 2.54.0. Estimate each compact reply
and each ordinary Git patch at four characters per token, rounded up.
Median reply was 725.5 estimated tokens against 991.5 for the patch. Five
replies exceeded their patch. A patch alone lacks test paths, and impact
output lacks patch text. These are output sizes for one invocation each.
They exclude indexing, reviewer follow-ups and total task cost.
