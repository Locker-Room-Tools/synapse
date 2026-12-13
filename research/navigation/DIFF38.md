# Cycle 38 · Git review navigation

On the [same twelve reviews](REVIEW37.md), the [offline prototype](change_impact.py)
surfaced **24 of 62** known test–target pairs as direct exact/scoped calls
with the Python resolver from `714d369`. The remaining 38 are unverified
unique-name matches. The review changes alone improve visibility and size.
The resolver accounts for all 17 additional verified pairs.

| Review code | Resolver | Direct | Hints | Longer witnesses | Hidden witnesses | Reply tokens |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `d5abebe` | `d5abebe` | 7 | 39 | 31 | 90 | 11,458 |
| Cycle 38 | `d5abebe` | 7 | 55 | 31 | 90 | 9,262 |
| Cycle 38 | `714d369` | 24 | 38 | 30 | 164 | 9,337 |

All three runs matched 35/35 production change labels with no extras.
Neither direct group returned any of the 84 unrelated CLI controls or
any pair outside the labels. Eleven traversals hit a limit in each run.
The combined reply total fell 18.5%, though the median rose from 725.5
to 768 estimated tokens. Four combined replies exceeded their patches.
The twelve patches totaled 14,008 tokens.

## Why the first replay missed 16 pairs

- The five-hint cap hid seven calls at `8e0e516` and eight at `c0590cf`.
  Sites now share a table of file, resolution, confidence and usage.
  Each site carries caller, line and a zero-based group index. This
  leaves room for 16 direct candidates and 16 separate hints per target.
  Longer candidates fill remaining slots up to five total candidates.
  `direct_omitted` is part of `omitted`. Hints have their own count.
- At `c0590cf`, `tests/core/watch/test_idle.py:106` calls
  `read_watch_status` by name. Line 119 reaches it through
  `workspace_status_payload` and `watch_status_payload`. The traversal
  had visited the test via this longer path, suppressing the name match
  even though the path itself fell below the display cutoff. Only a
  direct verified hit now suppresses a hint. Hints never enter the walk.

## Ranking and coverage

Supported production files come first. Within a file, touched declarations
precede move-only declarations and callables win ties. The 32-file cap and
32-symbol cap are independent. Files beyond the symbol cap still report
omissions or gaps and can contribute co-edited tests. Unmerged paths and
unsupported Git statuses now yield per-file gaps. Review scope remains
the net working copy against a commit, including untracked files.
Git-detected moves retain both paths. A changed declaration name can
still appear as a deletion and an addition.

Among equally short paths, co-edited tests rank first, followed by fewer
scoped edges. Co-edits also rank first within hints. In a separate review
at `c78710e`, two new tests for `ensure_watch_daemon` rose from outside
the first five hints to positions one and two with the original resolver.
Both exercise launcher failures or contention. The prototype alone moved
from 11 direct calls and 18 hints to 11 and 48. With `714d369` it returned
42 and 17, with 8/8 labels and 3,944 tokens against a 5,247-token patch.
The 60-pair holdout uses the same AST spelling scan and has no independent
negative controls. A structural path gives no guarantee of runtime coverage.

## Reproduce

Follow the [cycle 37 setup](REVIEW37.md#reproduce) and set `PYTHONPATH`
to the absolute `src` of the resolver revision. Run from this checkout.

```sh
python -m research.navigation.review_replay /path/to/ponytail /path/to/ohmyzsh
python -m pytest -q research/navigation/test_change_impact.py
```

The [replay](review_replay.py) prints the twelve original rows followed
by the holdout. Each row uses one fresh local index and one prototype
invocation. Counts use compact JSON characters divided by four, rounded
up per reply. Python 3.14.4, Git 2.54.0. No reviewer follow-ups, elapsed
time or project test runs are included. Next audit the additional indirect
paths and measure first-screen usefulness on larger reviews before
considering an agent-facing surface.

## Larger review

A replay of `a1e2318` against `d5abebe` exposed starvation by the first
files in Git order. The first ten non-test files consumed all 32 change
slots. Five later files, including the Python import resolver, supervisor
and worker, returned no declarations. The replay now gives each file a
first slot before assigning seconds within the same tier. Non-test files
still precede tests. Per-file omissions and skipped files remain explicit.

On that patch all 15 non-test source files now show at least one change.
The 32-change limit held, but the newly visible functions brought in
more related tests. Compact output grew from 14,624 to 21,193 characters.
All thirteen earlier review rows, including the holdout, stayed identical.
Next measure a separate budget for indirect test paths on larger patches.

To inspect the current checkout against a local commit, run this from
the development checkout with the relevant grammars installed.

```sh
python -m research.navigation.change_impact /path/to/checkout --base HEAD
```

This offline research command builds a temporary index. It does not
change the MCP interface or run any of the suggested tests.
