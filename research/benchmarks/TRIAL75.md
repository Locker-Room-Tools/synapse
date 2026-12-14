# Cycle 75 · Free queries, ranking cost and repeated qualified names

## Free queries

Compare cycle 73 (`fce0821`) with both changes from cycle 74 (`5ef7f12`).
This measures combined behavior. [Cycle 74](TRIAL74.md) isolated each change.
The [ten questions](trial75.py) reuse nine frozen repositories from earlier
trials. Each session chose its own terms, handles, follow-ups and inspection
modes. Setup supplied only the question, instructions and both tool schemas.
The first evidence request had to be an orientation. Six evidence calls
were available per question, including manual reads.

Four fresh `gpt-6.2-sol` high sessions completed the same questions in order.
Assignments alternate by task in each block (a/b and c/d), with the second
block reversed. The [gateway](trial68.py) calls each checkout in its own
process. Set `RC4_SRC` to cycle 73's src directory for this comparison.
Use [the comparison protocol](CODEX_AB.md) with `trial75` and the
[behavior key](TRIAL75_KEY.md). The judge receives shuffled answers without
sites or arm labels. Ordered sites are scored separately against the files.

Visible exchange uses `o200k_base` on canonical requests, replies and answers.
Setup counts once per task. Excludes shell wrappers, solver instructions,
history replay, reasoning and judge work. This measures neither billed usage
nor an independent sample of new tasks.

An independent `gpt-6.1-terra` xhigh judge passed all 40 facts. The harness
matched all 112 requested sites in order. A separate check found each cited
line in returned source and verified its text against the frozen file. Every
recorded reply replayed exactly before judging. No errors or manual reads.

| Both blocks | Cycle 73 | Cycle 74 |
| --- | ---: | ---: |
| Correct facts and sites | 20/20 | 20/20 |
| First queries with dotted names, excluding paths | 9 | 10 |
| Initial + further orientations | 20 + 8 | 20 + 8 |
| Inspections | 31 | 28 |
| Evidence calls | 59 | 56 |
| Setup | 28,730 | 28,870 |
| Orientation replies | 17,518 | 19,876 |
| Inspection replies | 48,811 | 48,206 |
| Requests | 2,800 | 2,734 |
| Answers | 1,854 | 1,833 |
| **Visible exchange** | **99,713** | **101,519** |

| Question | Cycle 73 | Cycle 74 | Calls |
| --- | ---: | ---: | ---: |
| Click cleanup | 8,607 | 8,636 | 4 → 4 |
| pflag defaults | 6,557 | 6,523 | 4 → 4 |
| Serilog stack restoration | 11,556 | 9,040 | 7 → 4 |
| base64 delegations | 8,515 | 8,493 | 4 → 4 |
| HTTPX shutdown | 7,196 | 7,609 | 4 → 4 |
| UUID marshaling | 7,427 | 8,481 | 8 → 8 |
| HTTP header validation | 10,187 | 10,574 | 6 → 7 |
| NodaTime seconds | 14,036 | 15,399 | 8 → 8 |
| FluentValidation comparisons | 10,085 | 10,453 | 4 → 5 |
| NodaTime negative days | 15,547 | 16,311 | 10 → 8 |

**Inconclusive for general savings.** The exchange grew 1.81% (0.36%
and 3.28% by block). Retain the separately tested changes with the narrower
claims from cycle 74. Replaying all 56 orientation requests on both versions
gave exactly 37,394 tokens each. Five initial results changed order. All
59 inspections were byte-identical across versions for fixed inputs.

The differences came largely from query choices. On UUID, both arms made
identical inspections. The two follow-up searches for jsonNull cost 146
and 217 reply tokens on cycle 73, versus 531 and 862 with broader terms
on cycle 74. On FromSeconds both cycle 74 attempts also inspected
CheckArgumentRange, which one baseline solver skipped. On Serilog the
cycle 74 sessions batched all needed evidence in one inspection each.

Four orientations supplied a weak handle used before the next search.
No free query moved an inspected hit from the main list to weak. The
controlled 243 suffixes moved 467 previously main exact hits into weak
across 200 queries. All 13 distinct handles resolved to the expected file,
name and source line. The free queries did not test how agents select those
demoted rows.

## Compact pairs

