# Cycle 73 · Verification pairs, qualified names and inspection CPU

Base `3b1963d`. Ship the byte-preserving budget optimization locally.
Document compact verification for known pairs. Keep ranking changes
offline pending a guard for displaced exact evidence and a blinded trial.

## Verification pairs

Four isolated `gpt-6.2-sol` high sessions answered [six questions](trial73.py)
each. Two revisit the Serilog and NodaTime checks from cycle 72.
Four exercise HTTPX, Go UUID, Rust base64 and Click. Both arms received
the same initial inspection, question, instructions and schemas. The
second inspection supplied the same two additional handles with either
default mode or `mode="compact"`. Agents could then make up to five more
calls. Sessions a and b alternated assignments. Sessions c and d reversed
them. A separate `gpt-6.1-terra` xhigh judge scored anonymous facts
against the [key](TRIAL73_KEY.md). The runner scored ordered sites.

| Both blocks | Full | Compact |
| --- | ---: | ---: |
| Facts and all locations correct | 12/12 | 12/12 |
| Evidence calls | 26 | 26 |
| Manual reads / invalid requests | 0 / 0 | 0 / 0 |
| Initial reply including setup | 31,874 | 31,874 |
| Verification replies | 15,502 | 11,054 |
| Further replies | 510 | 510 |
| Requests | 664 | 736 |
| Answers | 1,055 | 1,026 |
| **Total visible tokens** | **49,605** | **45,200** |

The verification replies saved **28.69%**. The full exchange saved
**8.88%**, with 8.97% in block one and 8.79% in block two. Every
question got cheaper. Click needed one continuation in every attempt.
All 72 submitted lines were visible in the returned source and matched
the frozen files. All 52 calls replayed exactly after the engine change.

| Task | Full exchange | Compact exchange | Calls per arm |
| --- | ---: | ---: | ---: |
| Serilog stack restoration | 9,127 | 8,725 | 4 |
| NodaTime tick conversion | 9,122 | 8,371 | 4 |
| HTTPX redirect status | 8,297 | 7,579 | 4 |
| UUID read failure | 6,655 | 6,458 | 4 |
| base64 error chaining | 6,988 | 5,745 | 4 |
| Click forwarding | 9,416 | 8,322 | 6 |

