# Cycle 4 · Python call snippets

Keep the existing line window as the default. A snippet works well when
the question targets an argument or a branch header. A line window can
also show local assignments, adjacent calls and exception handling.
Ambiguity makes automatic snippet-first use expensive in round trips.

## Reproduction

Measured on 2026-12-12 with Python 3.14.4, tree-sitter 0.27.0 and
tree-sitter-language-pack 1.28.1 on engine `b9780e7`. Use the full
Synapse `b6ee279` archive and a disposable data directory
with the Python grammar already installed. From the engine checkout, run

```sh
export SYNAPSE_NO_IGNORE_BOOTSTRAP=1
root=$(mktemp -d)
git archive b6ee279 | tar -x -C "$root"
python -m synapse index "$root"
python -m research.navigation.snippet_replay "$root"
python -m pytest -q tests/core/navigation/test_snippet.py
```

[The replay](snippet_replay.py) shares the [Cycle 3](CYCLE3.md) selection
of exact or scoped Python invocation sites in functions and methods,
including tests. It starts with a caller handle and an absolute line.
The index also knows the column and name. The request supplies neither.
The 2,477 sites include 2,318 distinct handle and line pairs. The counts
weight each site equally. Both arms use a single frozen read session and
the default 9,600-character limit. Counts include the entire serialized
core response. Discovery, request text and transport framing are excluded.

## Census

| Strategy | Requests | Response characters |
| --- | ---: | ---: |
| Window | 2,477 | 1,814,128 |
| Snippet, including rejections | 2,477 | 994,340 |
| Snippet plus window on each rejection | 3,227 | 1,558,271 |

There were 1,727 accepted snippets and 750 ambiguous sites. At 153
accepted sites the exact call text was absent from the corresponding
window. That comparison uses the extracted call as its reference.
It cannot verify parsing accuracy. The last row charges a same-line
window for every rejected request. Such a window exposes source and
leaves the choice among multiple calls to the reader.

## Evidence labels

Ten production questions have literal answers and recovery lines chosen by
hand from the pinned source. A hit requires the literal in the returned
source. A miss costs one line window centered on the known answer line.
This gives both arms an optimistic recovery cost. A real user may need
more requests to find the missing evidence. The questions deliberately
include cases that favor each approach. They measure access to the named
evidence and cannot establish agent accuracy or token savings.

| Source under `src/synapse/` | Evidence | Window requests | Snippet requests |
| --- | --- | ---: | ---: |
| `cli/installer.py:75` | User scope branch | 2 | 1 |
| `cli/main.py:146` | Grammar branch | 1 | 1 |
| `core/watch/debounce.py:49` | Else branch | 1 | 1 |
| `cli/main.py:117` | Portable flag | 2 | 1 |
| `core/index/reads.py:467` | Offset argument | 2 | 1 |
| `core/indexing/parser.py:1230` | Local binding argument | 2 | 1 |
| `cli/doctor.py:100` | Exception handler | 1 | 2 |
| `cli/doctor.py:120` | Scope assignment | 1 | 2 |
| `cli/adapters/instructions.py:260` | Nested call | 1 | 2 |
| `cli/installer.py:345` | Partial marker message | 1 | 1 |

A window exposed 6/10 answers directly and used 14 requests and 10,064
response characters after recovery. Snippets exposed 7/10 directly and
used 13 requests and 8,246 characters after recovery. All answers were
recovered. The label trial and the census are separate comparisons.

## Limits

The runtime requires POSIX file handling to reject symlinks. It uses
the installed Python tree-sitter grammar on at most
128 KiB of verified bytes. Parsing the original bytes keeps UTF-8 byte
positions consistent with the indexed invocation. A call may span more
than nine lines. An oversized header can be omitted, and the complete
call must fit the wire budget. The branch header is syntactic evidence
only. A literal `else:` does not identify a positive condition.

Verification binds the bytes to the current index snapshot. A stable
handle and line reused after a completed reindex can describe a new
call. The next experiment should test a version-bound site selector
with a byte column on unseen projects and include discovery costs.
