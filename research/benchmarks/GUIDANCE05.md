# 0.9 cycle 5 · Known usage or contiguous reading

## Decision

**Keep the v0.8.0 description.** Both arms chose a line window on
16/16 eligible tasks. There were no misplaced continuations to avoid.
The small free-start reduction changed sign across blocks in each
model. Across all tasks C cost 3.50% more and used three extra calls.
This is inconclusive evidence for a wording effect. Do not ship or
repeat this sentence on the same fixtures.

## Agent results

All 48 submissions passed blind behavior grading. Each arm returned
24/24 exact ordered location lists. All 68 requested sites per arm
matched the frozen source text visible to that solver, including
the supplied evidence on tasks 4–6. All logged replies replayed
byte for byte. Eight fresh sessions completed the two fixed blocks
per model. The same independent Terra judge scored all anonymous
facts before either set of labels was joined. Only judge identifiers
and packet presentation used the existing blind shuffle.

| Solver and start | A tokens | C tokens | Change | A → C calls | A → C eligible tasks using line |
| --- | ---: | ---: | ---: | ---: | ---: |
| Sol, free | 19,710 | 19,569 | −0.72% | 18 → 18 | 4/4 → 4/4 |
| Sol, supplied | 19,004 | 22,063 | +16.10% | 6 → 9 | 4/4 → 4/4 |
| Sol, all | 38,714 | 41,632 | +7.54% | 24 → 27 | 8/8 → 8/8 |
| Astra, free | 22,504 | 22,344 | −0.71% | 19 → 19 | 4/4 → 4/4 |
| Astra, supplied | 18,437 | 18,467 | +0.16% | 4 → 4 | 4/4 → 4/4 |
| Astra, all | 40,941 | 40,811 | −0.32% | 23 → 23 | 8/8 → 8/8 |
| Both, free | 42,214 | 41,913 | −0.71% | 37 → 37 | 8/8 → 8/8 |
| Both, supplied | 37,441 | 40,530 | +8.25% | 10 → 13 | 8/8 → 8/8 |
| Both, all | 79,655 | 82,443 | +3.50% | 47 → 50 | 16/16 → 16/16 |

On free starts, Sol changed by +1.34% in a/b and −2.66% in c/d.
Astra changed by −7.53% and +6.71%. Excluding each model's largest
free-start saving across both blocks, Sol cost 1.56% more without
pflag and Astra cost 5.17% more without Click. The two free-start
tasks with supplied coordinates still required the solver to locate
the symbol and inspect another definition. This does not measure
discovery of unknown sites on arbitrary user questions.

| Task, both blocks | Sol A → C | Astra A → C |
| --- | ---: | ---: |
| 1 Click | 6,395 → 6,400 | 8,798 → 7,929 |
| 2 pflag | 7,045 → 6,706 | 7,071 → 7,169 |
| 3 HTTPX validation | 6,270 → 6,463 | 6,635 → 7,246 |
| 4 Serilog | 6,891 → 7,842 | 6,884 → 6,893 |
| 5 HTTPX ASGI | 6,869 → 6,322 | 6,318 → 6,328 |
| 6 UUID | 5,244 → 7,899 | 5,235 → 5,246 |

### What changed

- Sol in C made two additional requests on each UUID control to
  investigate the default reader or its configuration. One run also
  fetched the two supplied functions again, repeating 16 source lines.
  The original evidence already showed the reader passed and the
  failure return. These checks supported extra detail. They cost
  2,655 more tokens on Sol's UUID pair. Across models, 4/4 A and
  2/4 C controls stopped immediately. Without UUID the overall change
  shrinks to +0.18% (69,176 → 69,298). This control had no need for a
  continuation. Do not attribute its entire difference to wording.
- The other Sol differences include a fresh orientation despite the
  supplied Serilog handle in C and an orientation and two windows for
  one ASGI answer in A. Count adoption per eligible task. Window calls
  themselves totaled 17 in A and 16 in C. For pflag, Astra correctly
  followed a continuation twice per arm. Sol used source focus to see
  the full function. One A answer also inspected the failure helper.
