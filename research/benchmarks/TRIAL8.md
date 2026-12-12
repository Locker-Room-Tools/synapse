# Cycle 8 · Caller excerpts on six new questions

Both arms earned **18/18**. Providing caller excerpts on plain path requests
saved four calls (15.4%) and cost 2,521 additional visible tokens (7.4%).
Only one question used fewer tokens. Keep `focus="source"` optional.

| Question | Plain calls | With excerpts | Plain tokens | With excerpts |
| --- | ---: | ---: | ---: | ---: |
| py_legacy | 4 | 5 | 8,158 | 10,228 |
| py_marker | 4 | 4 | 5,286 | 5,471 |
| py_owner | 8 | 4 | 7,386 | 6,423 |
| ts_rename | 3 | 3 | 4,574 | 4,858 |
| ts_top | 3 | 3 | 4,372 | 4,668 |
| ts_media | 4 | 3 | 4,363 | 5,012 |
| Total | 26 | 22 | 34,139 | 36,660 |

The entire net call saving equals the difference on `py_owner`. A valid
shortest path went through `_stop_incompatible_writer`, while the question
depends on `_install_missing_relation_index`. The two answers both found
the requested scenario. A useful next test would ask for source only at
selected hops and check whether it helps identify this kind of divergence.

## Protocol

We reused the [cycle 7 gateway](TRIAL7.md) with two identical builds
(`53ce918`). Only the excerpt arm used `--path-source`. This isolates the
option from graph changes and does not measure whether an agent discovers
it. The [questions](trial.py) cover Python in Synapse `b6ee279` and
TypeScript in VS Code base on the [frozen corpora](CHAINS.md#reproduce).
Some routes overlap earlier deterministic replays. The questions were new
to live sessions.

Twelve independent GPT-6.1 Terra xhigh sessions used the same guide and
a maximum of eight navigation calls each. A separate blind judge scored
anonymous answers using the [key](TRIAL8_KEY.md). Each answer earned all
three points. With a single session per arm per question and scores at the
ceiling, these totals cannot establish a typical cost or quality effect.

Visible tokens use `o200k_base` on guide, question, compact arguments,
responses and final answer. Responses alone cost 30,802 and 33,436 tokens.
This excludes private reasoning, transport and cache accounting.

## Integration checks

All 48 logged calls replayed byte for byte on cycle 8. The separate
64-question structural replay verified 28/32 Python paths and 32/32
TypeScript paths at 21,186 and 22,118 response tokens respectively. The
ordinary batch comparison verified 26/32 and 31/32. A verified path
establishes a structural route only.
