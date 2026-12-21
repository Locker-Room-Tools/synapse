# Where Synapse saves tokens

Through cycle 79, the largest confirmed release gain here is **51.24% fewer
reply tokens** on Go path questions. [Cycle 67](benchmarks/TRIAL67.md)
introduced packed MCP orientation. It saved **14.45%** of reply
tokens across 6,180 probes and **4.94%** of visible interaction tokens
on six fresh tasks. [Compact inspection](benchmarks/TRIAL66.md) saved
**32.57%** on forced pairs, but agents vary in their choice of mode.
[Cycle 68](benchmarks/TRIAL68.md) measured both together against RC4.
Visible exchange including setup fell **10.54%** across two blocks,
or **5.98%** excluding the most expensive RC4 question. Both changes
shipped in [RC5](https://github.com/Locker-Room-Tools/synapse/releases/tag/v0.8.0rc5).
The [25–35% goal](ROADMAP.md#c-context-efficiency) for total task input at
equal answer quality remains open.

Read each comparison against its own baseline. Counts use `o200k_base` unless
marked estimated. The workloads overlap and the percentages cannot be added.

## 0.9 cycle 113 · Handle and file selection

[The inspection reminder](navigation/NATIVE-0.9-113.md) added 30 tokens
per delivery against the 0.9 candidate. Across 12 observations per arm
Sol used 24,173 → 24,234 visible tokens (+0.25%) and 19 → 18 calls,
with 10/12 joint successes in each arm. The Apple gateway used
25,148 → 24,981 tokens with 46 calls per arm, no verified positive
answers and four unsupported integers with the reminder. Keep current
guidance. These totals use separate schemas and six repeated fixtures.

## 0.9 cycle 9 · Native Rust evidence

[Offline path replay](navigation/NATIVE-0.9-09.md#path-replay) reduced
reply tokens from 6,815,514 to 4,816,443 on 2,446 compiler-derived
questions, with three unsupported answers. On 66 additional questions
the same comparison was 145,058 to 66,554 with no unsupported answers.
The [four selected agent tasks](navigation/NATIVE-0.9-09.md#blinded-agent-diagnostic)
cost 24,162 → 12,099 visible tokens including setup. Behavior passed
4/4 per arm, but exact citations fell from 10/10 to 9/10. No release
credit. The structural control remains available.

## 0.9 guidance baseline

The [six-layer audit](AGENT_GUIDANCE.md#static-cost) measures the v0.8.0
default tool schemas plus server instructions at 1,394 `o200k_base`
tokens in the gateway before the question. Global and Codex project
snippets cost 372 and 642 standalone tokens. Charge only delivered
layers at their actual frequency. The 5–15% adoption target remains open.
Do not add it to earlier savings or the original task-input target.

[0.9 cycle 4](GUIDANCE-0.9-04.md) measured Codex CLI 0.177.4 prompt
text with fixed paths. Global alone added 386 tokens, project alone
662 and both 1,039. The skill listing added 36. These deltas include
client formatting. The probe did not show the full skill or the MCP
schemas. Keep client and gateway counts separate. No solver ran.

[0.9 cycle 5](benchmarks/GUIDANCE05.md) · Four fixed follow-ups
cost 832 request and reply tokens with line versus 3,092 with src.next.
Both arms already chose line on 16/16 eligible tasks. The candidate
sentence raised setup by four tokens and full visible exchange by
3.50% (79,655 → 82,443), with 24/24 joint passes per arm.
Free starts fell 0.71% with inconsistent block directions. No wording
change shipped.

[0.9 cycle 7](benchmarks/GUIDANCE07.md) · The global stopping rule
saved seven setup tokens per task. Full exchange fell 7.28%
(94,268 → 87,405), with 24/24 joint passes in both arms. One supplied
UUID task contributed 77% of the saving and all eight avoided calls.
On free starts A → B was 58,160 → 57,636 (−0.90%), with 33 calls
each. Sol and Astra moved in opposite directions. Charging global
text once per session gives −0.82% on free starts. Keep the original
snippet. These measurements are independent of cycle 5.

[0.9 cycle 8](benchmarks/GUIDANCE08.md) · Explicit compact arity
and focus wording changed full visible exchange from 106,984 to
106,273 tokens (−0.66%). Free starts fell 1.26% with opposite block
directions. Both arms used compact successfully on 20/20 eligible
tasks and passed 32/32 overall. The five-token reminder cost 160
setup tokens. The single rejected request and reply in A cost 56.
The largest difference came from orient terms. Keep the original text.

## Shipped behavior

### Go paths from RC2 to RC4

Replayed the **same 1,164 ordered pairs** from three Go projects against
the source tags `v0.8.0rc2` and `v0.8.0rc4`. Each question needs two or
three calls across files in the compiler graph.

| Release or checkpoint | Verified paths | Tool calls | Reply tokens | Saving vs RC2 |
| --- | ---: | ---: | ---: | ---: |
| RC2 | 0 | 3,494 | 2,142,890 | — |
| [Cycle 52](navigation/FLOWS52.md) | 979 | 2,515 | 1,189,618 | 44.49% |
| [Cycle 55](navigation/FLOWS55.md) · RC3 source | 1,105 | 2,389 | 1,044,913 | 51.24% |
| RC4 | 1,105 | 2,389 | 1,044,913 | 51.24% |

The client knew the endpoints and used compiler identities to select visible
handles. Each failed path triggered one extra inspection of both endpoints.
Better Go resolution avoided 1,105 such inspections. All 59 remaining misses
still count. RC4 verified 152/189 in Chi, 290/312 in Cobra and 663/663 in
pflag. That last project supplies over half the sample.

To reproduce, use the [cycle 52 protocol](navigation/FLOWS52.md#protocol)
and the [RC4 runner](navigation/flows52.py) with `--all`. Export each tag's
`src` separately, use the same roots and compiler manifests, then join rows
by project and ordered pair. Count only `found` as verified. Sum calls and
tokens across all rows. The [mixed Go, C# and Rust replay](navigation/FLOWS55.md)
measured a different interval, cycle 54 to 55. It saved **3.88%** across
13,033 pairs and added 551 verified paths.

### Smaller inspection replies in 0.7.0

[Packing relation sites and groups](../docs/research/inspection.md) reduced
reply tokens from 332,880 to 291,133 (**12.54%**) on 232 singles and from
248,429 to 231,846 (**6.68%**) on 77 triples. The triples also gained 183
visible relation sites and 793 source lines.

### Mixed navigation from RC4 to RC5

[Cycle 68](benchmarks/TRIAL68.md) compared the RC4 tag with the source
shipped in RC5. Across ten questions repeated twice, both versions passed
20/20 for behavior and ordered citations. Visible exchange fell from
91,505 to 81,859 tokens including server instructions and schemas per
question. First orientation replies fell 18.58% and inspection replies
fell 14.72%. The largest route supplied 52.55% of the total saving.
Compact inspection remains optional. Decode packed orientation rows
using match_fields when present.

## Navigation experiments

### Factory returns and type evidence

In the [independent v0.8.0 replay](navigation/SEMANTIC-BACKENDS.md#cheaper-control-and-context-cost),
seven known factory declarations took 8,243 reply tokens in seven default
inspections or 1,290 in eight line windows. On a separate set of twenty
internal sites, adding a proposed type fact to the use-line window cost
a median 51 more tokens. Both measurements use `o200k_base` and exclude
the preceding caller inspection. Agent choices and total task effects
remain open.

### Why the path experiment approached 48%

[Cycle 59](navigation/FALLBACK59.md#interaction-with-orientation) replayed
13,033 pairs against the same 28,003,835 reply tokens. The client knew
which handles to select. It made no discretionary follow-up reads.

| Lookup and inspection after a path miss | All reply tokens | Saving |
| --- | ---: | ---: |
| Original lookup, both source windows and one-hop sites, surrounding declarations removed | 22,929,580 | 18.12% |
| Exact names, file retry if needed, both windows | 19,818,328 | 29.23% |
| Both files known up front, both windows | 15,767,959 | 43.69% |
| Both files known up front, start window only | 14,576,341 | 47.95% |

The original 6,849 fallback inspections consumed [50.38% of all replies by
token count](navigation/MISSES56.md). Compacting those inspections saved
35.97% within that subset, yielding the first row above. On six [agent
tasks](benchmarks/TRIAL60.md), dropping the destination saved 1,219 tokens
initially. Follow-ups cost 1,205 more, leaving **14 tokens** saved.

### Repeated evidence in inspection

[Cycle 70](benchmarks/TRIAL70.md#sibling-arrays) replayed agent requests
from cycles 68–70. Source sharing saved 151 of 202,299 tokens across
127 inspections. Sharing identical ordered sibling arrays independently
saved 16,854 of 199,271 tokens (**8.46%**) across 124 ordinary replies.
That projects to **3.87%** of the recorded visible exchange if every action
stays fixed. Both projections were offline in cycle 70.
The same projections saved zero on 6,849 path fallback pairs.

[Cycle 71](benchmarks/TRIAL71.md) enabled sibling sharing locally in MCP.
The final implementation saved 16,855 tokens on the same ordinary
replies. After charging 18 extra schema tokens for each of the 96 historical
tasks, the projected visible saving is **3.47%**. In the separate live
trial, visible cost fell **3.24%** including the single-symbol control.
The source-sharing experiment remains offline.

[Cycle 72](benchmarks/TRIAL72.md#fixed-actions) tested shared lists
with free terms and voluntary batches. Replaying all 111 setup and
evidence replies saved **4.18%** including the schema. Additional agent
checks offset that saving in the live comparison below.
An [offline handle dictionary](benchmarks/TRIAL72.md#handle-dictionary)
saved another **2.40%** of historical ordinary inspections, **5.81%**
on this trial's inspection actions and **11.03%** on large same-file
batches, before any new instructions or follow-ups.

### What survived agent follow-ups

These are separate small trials. Cycles 60 and 61 count replies including
follow-ups. Cycles 62–79 also count requests and submitted answers. None
measures full session billing.

| Trial | Tokens before → after | Saving | Quality and decision |
| --- | ---: | ---: | --- |
| [60](benchmarks/TRIAL60.md) · Known names | 8,784 → 5,695 | 35.17% | Both checks passed on 5/6 → 6/6. In [61](benchmarks/TRIAL61.md), inexact names saved only 1.21%. |
| [61](benchmarks/TRIAL61.md) · Compact inspection after a miss, both windows | 26,576 → 18,802 | 29.25% | Correct routes fell from 8/8 to 7/8. Manual reads rose from 7 to 11. Keep full inspection. |
| [62](benchmarks/TRIAL62.md) · Shared fields in orientation | 33,621 → 30,700 | 8.69% | Both arms passed 14/16. Calls fell from 43 to 41. Two blocks used the same eight projects. |
| [63](benchmarks/TRIAL63.md) · Shared fields on flows | 18,637 → 20,819 | 11.71% more | Both arms passed 6/6. Two extra calls on one Rust task erased savings on five tasks. |
| [63](benchmarks/TRIAL63.md) · Numbered inspection alone | 11,616 → 11,991 | 3.23% more | Both arms passed 6/6 with seven calls. |
| [64](benchmarks/TRIAL64.md#after-a-path-miss) · Compact fallback with a call line vs full | 12,764 → 7,419 | 41.88% | Both passed 3/3. Unmarked compact passed 2/3 and cost 7,573. |
| [64](benchmarks/TRIAL64.md#choosing-an-implementation) · Qualified vs compact rows | 16,960 → 12,858 | 24.19% | Both locations correct on 4/4 in both arms. Behavioral passes fell from 4/4 to 3/4. |
| [65](benchmarks/TRIAL65.md#choice-after-a-miss) · Optional compact vs full on demand | 16,501 → 10,553 | 36.05% | Both passed 6/6 in 16 calls. Four routes used compact. Both audits stopped at the miss. |
| [65](benchmarks/TRIAL65.md#qualified-orientation-on-new-projects) · Qualified vs compact rows | 16,898 → 15,739 | 6.86% | Both passed 6/6 in 13 calls. Both targets in the first inspection rose from 5/6 to 6/6. |
| [66](benchmarks/TRIAL66.md#agent-comparison-after-a-miss) · Integrated compact vs full | 33,389 → 27,691 | 17.07% | Both passed 6/6. Calls fell from 23 to 20. The separate marked version cost 28,829 and passed 5/6. |
| [66](benchmarks/TRIAL66.md#orientation-against-the-default) · Qualified vs default rows | 29,385 → 25,913 | 11.82% | Both passed 9/9. Calls fell from 21 to 20. Excluding AsciiString leaves 4.38% savings. |
| [67](benchmarks/TRIAL67.md#voluntary-inspection) · Offering compact via the schema | 21,594 → 23,031 | 6.65% more | Both passed 6/6. No successful compact requests. Calls rose from 18 to 20. |
| [67](benchmarks/TRIAL67.md#voluntary-inspection) · Clarifying the two-symbol rule | 19,013 → 18,204 | 4.25% | Both passed 6/6. No invalid requests with revised wording. A single task drove the difference. |
| [67](benchmarks/TRIAL67.md#fresh-orientation-tasks) · Packed vs default orientation | 20,351 → 19,346 | 4.94% | Both passed 6/6. First replies fell 18.62%. One extra manual read, 13 → 14 calls. |
| [68](benchmarks/TRIAL68.md#whole-tasks) · Integrated MCP vs RC4 including schemas and server instructions | 91,505 → 81,859 | 10.54% | Both passed 20/20 on ten questions repeated twice. Calls fell 54 → 53. No manual reads. |
| [69](benchmarks/TRIAL69.md#results) · Fixed vs free first query on RC5 | 74,988 → 77,091 | 2.80% more | Both passed 16/16. Calls rose 39 → 41. The two blocks disagreed. |
| [70](benchmarks/TRIAL70.md#impact-queries) · Broad vs targeted first terms for impact | 57,323 → 53,225 | 7.15% | Both passed 12/12. Calls fell 34 → 28. Excluding Click left 0.14% savings. |
| [71](benchmarks/TRIAL71.md#agent-comparison) · Shared sibling arrays vs RC5 | 67,003 → 64,834 | 3.24% | Both passed 16/16. Calls rose 30 → 32 on the single-symbol control. Sharing cases alone saved 6.47% at 26 calls per arm. |
| [72](benchmarks/TRIAL72.md#mixed-tasks) · Voluntary batching vs RC5 | 68,421 → 69,994 | 2.30% more | Both passed 16/16. Calls rose 38 → 41. Both blocks used additional checks on Serilog. |
| [73](benchmarks/TRIAL73.md#verification-pairs) · Compact vs full second inspection | 49,605 → 45,200 | 8.88% | Both passed 12/12 at 26 calls. Verification replies alone saved 28.69%. The second pair and mode were assigned. |
| [74](benchmarks/TRIAL74.md#overload-navigation) · Dotted suffix ranking with exact matches retained | 72,125 → 65,839 | 8.72% | Both passed 12/12. Calls fell 42 → 35. Two NodaTime tasks drove the saving. |
| [74](benchmarks/TRIAL74.md#voluntary-compact-inspection) · Voluntary compact follow-ups | 70,324 → 68,163 | 3.07% | Both passed 16/16 at 40 calls. Eight attempts used compact with the new description. Final whitespace normalization saves three more tokens per setup. |
| [75](benchmarks/TRIAL75.md#free-queries) · Combined cycle 74 changes with free terms | 99,713 → 101,519 | 1.81% more | Both passed 20/20. Calls fell 59 → 56. Both repeated orientation 8 times. |
| [75](benchmarks/TRIAL75.md#compact-pairs) · Replace source focus with compact on 12 pairs | 14,767 → 9,768 | 33.85% | Fixed inspection replies only. Source and relations matched. Hierarchy handles disappeared. No blind quality result for this substitution. |
| [76](benchmarks/TRIAL76.md#results) · Randomized explicit compact guidance | 91,889 → 95,154 | 3.55% more | 24/24 → 23/24. Calls rose 38 → 42. Token delta inconclusive (p = 0.425). Keep existing wording. |
| [76](benchmarks/TRIAL76.md#three-symbols) · Compact triples | 74,306 → 54,949 | 26.05% | Fixed replies on 40 calls. All sources and relations matched. Separate sibling controls need full replies. Offline only. |
| [77](benchmarks/TRIAL77.md#agent-results) · Sol, voluntary compact triples | 42,636 → 40,596 | 4.78% | 10/10 each. Calls fell 22 → 20. Excluding two tasks with rejected baseline requests leaves 1.85%. |
| [77](benchmarks/TRIAL77.md#agent-results) · Astra, voluntary compact triples | 38,806 → 35,686 | 8.04% | 10/10 each. Calls rose 18 → 19 with an extra read of constants. Adopted as opt-in. |
| [77](benchmarks/TRIAL77.md#replay-checks) · Triple replay | 119,481 → 89,676 | 24.95% | Reply tokens on 66 fixed requests. Source and relation groups matched. |
| [78](benchmarks/TRIAL78.md#agent-results) · Sol, declaration evidence | 34,149 → 28,852 | 15.51% | 10/10 each. Calls fell 18 → 13. Six tasks asked for declaration sites. Controls cost 1.31% more. Offline only. |
| [78](benchmarks/TRIAL78.md#agent-results) · Astra, declaration evidence | 31,728 → 28,511 | 10.14% | 10/10 each. Calls fell 20 → 13. Excluding pairs with baseline errors leaves 6.51% savings. Controls cost 1.32% more. |
| [78](benchmarks/TRIAL78.md#cpu-and-preparation) · Fixed replay | 234,236 → 235,092 | −0.37% | Reply tokens on 174 prior inspections. Added source on 20. On-demand CPU overhead remains high. |
| [79](benchmarks/TRIAL79.md#agent-results) · Sol, free starts | 21,092 → 21,508 | −1.97% | 6/6 each. Calls rose 12 → 13. Both requested declarations already selected in triples. |
| [79](benchmarks/TRIAL79.md#agent-results) · Astra, free starts | 19,572 → 20,790 | −6.22% | 6/6 each. Calls rose 12 → 13. No added row cited. Keep declaration projection offline. |

[Cycle 61's offline exact page](benchmarks/TRIAL61.md#mechanical-control-for-names)
saved **45.71%** on 2,045 whole names under the Complete policy. It hid
10 previously visible targets on prefixes and six on case changes.
[Cycle 62's shared fields](navigation/ORIENT62.md) saved **16.93%** on
6,135 first replies. All reconstructed exactly. [Cycle 63](benchmarks/TRIAL63.md#spend-the-space-on-disambiguation)
spent some of the freed space on qualified names for same-file collisions
and still saved **14.44%** on the same probes. In cycle 64, agents selected both desired targets
on the first inspection in 4/4 qualified and 3/4 compact trials.

### Adoption decisions

Automatic fallback [breaks even](benchmarks/TRIAL64.md#should-every-miss-return-evidence)
only if it replaces more than **64.55% of full inspection token volume**
in the frozen workload before follow-ups. A bare miss costs far less
when the client stops. [Cycle 65](benchmarks/TRIAL65.md#choice-after-a-miss)
displaced 71.94% on six selected tasks. Compact on demand still cost
2,357 fewer reply tokens than automatic inclusion, at the cost of four
requests. Use the integrated compact option for two endpoint inspections
when structural neighbors are unnecessary. On six new questions, a
separate line increased cost by 4.11% compared with compact. The
[strict filter](benchmarks/TRIAL66.md#independent-candidate-check) covered
only seven distinct locations across three new projects.

Qualified orientation improved first selection from 8/9 to 9/9 in
cycle 66. Both arms selected the right symbols first in all six new tasks
in cycle 67. The [integrated projection](benchmarks/TRIAL67.md#engine-replay)
adds 1.33% median paired CPU and keeps the original core format by default.
The [combined trial](benchmarks/TRIAL68.md#where-the-savings-came-from)
saved 15.80% on evidence alone. Three of four route recoveries used
compact on the candidate. In [cycle 69](benchmarks/TRIAL69.md), free
first terms shrank initial replies 8.84% but increased inspection replies
9.03%. Each of four repeated orientations yielded new handles used next.
Compare exact locations, behavior, incorrect confident answers,
manual reads and total input. Report costs per correct answer alongside
failure counts. A missing call location and a wrong target have different
consequences. Keep stale or ambiguous handles fail-closed in every option.

### Other proposals

- [Nearest siblings](ROADMAP.md#sibling-pilot) saved 11.8–20.3% on inspection
  replies. The [import check](context/STATUS.md#cycle-1) lost all four targets.
- [Integer handles](context/STATUS.md#cycle-5) saved 22.0% on arguments and
  replies. Mixing sessions could select another symbol. Embedding the session
  in each selector reduced the saving to 3.4%.
- [Git review](navigation/DIFF42.md) saved 26.1% across 14 simulations and
  46.0% on one large review. These estimates use characters divided by four.