This estimates the cost of checking an already selected pair. It says
nothing about voluntary adoption or an agent's ability to locate those
handles. Both formats retain source and one-hop relations. Compact
omits surrounding declarations. Keep the default and managed instructions
unchanged. [Tool documentation](../../docs/tools.md#synapse_inspect)
now mentions the optional use case.

## Qualified names

The NodaTime index stores both overloads as `NodaTime.Duration.FromTicks`.
A search for `Duration.FromTicks` retrieves them as substring matches.
Other terms match declarations exactly, and `Duration.cs` contributes
path evidence only to the file's representative declaration. At equal
term count, exact matches and prefixes rank above substrings.

[Offline probe](../navigation/qualified73.py) gives a case-sensitive
dotted suffix starting at a segment boundary the same sorting tier as
an exact match. It leaves match labels, retrieval, term counts and
budget unchanged. Both FromTicks overloads reached the main list on
1/4 → 4/4 original searches and the main or weak list on 2/4 → 4/4.
Across all 101 explicit orient actions from cycles 69–72, 11 replies
changed. The new ranking added four later-inspected handle occurrences
to visible results and removed none of the later-inspected ones.

The stress sample groups two to six production methods by file and
qualified name. Each query supplies the last two name segments, the
filename and up to four competing terms from that project. A hit
requires **every overload** in the group. The main list has up to 12
entries. The weak list adds up to eight, subject to the budget.

| C# groups | Main before | Main after | Either list before | Either list after |
| --- | ---: | ---: | ---: | ---: |
| FluentValidation, 72 | 5 | 72 | 6 | 72 |
| NodaTime, 127 | 1 | 127 | 1 | 127 |
| Serilog, 44 | 2 | 44 | 43 | 44 |
| **All 243** | **8** | **243** | **50** | **243** |

Replaying the same queries with full names or bare names left membership
unchanged in all 486 controls. Full names returned all overloads in the
main list on 243/243, bare names on 134/243. The deliberately competitive
queries measure a failure mode. They do not estimate traffic frequency.

**Cost to other terms.** Across the 243 suffix probes, 475 previously
top-ranked exact rows left the main list. All but one remained visible
in weak results. With `YearMonthDayCalculator.GetYearMonthDay` the
exact FromNanoseconds at Duration.cs line 1155 disappeared entirely.
This makes promotion unsafe to ship on recall alone.

An offline size check on that case found spare capacity after packing.
The new reply used 2,769 of 3,200 characters. Taking the rows selected
at an internal budget of 850, restoring the published 800 and recalculating
the estimate yielded 2,991 characters including both missing rows.
This suggests checking the packed size before dropping exact evidence.
No public budget or ranking changed.

## Engine replay

For unresolved hypotheses and neutral reference groups, serialize the
removed evidence with a temporary file table to bound how much the full
reply can shrink. Include every referenced path even if it stays in use.
The hypothesis bound includes the site header. Neutral groups keep at
least one entry and the wrapper covers a possible digit lost from the
returned count. Omission counters only grow. Skip intermediate renders
only when the bound still leaves the fresh response over budget.

A path removal can renumber every file index. With at most ten paths
each index remains one digit. Above ten paths use the ordinary check
after each relation drop. Always check the accepted wire string.
Caller and callee selection is unchanged.

| Warm sample | Requests | CPU change | Cycle 72 p95 | Cycle 73 p95 |
| --- | ---: | ---: | ---: | ---: |
| Same file, 3 symbols | 60 | +2.48% | 3.394 ms | 3.470 ms |
| Same file, 5 symbols | 60 | −6.80% | 5.366 ms | 4.706 ms |
| Same file, 8 symbols | 60 | −25.12% | 12.340 ms | 9.001 ms |
| Same file, combined | 180 | −14.25% | 7.947 ms | 6.109 ms |
| Historical agent requests | 124 | −0.63% | 1.750 ms | 1.589 ms |
| Container pairs, every 15th | 1,062 | −0.10% | 3.593 ms | 3.982 ms |
| Path fallback, every 10th | 685 | +0.74% | 2.373 ms | 2.393 ms |

Use the [cycle 72 workloads and timing protocol](TRIAL72.md#engine-replay).
All 23,695 raw replies matched cycle 72 byte for byte and met their
character limits. Tests compare against ordinary rendering with ten and
eleven file paths, escaped names and seven budgets.
Across the 60 eight-symbol requests, full budget serializations fell
824 → 430 and intermediate characters fell 9,952,179 → 4,646,170.
Both arms dropped 243 hypotheses and 218 neutral groups. These counts
exclude the short bound calculations. CPU includes them. Benefits
concentrate in oversized batches. Small requests and container-pair
p95 warrant monitoring. Host load varied between passes.

## Reproduce

Use the [cycle 70 roots](TRIAL70.md#reproduce) and frozen indexes with
the [Codex protocol](CODEX_AB.md). Python 3.14.4, tiktoken 0.14.0,
o200k_base. The gateway runs real tools against prepared indexes.
Count the canonical show wrapper with initial evidence, the actual
verification request including its mode, all replies, further requests
and submitted answers once. Exclude shell wrappers, private reasoning,
solver setup, grading and client replay. Billing was unavailable.

```sh
python -m research.benchmarks.trial73 .ai/batch prepare .ai/roots.json
TRIAL73_INPUTS="$PWD/.ai/batch" python -m pytest -q research/benchmarks/test_trial73.py
python -m research.benchmarks.trial73 .ai/batch a 1 show
python -m research.benchmarks.trial73 .ai/batch a 1 verify
# Finish each task with answer. Run all four sessions before grading.
python -m research.benchmarks.trial73 .ai/batch blind
# Have the independent judge write scores.jsonl.
python -m research.benchmarks.trial73 .ai/batch join > .ai/joined
python -m research.navigation.qualified73 .ai/roots.json
```
