# Cycle 76 · Randomized compact guidance and fixed navigation replays

## Randomized comparison

The original experiment used runner revision `a054e60`. Its schedule and
`stats` command are historical. The current runner uses fixed task IDs and
[fixed paired blocks](CODEX_AB.md#fixed-paired-blocks).

Base `a00ec3f`. Both arms use the same local MCP server. The candidate
replaces one sentence block in the inspection description. It tells agents
to omit focus when using compact mode to verify two symbols or after a
path miss. Both descriptions retain the default for hierarchy and siblings.

The [runner](trial76.py) reuses six verification pairs and two sibling
controls from [cycle 74](TRIAL74.md), plus four free starts from
[cycle 75](TRIAL75.md). The first eight tasks provide an initial inspection
and two follow-up handles. Free starts require an agent-chosen orientation.
Allow six evidence requests after setup, including reads. The task numbers
in the [key](TRIAL76_KEY.md) are stable IDs. The CLI takes the position in
each session's shuffled order.

Four fresh `gpt-6.2-sol` high agents use two paired blocks. Seed
`190031524343923` was drawn before launch. Within a block the two sessions
share a random task order. Each task gets opposite descriptions, sampled
without replacement so each session sees each version on three verification
pairs, one sibling control and two free tasks. The second block draws a new
order and assignment. Each agent can remember earlier guidance, so carryover
is possible. The 48 attempts cover 12 distinct tasks.

Use [the comparison protocol](CODEX_AB.md) with `RC4_SRC` pointing to the
cycle 75 source directory. Run `prepare`, positions 1–12 in each session,
`blind`, independent judgment, then `join` and `stats`. The latter computes
the two-sided randomization probability for the total difference in visible
tokens. Conditional on the task orders, each block permits 20 × 2 × 6
assignments. Enumerate all 57,600 pairs under the sharp null that assignments
have no effect on any outcome. This checks sensitivity to assignment on this
sample. It cannot establish general equivalence.

Count canonical requests, replies and answers with `o200k_base`. Setup
includes the question, both schemas, server instructions and any starting
evidence. Exclude shell commands, solver instructions, repeated history,
reasoning and judge work. Only evidence requests after setup count as calls.

## Results

All recorded replies replayed byte-for-byte before an independent
`gpt-6.1-terra` xhigh judge scored shuffled answer texts. The harness
checked ordered sites separately. All 132 submitted sites matched text
in the returned source and the frozen files.

| Both blocks | Current | Explicit omission of focus |
| --- | ---: | ---: |
| Ordered locations | 24/24 | 24/24 |
| Behavior and joint success | 24/24 | 23/24 |
| Inspections | 30 | 33 |
| Two-symbol inspections | 22 | 20 |
| Compact requests | 15 | 17 |
| Orientations | 8 | 9 |
| Errors and manual reads | 0 | 0 |
| Evidence calls | 38 | 42 |
| Setup | 54,424 | 54,448 |
| Follow-up replies | 33,687 | 36,779 |
| Requests | 1,813 | 1,950 |
| Answers | 1,965 | 1,977 |
| **Visible exchange** | **91,889** | **95,154** |

| Task | Current | Candidate | Calls |
| --- | ---: | ---: | ---: |
| Serilog stack | 8,844 | 8,838 | 2 → 2 |
| NodaTime ticks | 8,463 | 8,479 | 2 → 2 |
| HTTPX status | 7,671 | 7,679 | 2 → 2 |
| UUID pool | 6,651 | 6,551 | 2 → 2 |
| Rust decoding errors | 6,465 | 5,831 | 2 → 2 |
| Click forwarding | 8,964 | 8,432 | 4 → 4 |
| Click sibling | 9,861 | 10,350 | 4 → 5 |
| HTTPX sibling | 8,809 | 8,791 | 4 → 4 |
| pflag defaults | 6,344 | 6,525 | 4 → 4 |
| Rust encoding helpers | 7,897 | 7,844 | 4 → 4 |
| HTTPX shutdown | 5,949 | 5,781 | 4 → 4 |
| NodaTime seconds | 5,971 | 10,053 | 4 → 7 |

**Keep the current description.** The candidate used 3,265 more tokens
(+3.55%, blocks +3.24% and +3.88%). Of 57,600 permitted assignments,
24,454 produced an absolute difference at least this large (p = 0.425).
The observed increase is inconclusive.

- On the six supplied verification pairs, compact use rose 9/12 → 12/12
  and visible exchange fell 2.65%. The single failed answer named the Rust
  prefix but left its trailing space ambiguous. Keep the strict verdict.
  The source showed the exact format string. Two passing attempts received
  the identical compact reply. There is no sign of lost source here.
- The two hierarchy controls passed 4/4 per arm. One candidate split the
  Click structure pair across two calls. Neither arm combined focus and
  compact incorrectly.
- On four free starts both arms passed 8/8. One candidate also inspected
  NanosecondsPerSecond and searched for then inspected MaxDays. Another
  used a triple for the overloads and the multiplier. Baseline agents
  answered from the pair. This one task added 4,082 tokens. Removing it
  as a sensitivity check reverses the overall delta to −817 (−0.95%).
  This concentration argues against a general claim in either direction.

## Three symbols

In a disposable copy of cycle 75, change only compact arity validation to
allow two or three symbols. Replay the 40 three-symbol source inspections
from cycle 75 (19 distinct ordered triples). Verify their original bytes
first. Keep the same handles and replace `focus=source` with `mode=compact`.
Measure the two paths on warm indexes with five alternating passes after
warmup. CPU is summed within each pass. Elapsed p95 uses the 38th of 40
observations in sorted order.

| Fixed three-symbol replay | Source focus | Compact prototype |
| --- | ---: | ---: |
| Reply tokens | 74,306 | 54,949 |
| Median elapsed p95 | 1.243 ms | 0.859 ms |

Replies shrank **26.05%** with unchanged request cost. Median CPU fell
**25.29%** (19.42–26.90% across passes). Source objects, selected handles,
file paths and all four relation groups including sites matched in all
40 cases after resolving file indices. No later inspection in these logs
used any of the 430 removed handles counted once per reply.

The three triple-based sibling controls in [cycle 71](trial71.py), tasks
2, 5 and 6, all lost the sibling lists their questions depend on. Keep
the prototype offline until a blinded study measures voluntary use and
the cost of recovering missing evidence.

## Repeated orientation

Replay consecutive searches from the archived gateways using the cycle 75
engine. Count each retry request and reply. A required handle is one
introduced by that reply and requested by a later inspection in the task.
This is a fixed-action proxy. Retaining those handles does not guarantee
equal answers. For the fallback estimate charge the original request and
reply again if any required handle is lost. This assumes perfect detection.

| Cycle 75, 16 retries | Tokens | Required handles kept | With fallback |
| --- | ---: | ---: | ---: |
| Recorded searches | 9,688 | 40/40 | 9,688 |
| First new name, no scope | 6,488 | 20/40 | 13,007 |
| First new name, keep scope | 3,605 | 20/40 | 10,124 |
| First original name, no scope | 4,894 | 25/40 | 10,267 |
| New names seen in returned source, keep scope | 9,128 | 40/40 | 9,128 |

Ignore file terms when selecting a name. New means absent from all earlier
term lists for the task. If no new name exists, the single-name rule takes
the first name. For the last row, keep all new names whose final dotted
component occurs as a whole identifier in earlier inspection source. If
none qualify, keep the recorded request intact.

On UUID the unscoped jsonNull search alone supplied the required handle
in all four attempts. On FromSeconds the first new name alone missed seven
of eleven needed handles over four attempts. The source-based rule was
developed on these logs and saved 5.78%. On 12 additional retries from
cycles 69–72, it retained all 19 required handles but saved just 53 tokens
(5,269 → 5,216). Keep the original search behavior. A global hint could
easily cost more than this saving.