- Astra's largest reduction was on Click. After an invalid compact
  request in a/b, A retried with source focus and C with compact alone.
  Their evidence replies differed by 845 tokens. Both still opened the
  EPIPE line. On HTTPX validation one C batch included the beginning of
  urlparse in addition to the later window, increasing cost.
- Five of 16 compact attempts failed (A 2/5, C 3/11). All combined
  compact with source focus. Three also used just one symbol. All
  recovered. Rejected requests and replies totaled 344 tokens before
  retry costs. This suggests an independent test of the existing
  parameter constraints. It does not show that the line sentence
  caused those mistakes.

### Accounting

Use [measure05](measure05.py) on the joined batches. Count canonical
requests including show, setup replies including question and any
initial inspection, evidence replies and submitted answers once.
Evidence calls exclude show and answer. No solver used a manual file
read. Grep was unavailable. No identical serialized evidence request
recurred within a task. Calls after all requested sites appeared were
1 → 4. A visible site can still need behavioral verification.

| Tokens | Sol A | Sol C | Astra A | Astra C |
| --- | ---: | ---: | ---: | ---: |
| Setup | 25,970 | 26,018 | 25,970 | 26,018 |
| Requests including show | 815 | 976 | 904 | 897 |
| Of which evidence requests | 779 | 940 | 868 | 861 |
| Evidence replies | 11,017 | 13,711 | 13,165 | 12,979 |
| Answers | 912 | 927 | 902 | 917 |

Each C setup added four tokens, 96 in total. The gateway did not
deliver global or project snippets or the managed skill. Exclude
shell framing, solver instructions, receipts, repeated history,
reasoning and grading. Billed usage was unavailable.

| Median seconds from show | First required source A → C | Submission A → C |
| --- | ---: | ---: |
| Sol, free | 12.71 → 13.17 | 23.36 → 21.94 |
| Sol, supplied | 5.90 → 6.14 | 11.73 → 14.09 |
| Astra, free | 12.83 → 12.10 | 22.80 → 23.36 |
| Astra, supplied | 5.20 → 5.31 | 9.34 → 9.68 |

Measure from entry into the gateway's show handler to the first
reply containing a requested physical source line and to recording
the answer. Include pauses between commands and worker startup.
Concurrent sessions and host load varied. Do not infer server
performance from these wall times. The repeated blocks cover the
same six questions on five projects.

## Frozen comparison

Use the v0.8.0 engine, instructions and schemas. Change one sentence
in the inspect description only in [the gateway](guidance05.py).
A says “Pass a src.next continuation token alone for more source.”
C says “Prefer line for a known unseen use and src.next alone for
sequential reading.” Canonical setup before the question costs
1,394 versus 1,398 o200k_base tokens. Server instructions already
describe line. This measures the marginal value of the contrast.

