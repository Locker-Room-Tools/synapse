# 0.9 cycle 7 · Stopping after sufficient evidence

## Decision

**Keep the v0.8.0 global snippet.** B cut overall visible exchange by
7.28% and eliminated eight calls on one already-answered question.
That question accounted for 5,294 of the 6,863 tokens saved (77%).
On the primary free starts B saved 0.90% with no change in call count.
Both models reversed direction between blocks. Neither the 5–15%
general adoption target nor the frozen consistency criterion is met.

All 48 submissions passed independent blind behavior grading and
exact ordered location checks. Each arm exposed 56/56 required sites
in physical source. The lines matched the frozen files. Every
gateway reply replayed byte for byte. Only judge identifiers and
packet presentation used the existing blind shuffle.

| Solver and start | A tokens | B tokens | Change | A → B calls |
| --- | ---: | ---: | ---: | ---: |
| Sol, free | 30,297 | 28,659 | −5.41% | 17 → 17 |
| Sol, supplied | 17,085 | 14,886 | −12.87% | 6 → 3 |
| Sol, all | 47,382 | 43,545 | −8.10% | 23 → 20 |
| Astra, free | 27,863 | 28,977 | +4.00% | 16 → 16 |
| Astra, supplied | 19,023 | 14,883 | −21.76% | 8 → 3 |
| Astra, all | 46,886 | 43,860 | −6.45% | 24 → 19 |
| Both, free | 58,160 | 57,636 | −0.90% | 33 → 33 |
| Both, supplied | 36,108 | 29,769 | −17.56% | 14 → 6 |
| Both, all | 94,268 | 87,405 | −7.28% | 47 → 39 |

## Why the aggregate moved

| Task, both blocks | Sol A → B | Astra A → B |
| --- | ---: | ---: |
| 1 Serilog delegations | 7,898 → 7,686 | 7,583 → 7,883 |
| 2 pflag type mismatch | 7,912 → 7,614 | 7,664 → 7,656 |
| 3 Click stream openers | 6,811 → 6,408 | 6,283 → 6,576 |
| 4 HTTPX redirects | 7,676 → 6,951 | 6,333 → 6,862 |
| 5 UUID reader, sufficient | 8,259 → 6,012 | 9,053 → 6,006 |
| 6 HTTPX cache, incomplete | 8,826 → 8,874 | 9,970 → 8,877 |

- **Free starts.** Every solver used one orient and one successful
  inspection per task. No call followed exposure of all requested sites.
  Sol used ordinary inspection throughout a and compact in b. Astra
  used compact throughout a and ordinary inspection on 1–3 in b.
  Reply size varied with mode and selection. Sol's free-start changes
  were −12.76% in a/b and +2.90% in c/d. Astra's were +9.20% and
  −1.15%. Removing the largest saving per model leaves Sol at −4.04%
  without redirects and Astra at +5.55% without pflag. Removing pflag
  from the pooled free starts leaves −0.51%.
- **Enough evidence.** On UUID, 0/4 A sessions and 4/4 B sessions
  stopped immediately. A always oriented and inspected again to
  establish the reader's initial value or how it could be replaced.
  That extra information was correct. The question only needed the
  expression passed, failure return and ordering of version assignment.
  Without UUID, cost falls 2.04% (76,956 → 75,387) with 39 calls in
  each arm. Check the effect on new complete and incomplete contexts
  across projects before attributing it to a general stopping rule.
- **Missing evidence.** All eight HTTPX cache answers opened the
  iterator implementation. Neither arm stopped prematurely. Astra A
  twice searched again and included the already supplied read method
  in a batch. Across both supplied tasks Astra A reread 46 physical
  lines, 32 on UUID and 14 on HTTPX. No other session repeated source.
  No identical request recurred within a task. No manual reads were
  used. Grep was unavailable.
- **Parameter errors.** A failed on 1/18 compact attempts and B on
  3/16. One Sol attempt per arm combined compact and source focus
  on Serilog. On HTTPX cache, one Sol and one Astra B session tried
  compact with just one handle. All recovered. Test the constraint
  separately from global advice and track successful batches too.

## Cost breakdown

| Tokens | Sol A | Sol B | Astra A | Astra B |
| --- | ---: | ---: | ---: | ---: |
| Setup | 26,216 | 26,132 | 26,216 | 26,132 |
| Requests including show | 976 | 859 | 1,037 | 781 |
| Of which evidence requests | 940 | 823 | 1,001 | 745 |
| Evidence replies | 19,199 | 15,569 | 18,707 | 16,029 |
| Answers | 991 | 985 | 926 | 918 |

Setup saved 168 tokens across 24 tasks. Charging the global field
only once per six-task session instead gives 86,488 → 79,765 (−7.77%).
For the first four tasks only, the same accounting gives
53,492 → 53,052 (−0.82%). These are fixed-trajectory estimates.
Actual delivery frequency may affect behavior too.

| Median seconds from show | First required source A → B | Submission A → B |
| --- | ---: | ---: |
| Sol, free | 7.49 → 7.53 | 12.06 → 11.80 |
| Sol, supplied | 0.24 → 0.24 | 10.44 → 7.26 |
| Astra, free | 8.78 → 8.44 | 13.96 → 13.08 |
| Astra, supplied | 0.24 → 0.25 | 13.79 → 7.29 |

## Frozen comparison

