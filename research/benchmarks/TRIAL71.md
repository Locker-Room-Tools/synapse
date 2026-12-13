# Cycle 71 · Sharing sibling arrays inside one inspection

Compared RC5 (`75b50ef`) with a candidate based on `7a691e1`. **Enable
sharing in MCP.** The default core request keeps inline lists. After
budget trimming and class peer selection, a repeated ordered list in
the same file becomes `{"from":i}`. The zero-based position refers to an
earlier inline list in the returned symbols array. Counts of omitted
siblings belong to the individual symbol. No references cross replies.

## Agent comparison

Four fresh `gpt-6.2-sol` high sessions each solved [eight questions](trial71.py).
The first pair alternated arms and the second reversed the assignment.
Seven questions per block exercised repeated lists. Two used the second
symbol as the owner. One returned to the first file after a symbol from
another file. The last question was a single-symbol control. The first
call supplied a structure-focused inspection plus server instructions
and both real MCP schemas. Follow-ups were voluntary. An independent
`gpt-6.1-terra` xhigh judge scored shuffled facts using the [key](TRIAL71_KEY.md).
The runner checked exact ordered coordinates separately.

| Across both blocks | RC5 | Shared |
| --- | ---: | ---: |
| Correct behavior and citations | 16/16 | 16/16 |
| First inspection evidence | 29,962 | 26,452 |
| Tool schemas per question | 716 | 734 |
| Initial reply including setup | 52,618 | 49,396 |
| Follow-up replies | 12,826 | 13,805 |
| Requests | 466 | 551 |
| Submitted answers | 1,093 | 1,082 |
| **Visible exchange** | **67,003** | **64,834** |
| Calls including initial inspections | 30 | 32 |
| Manual reads / invalid requests | 0 / 0 | 0 / 0 |

Visible tokens fell **3.24%** including the 18-token instruction cost
per question. Block one saved 5.64% and block two saved 0.83%. The
14 attempts per arm with sharing available saved **6.47%** overall
(59,295 → 55,461) with 26 calls per arm. The scenarios deliberately
favor repeated lists. These figures do not predict general session cost.

| Question | RC5 | Shared | Calls |
| --- | ---: | ---: | ---: |
| Click · context traversal | 7,483 | 6,928 | 4 → 4 |
| HTTPX · duplicate values | 9,167 | 8,592 | 4 → 4 |
| base64 · sink and metadata | 9,538 | 9,011 | 4 → 4 |
| dotenv · invalid lines | 7,589 | 7,058 | 4 → 4 |
| Click · prefix handling | 10,688 | 10,155 | 4 → 4 |
| HTTPX · origin comparison | 9,829 | 8,725 | 4 → 4 |
| UUID · failure propagation | 5,001 | 4,992 | 2 → 2 |
| NodaTime · single-symbol control | 7,708 | 9,373 | 4 → 6 |

The extra calls came from NodaTime in session d. All four agents read
FromUntrustedDuration. One also oriented on day limits and inspected
MinDays and MaxDays. The initial control evidence was identical and
had no shared array. Include both calls in the overall cost. With
actions fixed, replaying all 62 replies under both versions costs
132,722 → 124,871 tokens including setup (5.92% less).

## Engine replay

The first implementation reparsed the final JSON and serialized the
whole reply twice when replacing lists. A pilot on the 124 recorded
requests measured 3.97% median additional CPU against inline mode.
The integrated implementation reuses the accepted projection and
accounts for replaced field lengths before one final serialization.
This preserves the original selection and avoids an extra parse for
ordinary class peers.

| Warm sample | Requests | Shared | CPU change | RC5 p95 | Shared p95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Cycles 68–70, ordinary agent inspections | 124 | 64 | +0.17% | 1.571 ms | 1.647 ms |
| Parent and member, every 15th | 1,062 | 792 | +1.63% | 3.240 ms | 3.392 ms |
| Path fallback, every 10th | 685 | 0 | −0.90% | 2.199 ms | 2.313 ms |

Compare separate persistent Python processes on the same frozen indexes.
Reverse which version runs first per request and per pass. Discard one
warm pass. Use 11 measured passes on agent traces and five on each larger
sample. Time inspect_symbols only, using process_time_ns and perf_counter_ns.
Report median paired changes of total CPU and medians of per-pass wall
p95. Host load varied. The small CPU differences and higher p95 warrant
monitoring. These exclude transport, readiness and inference.

The 124 ordinary inspections cost 199,271 → 182,416 tokens (**8.46%**).
Charging the additional schema instruction once for each of the 96
historical tasks leaves a projected 15,127 tokens saved out of 435,991
(**3.47%**) if all actions stay fixed. The historical pool includes both
arms of prior trials. Actual savings depend on query mix and schema reuse.

## Integrity checks

The [cycle 70 inputs](TRIAL70.md#reproduce) comprise 15,930 direct
container pairs, 6,849 ordered fallback pairs and the 124 ordinary
agent calls. Compare every reply before and after sharing. Require
byte stability when there is no reference. Otherwise expand the lists
with [restore_siblings](../navigation/overlap70.py), restore the original
budget estimate and require identical serialized JSON. Check the character
cap independently. All 6,849 fallback replies remained identical. The
container pairs reused 11,837 lists. Tests cover interleaved files,
missing handles, unavailable source, omitted counts, reordered requests,
partial lists, escaping and an estimate crossing a digit boundary.

All 62 original calls replayed exactly before judging. A subsequent
correction accounts for the estimate itself losing a digit. In the final
replay, only session d's last control follow-up changed. Its estimate
fell from 845 to 844 with identical evidence and the same 1,277
o200k_base tokens. This fixes a one-unit overestimate found on 70
container pairs.

## Reproduce

Use the [cycle 70 roots](TRIAL70.md#reproduce), Python 3.14 and
tiktoken 0.14.0 with o200k_base. Index each root in an isolated
SYNAPSE_DATA_DIR. The inherited cycle 68 worker names its baseline
environment variable RC4_SRC. For this trial set it to the absolute
**RC5** src directory. Use the same interpreter for both arms.

```sh
python -m research.benchmarks.trial71 .ai/batch prepare .ai/roots.json
TRIAL71_INPUTS="$PWD/.ai/batch" python -m pytest -q research/benchmarks/test_trial71.py
python -m research.benchmarks.trial71 .ai/batch a 1 show
# Complete sessions a through d before blinding.
python -m research.benchmarks.trial71 .ai/batch blind
# Score the anonymous facts in judge.jsonl into scores.jsonl.
python -m research.benchmarks.trial71 .ai/batch join > .ai/joined
```

Follow the [Codex protocol](CODEX_AB.md). Begin with one show. Positions
in questions count from one within the initial list. Use up to six
further calls with JSON arguments for inspect or orient, or read with a
relative path, first line and count up to 60. Submit only the requested
physical sites in order and a brief fact. Sum canonical gateway requests,
replies and answers once. Exclude shell wrappers, private reasoning,
solver setup, grading and client history replay. Billing was unavailable.