Run six tasks in order once per fresh session. Use [fixed pairs](CODEX_AB.md#fixed-paired-blocks)
a/b then c/d within each of gpt-6.2-sol high and gpt-6.3-astra high.
Reverse assignment in c/d. Each session sees each task once. Give the
independent gpt-6.1-terra xhigh judge only anonymous facts, questions
and the [behavior key](GUIDANCE05_KEY.md). Replay replies and require
ordered sites, source visibility and blind behavior. Join after grading.

| Task | Start | Required distinction |
| --- | --- | --- |
| 1 Click | Free | Known distant EPIPE branch plus wrapper behavior in another file |
| 2 pflag | Free | Contiguous default and callback handling, no supplied location |
| 3 HTTPX | Free | Known validation call plus separate validator behavior |
| 4 Serilog | Supplied first inspection | Distant logger arguments |
| 5 HTTPX | Supplied first inspection | Distant exception fallback |
| 6 UUID | Supplied first inspection | Both relevant functions already visible |

One show, zero to six evidence requests, one answer. Use JSON
orient or inspect in the assigned workspace without preview, or
read a relative file from a 1-based line for up to 60 lines.
Count setup including any initial evidence once. Count requests,
replies and answers as in cycle 79. Report model and stratum
separately. Primary outcome is lower visible exchange on free starts
with preserved correctness and source accuracy and no call inflation.
Check both directions and remove the largest saving. Track voluntary
line windows on 1, 3, 4 and 5, unnecessary sequential continuations for
those sites, valid continuation on 2 and zero calls on 6. Record repeat
lines, errors, reads, and elapsed time from show to first cited source
and submission. Do not promote mixed or control-only gains.

## Fixed follow-up replay

Starting from the same first 40 lines of each containing symbol, request
the prompted line, or take the first continuation. Both choices exposed
all required local sites in one call. The same request returned identical
bytes under A and C. Exclude the common initial inspection, any separate
helper lookup and the answer.

| Task | First declaration line | Requested line | Window | Continuation |
| --- | ---: | ---: | ---: | ---: |
| Click | 1,377 | 1,466 | 220 | 815 |
| HTTPX validation | 213 | 327 | 227 | 1,209 |
| Serilog | 127 | 213 | 189 | 511 |
| HTTPX ASGI | 99 | 175 | 196 | 557 |
| Total request and reply tokens | | | 832 | 3,092 |

The four targeted calls cost 73.09% less. This is the opportunity
when replacing those specific sequential reads. It cannot predict how
agents will navigate or whether a sentence changes their choices.

## Reproduce

Use the [cycle 68 source layout](TRIAL68.md#reproduce) for Click 8.4.1,
HTTPX 0.28.1, pflag v1.0.10, UUID v1.6.0 and Serilog 4.2.0 with
[implicit imports](TRIAL66.md#reproduce). This run copied the local
cycle 79 fixtures without Git metadata or Python bytecode into five
private roots and rebuilt all indexes. No failed files. Python 3.14.4
on macOS, tiktoken 0.14.0 with o200k_base. The v0.8.0 core and MCP trees
match `99a123c`. Do not reuse a logged batch for new answers.

Create a new private directory with the five source folders named as
in TASKS under roots. Run these commands from the worktree.

```sh
umask 077
export SYNAPSE_DATA_DIR="$PWD/.ai/cycle05/data" SYNAPSE_SHARED_WATCH=0
export GUIDANCE05_ROOTS="$PWD/.ai/cycle05/roots.json"
.venv/bin/python - <<'PY'
import json
from pathlib import Path
from research.benchmarks.guidance05 import TASKS
from synapse.core.indexing import index_workspace
base = Path(".ai/cycle05")
roots = {}
for name in dict.fromkeys(task[0] for task in TASKS):
    root = (base / "roots" / name).resolve(strict=True)
    assert not index_workspace(root, force=True).failed_files
    roots[name] = str(root)
(base / "roots.json").write_text(json.dumps(roots))
PY
uv run --offline --no-sync --with tiktoken==0.14.0 python -m pytest -qs \
  research/benchmarks/test_guidance05.py research/benchmarks/test_trial62.py \
  research/benchmarks/test_trial68.py
batch=.ai/cycle05/sol
.venv/bin/python -m research.benchmarks.guidance05 "$batch" prepare "$GUIDANCE05_ROOTS"
.venv/bin/python -m research.benchmarks.guidance05 "$batch" a 1 show
```

Continue the first session from that show. Give each isolated solver
the same [cycle 68 commands and answer format](TRIAL68.md#reproduce).
Repeat for `astra` in a separate batch. Check the submission receipt
after each task. Use the same environment for replay and measurement.

```sh
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.benchmarks.guidance05 "$batch" blind
# Grade judge.jsonl for each batch before joining either set of labels.
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.benchmarks.measure05 \
  .ai/cycle05/sol .ai/cycle05/astra > .ai/cycle05/results.jsonl
```

The [tests](test_guidance05.py) cover fixed assignment, setup cost,
cross-arm evidence parity, visibility controls, mock submission,
blind replay, score joins and repeated evidence. Keep all raw data
under ignored storage.