Use v0.8.0 core, MCP and global text in A. In B replace only the
closing passage about reusing source and closing gaps with the
[short stopping rule](guidance07.py). Keep project and skill text
out of both gateway setups. Check exact global text in fresh Codex
prompt inputs separately and deliver it in each solver's show response.
Keep the same arm for all six questions in one solver context to
avoid carrying a competing global rule across tasks. Fixed paired
sessions a/b then c/d reverse arm order (AB then BA) per model.
No task or run randomization. Follow the [blind protocol](CODEX_AB.md)
for independent grading and evidence checks.

Use gpt-6.2-sol and gpt-6.2-astra at high effort in fresh contexts,
gpt-6.1-terra at xhigh as judge. Run tasks 1–6 in order, one show,
up to six evidence requests, one answer. Primary tasks 1–4 start
free. On 5 the two supplied functions suffice. On 6 the second
implementation is still needed. Require exact ordered locations,
visible physical evidence and correct behavior. Compare redundant
requests after all sites, repeated lines, errors, calls, reads and
time to first required source and submission. Use full visible
exchange including setup as in [cycle 5](GUIDANCE05.md#accounting).
Adopt only on consistent free-start savings across models and blocks,
preserved quality and no extra calls. Check sensitivity to the largest
saving and the effect of charging global text once per session.

## Delivery and accounting

In temporary homes, `codex debug prompt-input test` (CLI 0.177.4)
showed the exact assigned text once and no competing paragraph.
Comparing with an empty global file configuration in each home,
normalizing the home path as in [cycle 4](../GUIDANCE-0.9-04.md),
the marginal costs were 386 and 378 o200k_base tokens. The snippets
alone cost 372 and 364. This local prompt check cannot establish what
a live client caches or what the model provider bills.

The [gateway](guidance07.py) emulated global delivery as a field
in show. Both arms used identical server instructions, tool schemas
and indexed source. No project snippet or skill body was injected by
the gateway. A serialized setup without question or supplied evidence
cost 1,783 tokens in A and 1,776 in B. Removing just the global field
left 1,394 in each. The model also sees the shared solver protocol and
runtime context. The experiment measures explicit exposure in that environment.
Users' installed configurations were unchanged.

Use tiktoken 0.14.0 with o200k_base. Charge show requests, setup with
question and supplied evidence, all evidence requests and replies,
including errors, and submitted answers once. Exclude shell framing,
solver protocol, hidden reasoning, replayed history, receipts and
judge traffic. Timing spans the first show entry to receipt of the
first required physical source line and to recording the answer.
This includes process launch and pauses between requests. Parallel
sessions and client load varied. Do not interpret these times as
engine latency. Repeated tasks are paired checks on five projects.

## Reproduce

Use the [cycle 5 roots and indexes](GUIDANCE05.md#reproduce) for
Serilog 4.2.0, pflag 1.0.10, Click 8.4.1, HTTPX 0.28.1 and UUID 1.6.0.
All paths below are relative to the worktree. The client probe runs
only if Codex is available. Verify it ran before collecting answers.

```sh
umask 077
export SYNAPSE_DATA_DIR="$PWD/.ai/cycle05/data" SYNAPSE_SHARED_WATCH=0
export GUIDANCE05_ROOTS="$PWD/.ai/cycle05/roots.json"
mkdir -p .ai/cycle07
uv run --offline --no-sync --with tiktoken==0.14.0 python -m pytest -qs \
  research/benchmarks/test_guidance07.py research/benchmarks/test_guidance05.py \
  research/benchmarks/test_trial62.py research/benchmarks/test_trial68.py
for model in sol astra; do
  .venv/bin/python -m research.benchmarks.guidance07 ".ai/cycle07/$model" prepare "$GUIDANCE05_ROOTS"
done
```

Give each fresh solver the same instructions. Use only its assigned
gateway, one invocation per tool call. Use the global instructions
and MCP contract in show. Run the following command with the assigned
model, session and task number.

```sh
.venv/bin/python -m research.benchmarks.guidance07 ".ai/cycle07/$model" "$session" "$task" show
```

Replace show with `orient JSON`, `inspect JSON` (omit preview and
workspace_path), `read FILE FIRST COUNT` (relative file, 1-based, at
most 60 lines) or `answer JSON`. Interpret match_fields in order.
Submit ordered physical sites and a concise fact as in the
[solver protocol](CODEX_AB.md#run-the-solvers). Require Recorded.

```sh
for model in sol astra; do
  uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.benchmarks.guidance07 \
    ".ai/cycle07/$model" blind
done
```

Give the isolated judge both anonymous judge.jsonl files and the
[behavior key](GUIDANCE07_KEY.md) only. Write one boolean verdict
per ID to the corresponding scores.jsonl. After all verdicts, run

```sh
uv run --offline --no-sync --with tiktoken==0.14.0 python - <<'PY' >.ai/cycle07/results.jsonl
import json
from contextlib import ExitStack
from pathlib import Path
from research.benchmarks.guidance07 import TASKS, experiment
from research.benchmarks.measure05 import measure
from research.benchmarks.trial import wire
from research.benchmarks.trial62 import join

with ExitStack() as stack:
    trial = experiment(stack)
    for model in ("sol", "astra"):
        base = Path(".ai/cycle07") / model
        for row in join(base, trial):
            print(wire(dict(model=model, **measure(base, row, TASKS))))
PY
```

Group the resulting rows by model, arm and task. Use total for
visible tokens, calls for evidence requests, joint for behavior,
ordered locations and source exposure together. Keep the fixtures,
logs and raw scores in ignored storage.
