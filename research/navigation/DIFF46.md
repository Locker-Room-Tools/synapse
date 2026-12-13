# Cycle 46 · Factory branches and checkout transforms

Keep Git review offline. [Cycle 45](DIFF45.md) and this replay both
recover **19/22 strict invocation paths** on the same six changes. The
literal false argument no longer suggests the wrong method or helper.
The other two factory leads still require inspection. Checking Git
attributes and validating the files again added a median 137 ms per
paired warm review on a busy machine.

## Factory controls

The [optional probe](review_factories.py) binds Python syntax nodes to
parameters without executing the source. It recognizes a direct return
or an if/else pair of returns, including a fall-through return. A bare
parameter or its negation can select a branch given a literal Boolean
argument or default. Unknown guards retain both possibilities.
At `6a561db`, `events=True` cannot determine the data directory. Both
classes remain visible and the two leads through test line 73 remain
unverified. The direct name hint at line 99 is unchanged.

| [Controls](test_change_impact.py) | Cycle 45 | Cycle 46 |
| --- | ---: | ---: |
| Original positive located | 1/1 | 1/1 |
| Original negatives emitting any lead | 1/7 | 0/7 |
| Five wrong branches, two invalid calls and two unpacked calls emitting leads | 9/9 | 0/9 |
| Thirteen rebinding cases emitting leads | 13/13 | 0/13 |
| Correct literal choices listing only the selected class | 0/4 | 4/4 |

Unpacked calls test abstention. Their runtime target is unknown. A
separate test keeps the method and suppresses a rebound helper. A
second changed module with the same import path blocks the suggestion
even if its declarations did not fit on the page. These are authored
controls, with no estimate of precision on unseen code. Dynamic patches,
inheritance, unchanged modules and imports outside the selected changes
remain unresolved. Over-approximating lexical writes can hide valid uses.

## Paired replay

The [pinned labels](review_cases.py), line oracle and cost model are
unchanged. These are simulated calls. Reply and selector estimates
round characters divided by four up per string. The shorter caveat
saves two estimated tokens per factory reply.

| Six reviews | Calls | Reply tokens | Selector tokens |
| --- | ---: | ---: | ---: |
| Original 28 rows, 317/317 lines | 14 | 21,590 | 129 |
| Add one retrospective probe at `6a561db` | 15 | 21,774 | 138 |
| Probe all six initial pages | 20 | 22,259 | 183 |
| Recover all 37/37 declarations and 416/416 lines, no probes | 18 | 26,093 | 241 |

The productive probe cost 184 reply and nine selector tokens. Empty
probes cost 97 and nine. The [mixed checkout](DIFF44.md) still gives
15/15 declarations and 74/74 lines in four calls for 2,878 and 45 tokens.

## Git observations

- On a two-function `text eol=crlf` fixture Git's zero-context hunk
  changes only line 2. Cycle 45 reported both functions. The new
  comparison folds explicit text CRLF only for hunk matching and
  preserves the raw bytes in source. It reports file gaps for
  ambiguous automatic conversion, encoding transforms, ident,
  binary data, custom diff attributes and differing rename attributes.
- A configured clean driver wrote no marker. The [Git helper](review_git.py)
  checks tracked filter attributes before path discovery and rejects
  the checkout if an active filter is found, even on an unrelated
  tracked file. Untracked filters produce a file gap. The fixture
  that edits the file during hunk comparison now rejects the review
  when the final indexed-hash check runs.
- The POSIX runner uses a shared ten-second deadline for Git operations,
  4 MiB stdout per command, 64 MiB total and at most 50,000 tracked
  entries. Rename search uses `-l64`. Git can split edited moves into
  additions and deletions when it skips expensive comparisons. Dirty
  submodule contents are excluded. Discovery errors reject the review.
  A failed blob or hunk command produces a file gap. Truncated command
  output is never parsed.

For timing, check out `6a561db` locally and index once. Alternate the
`change_impact.py` from `6e804b2` and this version against the same
read-only index. Time fresh `Details(python_sources={})`, `impact`
against `HEAD^` and `compact` together. Discard one warm-up pair. All
12 timed pairs agreed on the report apart from cursor state. Median
wall times were 804 and 993 ms. Eleven pairs slowed down. Concurrent
test and indexing jobs make the magnitude noisy. This excludes the
CLI's full reindex and factory response.

Reproduce on a quiet trusted checkout with the local grammars. This
run used Python 3.14.4 and Git 2.54.0.

```sh
PYTHONPATH=src python -m research.navigation.review_accuracy
PYTHONPATH=src python -m pytest -q research/navigation
```

The checks do not provide an atomic checkout or an isolated Git
environment. The final hash pass covers selected current files only.
Paths, deletions, attributes, configuration and unselected callers can
still change during review. The subprocess deadline does not bound
indexing, traversal or Git's internal memory. Before MCP, compare a
batched blob reader, test changed attributes and omitted files during
replay, and measure fail-closed behavior on larger repositories. Keep
the existing two tools.
