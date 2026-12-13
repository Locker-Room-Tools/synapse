# Cycle 70 · Overlap in inspection and impact queries

Based on `030b803` with RC5 production code. Keep the current tools and
guidance. The strongest candidate for a fresh test is sharing identical
ordered sibling arrays inside a single answer. Source containment is rare
in the observed agent traces.

## Source replay

The [offline projection](../navigation/overlap70.py) holds selection,
budget metadata, ordering and coverage fixed. A child can borrow text
from a visible slice in the same file only when its entire line range
is present and the exact text at that offset matches. Prefer the longest
owner, then the earliest row. Skip chains, empty or inconsistent source,
partial overlap and references at least as long as the original JSON
string. A truncated owner can supply only its visible lines. Retain
child declarations, all relations and independent continuations.

| Workload | Replies | Equal spans | Contained | Partial | Changed replies | Original tokens | Projected tokens | Saving |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Agent inspections, cycles 68–70 | 127 | 0 | 1 | 0 | 1 | 202,299 | 202,148 | 0.075% |
| Ordered pairs following path misses | 6,849 | 0 | 0 | 0 | 0 | 14,108,864 | 14,108,864 | 0% |
| Direct container and member pairs | 15,930 | 2 | 7,410 | 1,050 | 7,387 | 31,784,862 | 31,394,338 | 1.229% |

The three span columns count pairs. The agent set includes 98 replies
with multiple symbols, 124 ordinary inspections and three compact calls.
Exclude 16 path requests. All engine pairs had two source slices.
Both projections independently reconstructed all 22,906 input strings
byte for byte. Twelve C# replies grew by one token under source sharing
despite shorter strings. The character check alone cannot ensure savings.

| Container sample | Pairs | Equal | Contained | Partial | Source saving |
| --- | ---: | ---: | ---: | ---: | ---: |
| C# | 12,770 | 0 | 5,834 | 932 | 1.307% |
| Go | 1,619 | 2 | 775 | 57 | 0.773% |
| Python | 1,038 | 0 | 454 | 46 | 0.840% |
| Rust | 503 | 0 | 347 | 15 | 0.906% |

C# dominates the deliberately enriched sample. Do not extrapolate its
overlap rate to agent use. The path workload contains no overlaps.

### Rust reconstruction

