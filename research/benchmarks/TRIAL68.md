# Cycle 68 · Integrated navigation against RC4

Compare `v0.8.0rc4` (`e39c742`) with `05d07d3` on ten fresh questions
across eight projects. **Win on visible exchange cost** with unchanged
observed correctness. Keep packed orientation and opt-in compact
inspection for the next release candidate. Keep ordinary inspection as
the default. No production change in this cycle.

## Whole tasks

Four independent solvers each answered the ten questions once. The second
pair reversed the first pair's alternating version assignment. Both
versions passed both checks on every answer. A blind judge scored behavior
against the [fixed key](TRIAL68_KEY.md). The runner checked the exact
ordered sites against the [questions and witnesses](trial68.py).

| Metric across two blocks | RC4 | Candidate |
| --- | ---: | ---: |
| Correct behavior and ordered sites | 20/20 | 20/20 |
| Required source lines seen | 34/34 | 34/34 |
| Correct bounded audits | 4/4 | 4/4 |
| Evidence requests | 54 | 53 |
| Invalid requests / manual reads / reorientations | 0 / 0 / 0 | 0 / 0 / 0 |
| Source lines repeated across requests | 14 | 0 |
| Request tokens | 1,767 | 1,686 |
| Reply tokens including setup | 88,311 | 78,750 |
| Submitted answer tokens | 1,427 | 1,423 |
| **Visible exchange tokens** | **91,505** | **81,859** |
| Tokens per correct answer | 4,575 | 4,093 |

The two blocks saved **11.21%** and **9.85%**. Together they saved
**10.54%**. Nineteen of twenty paired attempts cost less. Removing R6,
the most expensive RC4 question, leaves 76,500 → 71,923 (**5.98%**).
The two blocks reuse questions. Ten distinct questions with fixed first
terms cannot establish a general accuracy or billing guarantee.

| Project and task | RC4 tokens | Candidate tokens | Saving | Calls |
| --- | ---: | ---: | ---: | ---: |
| NodaTime · R1 route, R9 audit | 15,544 | 15,090 | 2.92% | 10 → 11 |
| pflag · R2 impact | 6,767 | 6,673 | 1.39% | 4 → 4 |
| Click · R3 sibling | 9,319 | 8,811 | 5.45% | 6 → 6 |
| Serilog · R4 audit, R6 route | 20,621 | 15,185 | 26.36% | 14 → 12 |
| base64 · R5 flow | 10,177 | 9,927 | 2.46% | 6 → 6 |
| UUID · R7 impact | 8,004 | 7,831 | 2.16% | 4 → 4 |
| HTTPX · R8 sibling | 12,471 | 10,643 | 14.66% | 6 → 6 |
| python-dotenv · R10 flow | 8,602 | 7,699 | 10.50% | 4 → 4 |

## Where the savings came from

| Reply component | RC4 tokens | Candidate tokens | Calls |
| --- | ---: | ---: | ---: |
| Server instructions | 12,960 | 12,960 | Included in show |
| Default tool schemas | 14,480 | 14,320 | Included in show |
| Question, terms and JSON framing residual | 1,382 | 1,382 | Included in show |
| First orientation | 16,710 | 13,606 | 20 → 20 |
| Path | 642 | 642 | 8 → 8 |
| Ordinary inspection | 42,137 | 32,812 | 26 → 22 |
| Compact inspection | 0 | 3,028 | 0 → 3 |

Orientation replies shrank **18.58%**. Inspection including paths shrank
**14.72%**. Total evidence fell 59,489 → 50,088 (**15.80%**). Costs include
the server instructions and both schemas once per question. Charging
those once per ten-question session instead gives 66,809 → 57,307
(**14.22%**) with the same actions. The optional managed skill was
outside the solver prompt. Its file alone costs 941 → 933 tokens.

The gateway JSON encodes the instructions as a string (648 tokens per
question, 624 as plain text). It preserves schema key order (724 → 716).
The sorted [schema test](../../tests/mcp/test_schema_budget.py) order costs
725 → 717. The question component absorbs tokenizer boundary differences.

- R4 and R9 used the intended endpoint pairs in all eight audits. Agents
  stopped at the miss and kept uncertainty explicit. R4 visited five nodes
  without hitting a limit. R9 visited 41 and reached the five-hop limit.
- On four candidate route attempts requiring recovery, three chose compact.
  R6 saved 5,069 tokens (52.55% of the total saving). Both RC4 solvers
  reopened JsonValueFormatter after seeing the required sites. The class
  repeated lines 43–49 of Format. Both candidate solvers stopped after
  inspecting Format and Visit. This measures a difference in choices.
  The combined comparison cannot assign that difference to compact alone.
- R1 cost 4,790 → 5,417 in the first block. The candidate solver chose
  three symbols while the control solved it with two. In the second block
  compact on the endpoints required a further call for the intermediate
  symbol. Over both blocks R1 saved only 1.06% and needed one extra call.

