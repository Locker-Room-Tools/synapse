# Cycle 9 · Selective path excerpts

Keep the candidate in research. On 64 frozen questions, showing only the
last caller saved **12.2%** of orientation and path tokens. Asking for
the omitted site on every successful route instead raised cost by **9.0%**
against showing both callers up front. A blind comparison should track
whether agents need those extra calls and whether answers remain correct.

## Fixed two-hop routes

The [replay](path9_replay.py) shares the [cycle 7](PATH7.md) endpoint
selection. Each arm uses the same orientation and focused path request.
The [projection](path9.py) keeps the first or last caller window, preserving
all links to a shared window. It retains the full structural route, updates
source indexes, omission counts, payload completeness and the budget
estimate, and preserves rejection reasons. It runs **after** the engine
reads and budgets all excerpts. No engine speedup is implied.

| Corpus | Verified | Both | First | Last | First + recovery | Last + recovery |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Synapse | 28/32 | 27,904 | 24,662 | 24,836 | 30,491 | 30,457 |
| VS Code base | 32/32 | 30,514 | 26,604 | 26,475 | 33,403 | 33,245 |
| Total | 60/64 | 58,418 | 51,266 | 51,311 | 63,894 | 63,702 |

Counts include compact argument JSON and replies in o200k_base, including
four Python misses. Each arm took 128 calls before recovery. Both callers
exposed 1,033 source lines, first 530 and last 503. Each recovery column
adds 60 single-symbol line requests. We checked excerpt text and recovered
call lines against disk. The ordinary line window has radius four, versus
five for path excerpts. Recovery restores site visibility with potentially
different surrounding evidence. Follow-up cost above 7,107 tokens erases
the last-hop saving, about 57% of the measured full recovery cost.

## Where the excerpts land

Five [cycle 8 scenarios](../benchmarks/TRIAL8_KEY.md) reuse fixed routes.
The sixth, `py_owner`, has two routes. These rows overlap the first table.
For each question we counted distinct file and line pairs in the two
callers' cited ranges, including the invocation lines. The key excludes
other helpers and destinations from this comparison. The table shows how
many of these lines each projection exposed. Labels only enter scoring.

| Question | Cited lines | Both | First | Last |
| --- | ---: | ---: | ---: | ---: |
| py_legacy | 22 | 6 | 1 | 5 |
| py_marker | 10 | 10 | 4 | 6 |
| py_owner | 17 | 0 | 0 | 0 |
| ts_rename | 33 | 16 | 9 | 7 |
| ts_top | 12 | 12 | 6 | 6 |
| ts_media | 19 | 10 | 8 | 2 |
| Total overlaps | 113 | 54 | 28 | 26 |
| Total shown | | 97 | 54 | 43 |
| Tokens before recovery | | 6,824 | 6,123 | 6,011 |

Of 43 lines outside the cited ranges in the control, 17 came from
`py_owner`. The route through `_stop_incompatible_writer` at lines 169 and
107 missed the maintenance branch through `_install_missing_relation_index`
at 155 and 137. Selective source alone cannot fix that. First-hop source
covered more cited lines on `ts_media`, while the last hop helped on
`py_legacy`. Uncited lines may still help interpretation. Line overlap
cannot establish answer quality or whether an agent would request more
evidence. Compare the last-hop arm against all-hop in repeated blind
sessions, including questions where a second route matters.

## Reproduce

Use the [frozen roots](../benchmarks/CHAINS.md#reproduce) for Synapse
`b6ee279` and VS Code `3677fc95d0132b38fd8e8b64b8946d4709499eca`.
Rebuild both indexes with the cycle 8 engine `db15689`. The runs used
Python 3.14.4 on Apple M4 with warm local indexes and cached tokenizer.
Repeated runs produced identical JSON on each corpus.

```sh
uv run --offline --frozen --extra dev --with tiktoken==0.14.0 python -m research.context.path9_replay py "$d/py"
uv run --offline --frozen --extra dev --with tiktoken==0.14.0 python -m research.context.path9_replay ts "$d/ts/src/vs/base"
```

For a local blind gateway, call `selective_inspect(**kwargs)` from
`research.context.path9` with the same keyword arguments as the control.
Only `mode="path", focus="source"` receives the last-hop projection.
