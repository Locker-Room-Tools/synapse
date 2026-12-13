# Cycle 40 · Follow one Git review change

Use the [offline command](change_impact.py) from a development checkout
with the relevant grammars installed. Pick a zero-based row from
`symbols` and copy the first reply's `snapshot`. Keep the same checkout
and base. Each invocation builds its own temporary local index.

```sh
python -m research.navigation.change_impact /path/to/checkout --base HEAD --compact
python -m research.navigation.change_impact /path/to/checkout --base HEAD --follow "$snapshot" 0
```

The snapshot binds the resolved commit, displayed report inputs and
indexed content hashes. A stale snapshot or missing row returns
`rejected`. Refresh the compact report before choosing a row again.
An unrelated indexed edit can also invalidate it. Concurrent writers
can still change the checkout during indexing. Use a quiet checkout.
No new MCP surface or persistent review state is involved.

- Read `source.before` and `source.after` against the paths in the
  compact file row. Each supplied side starts at its first changed line
  owned by the declaration and shows up to five consecutive changed
  lines, capped at 3,200 JSON characters. Line numbers start at one.
  Check `omitted` for additional changed lines and `gap` for unavailable
  evidence. The two sides can refer to different hunks.
- Each `indirect` witness lists zero-based indices into `sites`, ordered
  from the test to the selected declaration. Shared call sites appear
  once. The walk uses the same [exact/scoped call graph](DIFF38.md)
  and limits. It skips witnesses shown for this row and can recover
  candidates hidden by both the old display cap and the compact budget.
  Check `indirect_omitted` for remaining known paths and `limits` for
  incomplete traversal. Both are null when no walk ran.
- Each reply stays within 2,400 estimated tokens. Repeating the request
  returns the same projection. It does not page through additional
  changes, paths, direct calls or unverified hints.

## Paired replay

The [replay](review_replay.py) selected one non-test function or method
per review, excluding ambiguous changes and moves. It chose the largest
reported indirect omission count, breaking ties in compact order.
The task was to read a changed excerpt and retrieve omitted indirect
witnesses for that declaration. This favors path-heavy changes.

- The [cycle 39](DIFF39.md) workflow requests the compact reply, a
  zero-context Git patch for that file and, if its walk reports omitted
  paths, the old larger report. The compact replies cost 12,462 tokens
  across all 14 cases, file patches 5,521 and seven larger reports
  15,011. File patches give more source context. The larger report can
  expose witnesses for other declarations.
- The candidate requests the compact reply with the snapshot, then a
  single focused reply. Count all output characters divided by four,
  rounded up per reply. Calls are simulated reviewer requests. They
  exclude validation, request text, agent reasoning and test execution.
- Check every returned excerpt against the base blob or current bytes.
  Verify path lengths, exact/scoped resolution, site indices, omission
  totals and retention of every previously available path for the
  selected declaration. The count of new paths excludes ones already
  visible for that row. It does not measure distinct tests, runtime
  coverage or independent graph accuracy.

## Results

| Sample | Calls | Estimated output tokens | New indirect paths | Changed lines shown / omitted |
| --- | ---: | ---: | ---: | ---: |
| [Twelve reviews](REVIEW37.md) | 29 → 24 | 17,596 → 13,380 | 1 → 102 | 53 / 45 |
| Holdout `c78710e` | 3 → 2 | 7,279 → 3,620 | 5 → 30 | 2 / 3 |
| `a1e2318` vs `d5abebe` | 3 → 2 | 8,119 → 4,302 | 5 → 49 | 3 / 14 |
| All 14 | 35 → 28 | 32,994 → 21,302 | 11 → 181 | 58 / 62 |

The arrows compare the old workflow with the focused one. The last
column counts changed lines on both sides of the selected declaration
in the focused workflow. It left **62 lines** unseen and recovered all
**181 known omitted paths** on the selected rows. Other rows and paths
beyond traversal limits remain open.

The snapshot increased first replies from 12,462 to 12,596 estimated
tokens. The 155 visible declarations, 126 direct calls, 51 hints and
31 indirect paths stayed visible. The twelve original reviews kept
35/35 labels and 39 direct pairs plus 23 hints among 62 known pairs,
with no hits on 84 controls. The holdout kept 8/8 labels and 52 direct
pairs plus seven hints among 60 known pairs. The large patch has no
separate accuracy labels.

An initial follow-up repeated whole call sites. At `07ad4e9` that
returned 29 of 41 known missing paths in 2,391 estimated tokens.
Sharing sites returned all 41 in 1,721 tokens. The combined cost
still rose by 387 tokens for that review. Two smaller reviews,
`09c434a` and `cb64103`, each grew by 33 tokens. Across the sample the
focused workflow cost 35.4% fewer estimated output tokens.

The two fresh-index requests together took 2.28–16.10 seconds per
review under varying concurrent local load. Latency improvements remain
unmeasured. Next test requests for a
specific later hunk and multiple targets, counting retries when an
excerpt lacks a guard or a path falls outside the traversal.

## Reproduce

Use the [local histories](REVIEW37.md#reproduce) with the resolver at
`87df9f0`. One run per revision on Apple silicon, Python 3.14.4, Git
2.54.0, tree-sitter 0.27.0 and language pack 1.28.1. The script makes
disposable local clones. Each full, compact and follow-up command uses
a fresh index. OS caches were not cleared.

```sh
export PYTHONPATH="$PWD/src"
python -m research.navigation.review_replay /path/to/ponytail /path/to/ohmyzsh
python -m pytest -q research/navigation/test_change_impact.py
```
