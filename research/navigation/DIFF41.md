# Cycle 41 · Later Git changes and multiple declarations

The [offline prototype](change_impact.py) accepts one to eight selectors
against a [compact snapshot](DIFF40.md). Use a quiet checkout and the
same base for both commands. Pick zero-based symbol rows from the reply.

```sh
python -m research.navigation.change_impact . --base HEAD --compact
python -m research.navigation.change_impact . --base HEAD --review "$snapshot" 0 1
python -m research.navigation.change_impact . --base HEAD --review "$snapshot" 1:after:87
```

- A row requests both changed sides and indirect test paths missing
  from that row in the compact reply. Each side lists one-based line
  numbers and complete UTF-8 text including any line terminators.
  Lines belong to the declaration under the existing line matcher.
  They can be discontinuous. A pure line-ending edit stays invisible.
- `ROW:before:LINE` or `ROW:after:LINE` requests only that side from
  that changed line onward. Check `skipped`, `remaining` and `next`
  on each side. Pass `next` as LINE to resume. A stale snapshot,
  unknown row, overlapping sides or a line outside the row's changed
  lines rejects the request. A source `gap` may require a smaller
  batch or a file read, particularly for a single oversized line.
- Each reply stays within 2,400 estimated tokens. Source gets one
  line per side per pass before paths compete for the remaining space
  in request order. Witness indices refer to the shared `sites` table.
  Check `indirect_omitted` and traversal `limits` separately. Null
  means the walk did not run. A single-row `--follow` can recover
  paths left out of the batch and can repeat evidence.
  No MCP changes or persistent review state.

## Paired replay

[Replay](review_replay.py) the same fourteen reviews. Take the first
two eligible production functions or methods by decreasing known
indirect omissions, breaking ties in compact order. Exclude ambiguous
rows and moves. Three reviews have just one eligible row. This favors
path-heavy edits.

Both workflows pay for a compact reply. The baseline uses one cycle 40
`--follow` per selected row, plus a zero-context Git patch once per
file with unseen source. Patches may include unrelated edits. The
candidate uses one batch, resumes omitted source and charges a full
`--follow` for each row with missing paths. Count simulated calls and
estimated output tokens (characters divided by four, rounded up per
reply), excluding request text, verification reads and reasoning.

| Reviews | Rows | Calls | Tokens | Changed lines | Additional paths |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Original twelve](REVIEW37.md) | 21 | 44 → 24 | 20,982 → 17,222 | 211 | 153 |
| Holdout `c78710e` | 2 | 4 → 2 | 5,391 → 4,592 | 7 | 51 |
| Large `a1e2318` vs `d5abebe` | 2 | 5 → 4 | 7,213 → 8,573 | 65 | 97 |
| All | 25 | 53 → 30 | 33,586 → 30,387 | 283 | 301 |

All 283 changed lines fit on the first batch for each review. Check
line numbers against owned changes and compare bytes against base
blobs or disk. The large batch left 60 of 97 additional indirect
paths out. Two paid retries recovered them but raised cost by
1,360 tokens over baseline. Two small reviews grew by 13 and 17
tokens. Total output fell 9.5%. Next test resuming paths without
repeating sites or source.

The first selected row per review reproduces cycle 40's 58 visible
and 62 missing lines. In a separate probe, supplying the first
missing coordinate on each affected side recovered **62/62** in ten
requests costing 1,519 tokens. This assumes known coordinates from
the line matcher. Cycle 40 did not tell the reviewer those coordinates.
Do not add this probe to the batch totals.

The original twelve retained 35/35 labels, 39 direct pairs and
23 separate hints among 62 known pairs with zero hits on 84 controls.
The holdout retained 8/8 labels, 52 direct pairs and seven hints among
60 pairs. The large patch has no independent labels. Path counts
measure additional witnesses relative to each compact row. Neither
runtime coverage nor completeness beyond traversal limits was tested.

## Reproduce

Use the [local histories](REVIEW37.md#reproduce) and `f8b8f3f` resolver.
The replay shares one fresh index per revision between projections.
The CLI still builds a fresh index per request. No latency comparison.
Measured with Python 3.14.4, Git 2.54.0, tree-sitter 0.27.0 and
language pack 1.28.1.

```sh
export PYTHONPATH="$PWD/src"
python -m research.navigation.review_replay /path/to/ponytail /path/to/ohmyzsh
python -m pytest -q research/navigation/test_change_impact.py
```
