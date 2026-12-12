# Cycle 3 · Call-site snippets and paths

Both prototypes stay offline. The snippet comparison measures source spans.
The path search measures reachability in a filtered index. Neither measures
agent accuracy, task tokens, execution flow or latency.

## Reproduction

On 2026-12-12 use engine `56e9c72`, the full Synapse `b6ee279` archive
(174 indexed files, 3,779 symbols), Apple M4, macOS 27.0.1 arm64, Python
3.14.4, tree-sitter 0.27.0 and tree-sitter-language-pack 1.28.1. With local
grammars and a disposable data directory, run from the engine checkout.

```sh
export SYNAPSE_NO_IGNORE_BOOTSTRAP=1
root=$(mktemp -d)
git archive b6ee279 | tar -x -C "$root"
python -m synapse index "$root"
python -m research.navigation.snippets "$root" --limit 2477
python -m research.navigation.paths "$root"
python -m pytest -q research/navigation
```

## N1/N2 · Nine-line call-site snippets

[snippets.py](snippets.py) takes every exact or scoped resolved Python
invocation with a function or method caller, known name, line and byte column.
This includes tests. Seed 822 determines replay order. Add `--details` to see
each site, its source spans and every omitted range within the caller.

Both arms start with the same known use. Fixed selects four lines on either
side, clipped to the caller. The candidate locates the call by name and UTF-8
byte position, takes its complete Python AST span, and adds the nearest
enclosing positive `if` or `elif` body header when the union fits. Overlapping
or adjacent spans merge. The header includes the colon. Only this syntactic
condition counts, so an `else` can inherit an outer positive header. A call
longer than nine lines falls back to fixed. Both arms use the same span
labels from the AST.

| Across 2,477 sites | Fixed | AST |
| --- | ---: | ---: |
| Complete calls including arguments | 2,317 | 2,418 |
| Complete headers among 131 eligible sites | 118 | 131 |
| Source characters | 875,287 | 197,094 |
| Compact window JSON characters | 1,233,412 | 547,900 |

No sites were skipped. The candidate gained 101 complete calls and 13
headers with zero losses on these two measures. All 59 oversized calls
remained incomplete. Compact JSON counts include span and omission records
and both completeness labels. They exclude the common site identity and
discovery. Shorter snippets can omit nearby assignments, error handling
and comments. The line cap leaves long lines and parser cost unbounded.
A production trial needs a wire cap and independent question labels,
including follow-up requests for missing evidence.

The replay reads a frozen index and verifies disk bytes against its hash.
A fixture simulates a changed indexed hash after reindexing at a stable
coordinate. The old site hash rejects both states until refreshed. Live
handle lookup and cross-request authentication remain untested.

## N3 · Bounded paths

[paths.py](paths.py) materializes the production graph once, then runs
breadth-first search from all 282 sources with eligible outgoing edges.
Only Python invocations between indexed `src/` declarations with exact
or scoped resolution and an in-caller site qualify. Neutral references,
heuristic links and unknown targets cannot bridge a gap. Each endpoint
retains its first path. The node cap includes the root. The full reference
run allows all 433 vertices. Counts are distinct ordered pairs, excluding
self, grouped by shortest distance.

| Hops / nodes | Direct | Multi-hop | Roots hitting depth | Roots hitting node cap |
| --- | ---: | ---: | ---: | ---: |
| Full filtered graph | 660 | 819 | 0 | 0 |
| 3 / 16 | 655 | 488 | 24 | 12 |
| 4 / 32 | 660 | 662 | 7 | 7 |
| 5 / 64 | 660 | 759 | 5 | 0 |

Flags count roots that encountered an unseen endpoint beyond a limit.
Flags may overlap. Four roots had a back edge to an ancestor in every
run. The search skips revisits and does not enumerate all cycles.
For example, the 4 / 32 run returned this chain of invocation sites under
`src/synapse/core/`.

| Hop | Site | Resolution | Confidence |
| --- | --- | --- | --- |
| `_reindex_file` → `index_source_file` | `watch/worker.py:170` | scoped | medium |
| `index_source_file` → `upsert_file` | `indexing/pipeline.py:77` | exact | high |
| `upsert_file` → `transaction` | `index/symbol_index.py:74` | exact | high |
| `transaction` → `_connect` | `index/symbol_index.py:45` | exact | high |

The 5 / 64 search recovered every pair within five hops here. Sixty longer
pairs remained out of reach. Missing paths cannot establish absence outside
the retained graph. Next, bound adjacency reads and fan-out on a larger
corpus and test labeled endpoints before considering a runtime API.
