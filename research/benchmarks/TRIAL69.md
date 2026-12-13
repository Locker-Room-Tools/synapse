# Cycle 69 · Choosing the first query on RC5

Baseline `75b50ef` ([RC5](https://github.com/Locker-Room-Tools/synapse/releases/tag/v0.8.0rc5)).
**Inconclusive on cost.** With self-selected terms, the first reply
was 8.84% smaller but the whole exchange cost 2.80% more. The direction
reversed between blocks. Keep the existing guidance. Four follow-up
orientations all returned new handles used immediately.

## Results

| Across two blocks | Fixed terms | Free choice |
| --- | ---: | ---: |
| Correct behavior and ordered citations | 16/16 | 16/16 |
| Required source sites shown | 38/38 | 38/38 |
| Evidence calls | 39 | 41 |
| Initial orient / further orient / inspect | 16 / 2 / 21 | 16 / 2 / 23 |
| Read fallback / errors / compact | 0 / 0 / 0 | 0 / 0 / 0 |
| First orient replies | 13,482 | 12,290 |
| Further orient replies | 557 | 830 |
| Inspect replies | 35,178 | 38,355 |
| Setup replies | 22,918 | 22,618 |
| Requests / all replies / answers | 1,688 / 72,135 / 1,165 | 1,783 / 74,093 / 1,215 |
| **Visible exchange** | **74,988** | **77,091** |
| Without the fixed terms prompt field | 74,688 | 77,091 |

Removing the extra 300 setup tokens increases the free-choice premium to
3.22%. The first block cost 38,694 → 37,637 (−2.73%), the second
36,294 → 39,454 (+8.71%). Omitting pflag leaves 67,944 → 67,873 (−0.10%).
The two blocks repeat the same eight questions. All 80 evidence calls
and 32 setup replies replayed exactly.

| Project | Fixed tokens | Free tokens | Evidence calls |
| --- | ---: | ---: | ---: |
| Click | 7,001 | 6,897 | 4 → 4 |
| UUID | 6,217 | 6,084 | 4 → 4 |
| http | 12,534 | 12,519 | 6 → 6 |
| Serilog | 9,821 | 10,252 | 5 → 7 |
| HTTPX | 8,899 | 8,854 | 4 → 4 |
| pflag | 7,044 | 9,218 | 4 → 6 |
| base64 | 9,151 | 10,637 | 4 → 4 |
| NodaTime | 14,321 | 12,630 | 8 → 6 |

## What the extra calls did

On pflag one free query missed CountVarP. The first inspection included
both long and short flag parsers. It cost 2,731 reply tokens compared
with 1,060 for CountVarP and countValue.Set together. The second orient
found the registration method and the next inspection confirmed the
implicit value. This one task explains the aggregate difference.

On NodaTime both free starts named MinMilliseconds and MaxMilliseconds.
Each fixed start needed another orientation to obtain both handles.
On Serilog a free solver searched for NoPropertyValues after seeing the
forwarding call. Across four retries, six previously unseen handles
were returned and inspected next. Neither group repeated physical source
across calls. Each made six requests after all citation lines appeared.
The http byte checks, for instance, still required reading both predicates
to distinguish tab from 0x80.

## Nested source in one inspection

A free base64 inspection in session b requested decode_slice,
decode_slice_unchecked and the latter's inner function together. Lines
398–415 in src/engine/mod.rs appeared verbatim inside lines 378–417
and separately. This was the only strictly contained verbatim slice.
The [analysis](trial69.py) counts this separately from cross-call overlap.

Replaying the same source-focused request without the last handle
preserved both outer source objects exactly and reproduced the fixed
session a reply. Reply cost fell 3,248 → 2,435 and the request saved
16 tokens. The quoted duplicate text alone cost 156 tokens. Dropping
the whole endpoint also removes its definition and relations. The
813-token difference is not a forecast for source deduplication.

Measure containment on a larger sample before changing the wire format.
Require exact reconstruction, intact relation sites and explicit coverage
for truncated or unavailable parents. No shipping behavior changed.

## Design

Use [eight new questions](trial69.py) across four languages, two projects
each. All solvers use RC5 on the same frozen indexes. Both groups see
the server instructions, the two real default tool schemas and the same
question before making a request. Only the fixed group receives the
required terms. Those terms were chosen with knowledge of the source.
The free group supplies its own first query. Both groups must issue the
first orient explicitly. Later choices are unrestricted within the cap.

Four fresh `gpt-6.2-sol` high sessions each solve tasks 1–8 once. Assignment
alternates by task and reverses in the second block. Solvers can tell
whether terms were supplied. A separate `gpt-6.1-terra` xhigh judge sees
only shuffled facts, questions and the [behavior key](TRIAL69_KEY.md).
The runner checks ordered file and line citations independently. A pass
requires both. All calls replay against FastMCP before scoring.

Count canonical gateway requests, replies and submitted answers once
with tiktoken 0.14.0 o200k_base. Include the setup exchange per task
but count only orient, inspect and read as evidence calls. Exclude shell
wrappers, solver instructions, reasoning, history replay and judging.
The adjusted comparison removes the extra JSON field supplying fixed
terms. Both groups still pay for sending their own orientation request.
Model billing was unavailable. Repeated lines count physical source
overlap across calls. Seeing every required line does not guarantee
that all behavior questions have been answered.

## Reproduce

Use the [cycle 68 protocol](TRIAL68.md#reproduce) for Click, UUID, Serilog,
HTTPX, pflag, base64 and NodaTime. Add the unpacked http 1.5.0 crate as
`http-1.5.0`. Set SYNAPSE_DATA_DIR to an isolated cache, index all roots
and use a JSON map of project keys to absolute paths. Run the trial62
through trial69 tests and test_orient62 before collecting answers.

```sh
python -m research.benchmarks.trial69 .ai/batch prepare .ai/roots.json
python -m research.benchmarks.trial69 .ai/batch a 1 show
# Complete sessions a through d before blinding.
python -m research.benchmarks.trial69 .ai/batch blind
# Score judge.jsonl into scores.jsonl before joining.
python -m research.benchmarks.trial69 .ai/batch join > .ai/joined
```

Use one gateway command per call. Allow six evidence requests including
the initial orient. Pass orient and inspect a single JSON argument matching
the schema. If required_terms appears, use it verbatim as the only terms
argument of the first orient. Otherwise choose the terms independently.
Allow read with a relative path, first line and count up to 60. Submit
an answer with exactly the requested physical sites in order and a brief
fact covering every behavioral part. See the [Codex protocol](CODEX_AB.md)
for the scoring file format and controls.