## Warm service time

Replay each recorded trace once to warm both servers and five more times
alternating the leading version. Sum handler durations within each trace
and take its median across runs. All 107 requests reproduced exactly.
First evidence means the first requested physical source line visible
in a source window, or the bounded miss for an audit. Relation pointers
alone do not count. In both arms 14 attempts reached it on call two
and six on call three.

| Warm handler metric | RC4 | Candidate |
| --- | ---: | ---: |
| Median time to first evidence | 8.78 ms | 8.36 ms |
| Sum to first evidence | 210.60 ms | 212.36 ms |
| Median time per task | 10.27 ms | 9.41 ms |
| Total wall time | 225.14 ms | 223.81 ms |
| Total process CPU | 216.72 ms | 212.72 ms |

Small differences here give little evidence for a latency change. This
covers FastMCP dispatch, validation and navigation over a ready workspace.
It excludes startup, readiness checks, transport and model thinking.

## Engine replay

Use the [cycle 59 inputs](../engine/INSPECT59.md#reproduce) for 6,849
ordinary paired-symbol inspections and the [cycle 67 probes](TRIAL67.md#engine-replay)
for 6,180 orientations. Run one persistent Python process per version
on the same read-only indexes. Alternate order per request and reverse it
per pass. Time only the core call with process_time_ns and perf_counter_ns.
Use packed orientation on the candidate. Compare replies outside timing.

| Request | CPU change in each pass | Median total wall change | Wall p50 in ms | Wall p95 in ms |
| --- | --- | ---: | ---: | ---: |
| Ordinary inspect | −3.76%, −3.88%, −3.99% | −3.78% | 1.929 → 1.855 | 4.399 → 4.157 |
| Orient | +1.40%, +1.70%, +1.38% | +1.82% | 2.806 → 2.845 | 9.700 → 9.631 |

Percentiles are medians of the three per-pass percentiles. Host load
varied during collection. Use the paired totals for direction.
Ordinary replies matched byte for byte in all passes. SHA-256 over
newline-terminated replies was
`018379ad2c780262d1cfde91c1fa0f06e2d1edf8cd93850fd91929f93c91218f`.
Every orientation fit within the RC4 character count and reproduced RC4
after unpacking rows, removing added qualification and restoring the
original estimate.

## Reproduce

Follow the [Codex protocol](CODEX_AB.md) with Python 3.14.4, Codex CLI
0.177.4 and tiktoken 0.14.0 using o200k_base. Use separate clean source
trees for both versions. Set RC4_SRC to the absolute RC4 src directory
and SYNAPSE_DATA_DIR to an isolated cache. Index the same frozen roots
with index_workspace(force=True) and record absolute paths by project key.

- Use the C# [cycle 66 inputs](TRIAL66.md#reproduce) for NodaTime 3.2.2
  and Serilog 4.2.0, including the encoding and implicit import adjustments.
- Copy package directories for Click 8.4.1, HTTPX 0.28.1 and python-dotenv
  1.2.2 as click, httpx and dotenv.
- Copy the module roots for spf13/pflag v1.0.10, google/uuid v1.6.0 and
  the base64 0.22.1 crate. Use the project names from TASKS.

Run sessions a, b, c and d with fresh `gpt-6.2-sol` high agents. Each
uses only the gateway in task order. Begin with show, use up to six
more evidence requests and submit one answer. Inspect and orient take
one JSON object following the displayed schemas. Optional read takes
a relative file, first line and count up to 60. Use one shell call
per action. Supply only the requested sites in order and a concise fact.

```sh
python -m research.benchmarks.trial68 .ai/batch prepare .ai/roots.json
python -m research.benchmarks.trial68 .ai/batch a 1 show
# Finish all sessions before blinding.
python -m research.benchmarks.trial68 .ai/batch blind
# Score judge.jsonl against the key into scores.jsonl before joining.
python -m research.benchmarks.trial68 .ai/batch join > .ai/joined
python -m research.benchmarks.trial68 .ai/batch replay > .ai/timing
python -m research.benchmarks.measure68 .ai/batch .ai/joined .ai/timing > .ai/measured
```

A separate `gpt-6.1-terra` xhigh judge saw only the shuffled questions,
facts and behavior key. Require one boolean pass per random id. Sum
requests, replies and answer by arm in the measured rows. Count each
canonical action and each gateway response once. Exclude shell wrappers,
solver setup, private reasoning, scoring and any client history replay.
No billed usage was available.

## Release check

All 256 installed package files checked against the RC4 source matched.
A locally built candidate wheel retained the RC4 version metadata.
An isolated Python 3.14 installation passed the Codex setup dry run,
workspace initialization dry run and Click indexing (17 files, 1,157
symbols). No host replacement or publication was performed. Before
publishing, bump the version and call out the change to ranked and weak
orientation rows for clients that decode MCP output directly.
