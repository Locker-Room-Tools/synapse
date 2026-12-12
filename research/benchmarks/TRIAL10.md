# Cycle 10 · Alternative paths in live sessions

Both groups reached **12/12** with 17 navigation calls each. Visible
tokens rose from 18,983 to 20,104 (+5.9%) with the prototype available.
Keep it in research. A useful structural result did not translate into
a demonstrated end-to-end benefit.

| Question | Primary calls | Alternative calls | Primary tokens | Alternative tokens |
| --- | ---: | ---: | ---: | ---: |
| py_maint | 8 | 7 | 6,344 | 6,443 |
| ts_icon | 2 | 3 | 4,094 | 5,133 |
| py_list | 3 | 3 | 3,111 | 3,099 |
| ts_fuzzy | 4 | 4 | 5,434 | 5,429 |
| Total | 17 | 17 | 18,983 | 20,104 |

Only two of four treatment sessions used path mode. Both received the
requested branch as an alternative. On `py_maint`, the primary route
ran through `_stop_incompatible_writer`. The control solver asked for
a second path ending at `_install_missing_relation_index`. The treatment
solver saw that route alongside the original. On `ts_icon`, the control
solver answered after one ordinary inspection. The treatment solver
also requested a path, which supplied FloatingIcons beside Confetti.
Neither arm asked for paths on `py_list` or `ts_fuzzy`.

These choices matter when interpreting the totals. Each treatment path
used three additional internal inspections. On a [fixed replay](../context/PATH10.md)
the alternative recovered six of seven branch cases at lower visible
cost than ordinary batch inspection. On the other 64 questions it added
internal work without changing a single reply. Next test an explicitly
requested intermediate symbol when the caller can name it.

## Protocol

Eight fresh native Codex sessions used GPT-6.1 Terra xhigh with the
same guide and an eight-call limit. A separate blind judge scored
anonymous answers against the [key](TRIAL10_KEY.md). The four questions
deliberately exercise alternate branches. One run per task per arm and
a perfect score in both groups limit generalization.

Use the [gateway](trial.py) with `--path-source` on both arms and the
cycle 9 runtime (`b81ec61`) with the frozen source trees. For the
treatment assign [alternative_inspect](../context/path10.py) to
`trial.synapse_inspect` before invoking `trial.main()`. Fourteen checks
of the gateway and projection passed before running. Response tokens
alone were 17,277 and 18,371. Totals include guide, question, compact
arguments, visible outputs and answers in o200k_base. They exclude
internal inspections, private reasoning, transport and cache accounting.

All 34 logged calls replayed byte for byte with their respective
projections on the integrated engine. The separate 64-question path
replay still verified 28/32 Python and 32/32 TypeScript paths.