All 59 inspections used `focus=source`. Neither group used compact mode.
Of the 59 requests, 40 had three anchors and 12 had two. Adding
`mode=compact` while keeping focus failed on all 12 pairs. Replacing
`focus=source` with `mode=compact` worked on all 12 with no net change
in request tokens. Replies fell **14,767 → 9,768 (33.85%)**.

This fixed replay preserved every source object and all four relation
groups including sites after resolving file indices. It lost 148 handle
occurrences counted once per reply (99 siblings, 39 class peers, 10
parents). None appeared in subsequent inspection requests on the recorded
routes. Different choices after removing hierarchy remain possible.
Keep the default. Test an explicit choice between source focus and compact
on pairs, including tasks that require hierarchy, before changing guidance.

## Ranking cost

The cycle 75 implementation reuses the initial rank keys except on promoted
rows. It packs the original page only if promotion is skipped or exceeds
the limit. A new test forces a 1,959-character promoted page into a
1,920-character budget and checks the original exact rows and drop counts.

Replay the [cycle 73 groups](../navigation/qualified73.py) on NodaTime,
Serilog and FluentValidation with the [cycle 74 controls](TRIAL74.md#preserving-exact-evidence).
All 830 packed replies were byte-identical to cycle 74. That includes 243
suffixes, 243 full names, 243 bare names and 101 recorded orientation calls
from cycles 69–72. All 239 previously successful suffix queries still put the
entire overload group in the main list.

| Profile on all 243 suffixes | Cycle 74 | Cycle 75 |
| --- | ---: | ---: |
| Rank key evaluations | 33,716 | 17,441 |
| Packed projections | 482 | 247 |
| JSON serializations | 2,368 | 1,808 |
| Page assemblies | 679 | 679 |

In separate persistent processes, warm all 830 queries, then time every
tenth query five times, alternating order. Measure process CPU and elapsed
time inside each orientation. Median change in paired CPU totals was
−1.75% on the 25 suffixes (−2.34% to −0.07%). Median wall p95 moved
14.13 → 13.12 ms. Across all 83 queries CPU changed −0.84% (−2.39% to
+0.31%) and wall p95 moved 15.38 → 15.22 ms. The mixed sample is noisy.
A second run over all 243 suffixes in five alternating passes reduced CPU
in every pass (median −1.44%, range −1.67% to −0.61%). Median wall p95
rose 18.16 → 18.47 ms. Claim fewer computations and a small targeted CPU
saving only.

## Sharing qualified names

The [offline projection](../navigation/qualifiers75.py) replaces a repeated
qualified name with the zero-based index of its first literal occurrence,
counting matches then weak rows. It rejects chains and forward references.
Recomputing the size estimate after restoration recovers the original bytes
on all 830 replies and the four rejected promotions. The extra schema
sentence costs 16 tokens and takes the two serialized tool descriptions
and schemas from 3,100 to 3,177 characters.

| Over-cap promotion | Characters before → shared | Current reply | Scoped retry request + reply | Shared reply |
| --- | ---: | ---: | ---: | ---: |
| DebugCheckArgumentRange | 3,211 → 2,945 | 1,078 | 53 + 289 | 1,049 |
| ShouldHaveValidationErrorFor | 3,219 → 3,017 | 979 | 52 + 312 | 996 |
| ShouldNotHaveValidationErrorFor | 3,237 → 3,032 | 979 | 53 + 313 | 998 |
| GetDefaultMessageTemplate | 3,212 → 3,011 | 980 | 52 + 300 | 989 |

All four shared pages fit in 3,200 characters, include every target in
the main list and retain all previously visible exact rows. Retrying the
same terms with the correct file as `path_scope` also finds all four.
This assumes the caller knows the file and always retries. Counting 142
initial request tokens and only the extra schema cost, the two strategies
cost 5,582 and 4,238 tokens respectively. These are modeled costs.

On the existing pages, sharing alone changed 472/830 replies. Most of the
saving comes from deliberately crowded C# queries. On historical queries
only 17/101 changed, saving 352 tokens (69,720 → 69,368) before instructions.
On the 56 free queries, 14 replies changed, saving 299 tokens (37,394 →
37,095). Charging 16 extra tokens for each of 40 setups yields a net
increase of 341 tokens with fixed actions. Keep integer qualifiers offline.
