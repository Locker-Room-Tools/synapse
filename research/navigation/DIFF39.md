# Cycle 39 · A bounded Git review

Use the [offline command](change_impact.py) from a development checkout
with the relevant grammars installed. It indexes a local checkout in a
temporary store. The comparison covers the net working copy against one
commit, including untracked files. It does not execute suggested tests.

```sh
python -m research.navigation.change_impact /path/to/checkout --base HEAD --compact
```

Omit `--compact` for the [cycle 38 report](DIFF38.md) with its existing
search and display limits. Both forms use the same search. There is no
MCP change.

## What fits

The compact JSON is capped at 2,400 estimated tokens (9,600 characters,
excluding the terminal newline). Read the field names in `coverage`.
Indices are zero-based. A file has a path or a pair of old and new paths
with null for the missing side. File rows retain gaps, unmapped line counts
and omitted symbol counts. Check `files_omitted` for entire missing rows.

Symbols retain current handles when available. They get one slot per file
before seconds within each tier, production first. Each searched symbol
has a walk row with limits and separate counts of known omitted direct
calls, unverified hints and longer paths. Unsearched symbols and truncated
traversals can hide additional tests.

The projection tries direct exact/scoped calls first, then unverified
unique-name hints, then indirect exact/scoped paths. Each tier rotates
across targets. A witness runs from a test to the changed symbol. Its
sites refer to groups with file, resolution, confidence and usage.
Test handles are left out. A path and its new groups must fit together.
Longer paths can add at most 300 estimated tokens within the overall cap.

## Results

| Sample | Patch tokens | Prior reply | Compact reply | Longer paths before → after |
| --- | ---: | ---: | ---: | ---: |
| [Twelve reviews](REVIEW37.md) | 14,008 | 9,337 | 7,675 | 30 → 29 |
| Holdout `c78710e` | 5,247 | 3,944 | 2,364 | 17 → 0 |
| `a1e2318` against `d5abebe` | 17,958 | 5,299 | 2,397 | 36 → 3 |

- The twelve reviews retained 35/35 labels, 24/62 direct pairs and
  38 separate hints. No extra labels or direct pairs appeared. Neither
  group hit the 84 unrelated controls. Median reply fell from 768 to
  651 estimated tokens. Three small replies grew due to field metadata.
- The holdout retained 8/8 labels and 42 direct pairs plus 17 hints
  among 60 known pairs. A reviewer needing longer paths here must request
  the larger report. The spelling-based labels have the same limits as
  [before](DIFF38.md).
- On the large patch, 9,585 characters preserved all 28 file rows,
  including eight gaps, and all 32 displayed declarations covering 15/15
  production source files. All 26 visible direct calls and 14 hints fit.
  The walk counts record two hidden direct calls and 209 hidden longer
  paths, including earlier caps. This case measures retention only.
  It has no independent accuracy labels.

## Reproduce

Use the cycle 39 research scripts and the `6304047` resolver on Python
3.14.4 and Git 2.54.0. Supply local histories as in [cycle 37](REVIEW37.md).
The [replay](review_replay.py) compares each projection against its own
fresh-index reply. It checks symbol rows, ordered sites, omitted counts
and traversal limits. The `*_all` columns count projected witnesses across
all symbols, including test-file helpers outside the label set.

```sh
export PYTHONPATH=/absolute/path/to/resolver/src
python -m research.navigation.review_replay /path/to/ponytail /path/to/ohmyzsh
python -m pytest -q research/navigation/test_change_impact.py
```

One run per review took 0.56–4.87 seconds per full offline invocation,
including startup and indexing. Projecting each saved reply took
0.11–5.98 ms separately. Output costs use four characters per estimated
token, rounded up per reply. These timings do not include reviewer
follow-ups or project test runs. Next measure total cost for reviews
that require a specific indirect path or source excerpt after the first
reply. Structural witnesses alone cannot establish runtime coverage.

## Integrated replay

With [writer 30](GRAPH39.md), the same twelve reviews matched all
35 labels with zero extras and no hits on 84 controls. The compact
projection preserved 39 direct pairs and 23 hints among the 62 known
pairs, and 29 of 30 longer paths. Estimated tokens fell from 9,510 to
7,695 (19.1%). The median fell from 768 to 651.

The holdout went from 4,065 to 2,382 tokens, with 8/8 labels, 52 direct
pairs, seven hints and no longer paths shown. On the large patch the
report went from 5,369 to 2,385 tokens with 32 declarations, 31 direct
witnesses, nine hints and two longer paths. The original measurements
above isolate the projection change from the resolver change.