In [cycle 69 R7](TRIAL69.md#nested-source-in-one-inspection), session b
selected both Engine methods and the unchecked inner function. Replace
only the third symbol's src.text with `{"from":1}`, a zero-based reference
to the second symbol. Lines 398–415 map into visible lines 378–417.
The inner text cost 156 tokens as a JSON string and the reference cost
five. This saved **151 tokens** (3,248 → 3,097, 4.65%). The earlier
813-token difference also removed the entire inner endpoint and its
associated evidence. Only the smaller saving preserved the whole payload.

## Sibling arrays

Replacing all src.text strings with empty strings for attribution alone
left 171,190 of 202,299 agent reply tokens. This residual includes
definitions, relations, navigation metadata, source coordinates and
continuations. The marginal cost of source text was 31,109 tokens.
Removing only sibling arrays for attribution on the 124 ordinary
inspections accounted for 47,782 tokens. These removals are diagnostics.

A separate reversible experiment replaced each repeated nonempty
siblings array with `{"from":i}` referencing its first occurrence in the
same file. Require exactly equal serialized arrays, including order.
Keep siblings_omitted on each original symbol. Do not combine this
projection with the source experiment.

| Ordinary inspections | Replies | Changed | Reused arrays | Before | After | Saving |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Cycle 68 | 48 | 16 | 21 | 74,949 | 72,370 | 3.44% |
| Cycle 69 | 44 | 33 | 40 | 73,533 | 64,074 | 12.86% |
| Cycle 70 | 32 | 15 | 21 | 50,789 | 45,973 | 9.48% |
| **Total** | **124** | **64** | **82** | **199,271** | **182,417** | **8.46%** |

No ordinary reply grew. The direct container sample saved 4.83% across
11,837 changed replies. The path fallback sample saved zero. Keeping all
96 recorded submissions and actions fixed would save 16,854 of 435,991
visible tokens (3.87%) across the mixed historical arms. This excludes
new schema instructions and any changes in solver behavior. The agents
did not see either experimental representation. Check comprehension,
CPU, and final selection under budget pressure before integration.

## Impact queries

[Six fresh questions](trial70.py) each keep two terms and vary two
others. Target uses registration, setter or receiver clues. Broad uses
more general parsing or consumer clues. Both arms use the unmodified
RC5 MCP server. Four fresh `gpt-6.2-sol` high agents solved the six
questions once each with alternating arms reversed in block two.
A separate `gpt-6.1-terra` xhigh judge scored shuffled facts using
the [key](TRIAL70_KEY.md). The harness checked ordered citations.

| Across two blocks | Broad | Target |
| --- | ---: | ---: |
| Correct behavior and ordered citations | 12/12 | 12/12 |
| Requested lines seen as physical source | 26/28 | 27/28 |
| Evidence calls | 34 | 28 |
| First orient / later orient / inspect / read | 12 / 4 / 16 / 2 | 12 / 0 / 16 / 0 |
| First orientation tokens | 9,224 | 10,000 |
| All orientation tokens | 10,978 | 10,000 |
| Inspect / read tokens | 26,673 / 387 | 24,116 / 0 |
| Requests / replies / answers | 1,259 / 55,204 / 860 | 1,128 / 51,280 / 817 |
| **Visible exchange** | **57,323** | **53,225** |

All 62 evidence calls and 24 setup replies replayed exactly. No request
errors occurred. Three dotenv attempts saw the call at main.py:429 as an
exact high-confidence invocation in both directions. Their source window
stopped at line 422. All answers cited the correct line.

| Project | Broad tokens | Target tokens | Calls |
| --- | ---: | ---: | ---: |
| pflag | 7,858 | 6,690 | 6 → 4 |
| Click | 12,728 | 8,692 | 6 → 4 |
| UUID | 8,001 | 7,373 | 6 → 4 |
| Serilog | 10,868 | 10,436 | 6 → 6 |
| python-dotenv | 8,258 | 8,343 | 4 → 5 |
| base64 | 9,610 | 11,691 | 6 → 5 |

Target saved 1.22% and 12.34% by block, **7.15%** overall. First
replies cost 8.41% more. Target solvers made four fewer follow-up
orientations. Click accounts for 4,036 of the 4,098 tokens saved. One
broad run inspected both option classes and a registration helper before
reading the two relevant methods. Excluding Click leaves **0.14%**.
On base64 the broad solvers used narrow manual reads for the default
setting. Target inspected the constructor and default implementation,
spending 21.65% more. Term choices came from known source. The result
does not establish that agents can reliably choose them without help.

## Reproduce

Use the [cycle 69 setup](TRIAL69.md#reproduce) with Python 3.14 and
tiktoken 0.14.0 o200k_base. Include the cycle 66 FluentValidation root,
idna 3.18 and all eight cycle 69 projects plus python-dotenv for the container
sample. Use isolated indexes. The first orient must use exactly the
four assigned terms. Allow at most six evidence requests including that
query. Use the same answer and read format as cycle 69. Count setup,
requests, replies and submitted answers once. Exclude shell framing,
private reasoning, judging and history replay. Billing was unavailable.

```sh
python -m research.benchmarks.trial70 .ai/batch prepare .ai/roots.json
python -m research.benchmarks.trial70 .ai/batch a 1 show
# Complete sessions a through d, tasks 1 through 6.
python -m research.benchmarks.trial70 .ai/batch blind
# Score the anonymous facts in judge.jsonl into scores.jsonl.
python -m research.benchmarks.trial70 .ai/batch join > .ai/joined
python -m research.navigation.overlap70 < .ai/pages.jsonl > .ai/costs.jsonl
```

Supply one JSON array `[project, raw_reply_string]` per line. Use logged
ordinary and compact inspect replies for agent measurements. For the
[cycle 59 pairs](../engine/INSPECT59.md#reproduce) run inspect_symbols
with the ordinary InspectRequest on a read-only SymbolIndex and original
workspace root. The newline-terminated reply SHA-256 matched cycle 68,
`018379ad2c780262d1cfde91c1fa0f06e2d1edf8cd93850fd91929f93c91218f`.
Use the same call on the following pairs per root for containment.

```sql
SELECT p.handle, s.handle
FROM symbols s JOIN symbols p ON s.container_id=p.id AND p.file_id=s.file_id
ORDER BY p.handle, s.handle
```

Sum before, after, empty and sibling_cost separately. For the ordinary
agent subset exclude compact. Generated indexes, scores and logs remain
local under .ai.
