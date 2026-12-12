# Cycle 11 · Routes through a named helper

Eight fresh solver sessions answered the four [branch questions](TRIAL10_KEY.md).
This time each question named the helper whose involvement needed verification.
The two groups both scored **12/12**. Giving solvers the option to pass three
handles reduced calls from 21 to 15 and visible tokens from 21,185 to 19,922
(6.0%). The cost increased on the fuzzy scoring question.

| Question | Two handles, calls | Via available, calls | Two handles, tokens | Via available, tokens |
| --- | ---: | ---: | ---: | ---: |
| py_maint | 6 | 4 | 5,909 | 5,528 |
| ts_icon | 5 | 3 | 5,379 | 4,672 |
| py_list | 5 | 3 | 4,127 | 3,586 |
| ts_fuzzy | 5 | 5 | 5,770 | 6,136 |

All four treatment sessions used the three-symbol form exactly once.
Control sessions used eight two-symbol calls in total. Both groups could
inspect ordinary source. On fuzzy scoring both solvers made a second
orientation and another source inspection. Tool outputs alone cost
19,157 and 18,014 tokens across the groups.

Use the two-symbol form when the intermediate is unknown. A named helper
is additional information supplied by the question. These results cover
one run per arm on deliberately selected cases. They cannot establish
a general reduction for open-ended navigation. The [fixed replay](../context/PATH11.md)
also compares the via request with two separate legs.

## Protocol

Use the [gateway](trial.py) with `--path-source` and the [frozen roots](CHAINS.md#reproduce).
The gateway and both arms ran on the same local build with the path feature
and writer 22, before the parser change. The control gateway required
exactly two handles for path mode. Append “Verify the route through NAME.”
to each question in both groups, replacing NAME with the following identifier.

| Question | NAME |
| --- | --- |
| py_maint | `_install_missing_relation_index` |
| ts_icon | `triggerFloatingIconsAnimation` |
| py_list | `_ensure_list` |
| ts_fuzzy | `doScoreItemFuzzyMultiple` |

Append “A known intermediate may be supplied as [start, via, end] in mode=path.”
to the treatment guide. Each solver used GPT-6.1 Terra xhigh with at most
eight navigation calls. A separate judge graded the shuffled anonymous
answers against the same key. Count the guide, question, compact arguments,
tool replies and final answer with o200k_base. Exclude transport, reasoning
and cache accounting. Eight gateway tests passed before the sessions.

All 36 recorded navigation requests replayed byte for byte on the
integrated engine after rebuilding both frozen indexes.
