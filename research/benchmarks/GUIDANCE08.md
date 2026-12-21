# 0.9 cycle 8 · Valid compact requests

## Decision

**Keep the v0.8.0 description.** The candidate preserved all useful
batches and avoided one observed rejection. The five-token reminder
cost 160 setup tokens across 32 tasks. The one rejected request and
reply in A cost 56. On free starts neither arm made an invalid request.
The apparent savings came from orientation replies and reversed across
order blocks in both models. This does not support a release change.

All 64 submissions passed independent blind behavior grading and exact
ordered site checks. Each arm exposed 76/76 requested physical lines
matching the frozen source. All replies replayed byte for byte. All
eight fresh solvers confirmed unfiltered receipt of each description,
handles on 5–7 and initial evidence on 8.

| Solver and start | A tokens | C tokens | Change | A → C calls |
| --- | ---: | ---: | ---: | ---: |
| Sol, free | 30,151 | 29,845 | −1.01% | 16 → 16 |
| Sol, supplied | 23,948 | 23,934 | −0.06% | 7 → 6 |
| Sol, all | 54,099 | 53,779 | −0.59% | 23 → 22 |
| Astra, free | 28,996 | 28,555 | −1.52% | 16 → 16 |
| Astra, supplied | 23,889 | 23,939 | +0.21% | 6 → 6 |
| Astra, all | 52,885 | 52,494 | −0.74% | 22 → 22 |
| Both, free | 59,147 | 58,400 | −1.26% | 32 → 32 |
| Both, supplied | 47,837 | 47,873 | +0.08% | 13 → 12 |
| Both, all | 106,984 | 106,273 | −0.66% | 45 → 44 |

## Which choices changed

| Behavior | A | C |
| --- | ---: | ---: |
| Useful compact calls on eligible tasks | 20/20 | 20/20 |
| Eligible tasks with invalid attempts | 0/20 | 0/20 |
| Rejections per compact attempt across all tasks | 1/21 | 0/20 |
| Single-symbol tasks with a rejected compact attempt | 1/4 | 0/4 |
| Parent and peer returned on hierarchy tasks | 4/4 | 4/4 |
| No calls on the already answered task | 4/4 | 4/4 |

- All free starts used one orient, then one compact inspection.
  The supplied HTTPX header pair needed one compact call. Both models
  completed 10/10 eligible batches per arm. Neither arm combined
  compact with focus.
- On the single Click formatter, Sol in session b tried compact with
  one handle, got an error and recovered with source focus. This was
  the only extra call. There were no manual reads, identical repeated
  requests, repeated source lines or calls after all sites appeared.
  Grep was unavailable.
- The hierarchy pair always used ordinary inspection with both
  selectors. The supplied UUID writes needed no additional request.
  These controls show no evidence of displaced hierarchy or unnecessary
  follow-ups in the accepted run.

## Why the totals moved

| Task across models | A | C | C − A |
| --- | ---: | ---: | ---: |
| 1 UUID hashes | 14,287 | 13,984 | −303 |
| 2 Click color default | 13,510 | 13,534 | +24 |
| 3 pflag callback | 15,684 | 15,723 | +39 |
| 4 Serilog sink gates | 15,666 | 15,159 | −507 |
| 5 HTTPX header pair | 11,040 | 11,067 | +27 |
| 6 Click single source | 13,226 | 13,186 | −40 |
| 7 Click hierarchy | 13,100 | 13,133 | +33 |
| 8 UUID supplied writes | 10,471 | 10,487 | +16 |

On free starts both arms spent exactly 18,752 tokens on inspect
replies. Orient replies fell from 8,288 to 7,424. Sol's UUID
queries in a/b ended with `uuid` versus `uuid.go`, producing 828
versus 287 tokens. Astra's Serilog requests in a/b used qualified
method names with filenames versus type names, filenames and
`Emit`, producing 308 versus 1,035 tokens. Both opened the same two
methods. These query differences do not establish a wording effect.

Free-start cost changed by −3.33% then +1.39% for Sol and −4.81%
then +1.82% for Astra. Excluding the largest saving per model leaves
Sol at +0.02% without hashes and Astra at +0.15% without sinks.
Removing sinks from the pooled free starts leaves −0.55%.

| Tokens across both models | A | C |
| --- | ---: | ---: |
| Setup | 61,936 | 62,096 |
| Requests including show | 1,982 | 1,953 |
| Of which evidence requests | 1,886 | 1,857 |
| Evidence replies | 40,782 | 39,894 |
| Answers | 2,284 | 2,330 |

| Median seconds from show | First required source A → C | Submission A → C |
| --- | ---: | ---: |
| Sol, free | 8.07 → 7.95 | 12.38 → 12.51 |
| Sol, supplied | 4.22 → 4.15 | 8.51 → 7.92 |
| Astra, free | 10.21 → 9.66 | 15.84 → 15.68 |
| Astra, supplied | 4.54 → 4.45 | 9.66 → 8.92 |

## Exposure check

Before grading, five of the first eight solvers reported filtering
some show replies. This hid assigned tool descriptions or supplied
handles. The gateway had recorded the full replies, so byte replay
alone could not reveal the problem. Discarded both original batches
without scoring or joining labels. The initial rejected duplicate
show commands also belong to those discarded runs.

The [solver protocol](CODEX_AB.md#run-the-solvers) now requires raw
unfiltered output and a receipt check. Repeated the same fixed design
in eight fresh sessions with identical questions, key, arms, order,
models and effort. The receipt check relies on solver reports. Provider
inputs were unavailable. Previous gateway experiments without
this check establish the payload served. Their actual client-side
exposure is less certain.

## What changed

The [v0.8.0 validator](../../src/synapse/core/navigation/inspection.py#L104)
accepts two or three plain selectors. Omitting focus and sending
`focus="default"` produced identical bytes. A single selector, four
selectors or explicit source focus failed. The hierarchy control
retained its parent and class peer in a regular inspection. Compact
omitted structure while exposing the two requested source lines.
The [preflight test](test_guidance08.py) checks these cases and exact
A/C setup parity outside the sentence under test.

[Cycle 76](TRIAL76.md) had tested a stronger instruction for two
symbols before compact triples shipped. In this experiment C retains
the v0.8.0 preference, path-miss fallback and hierarchy guidance. It
adds a local reminder to omit focus and emphasizes arity. There is
no validation or response change.

A historical replay of every logged compact attempt in [0.9 cycle 5](GUIDANCE05.md)
and [0.9 cycle 7](GUIDANCE07.md) matched the original replies in both
arms. The 50 requests included 41 successes and nine errors. Seven
errors used focus and five used just one symbol, including three
that did both. The failed requests and replies cost 344 + 276 = 620
tokens before retries. Adding five tokens to all 96 historical setups
would have cost 480 tokens. This is a fixed-cost comparison. It
does not establish which errors a solver would avoid.

## Accounting

The two default tools use the v0.8.0 implementation and schemas.
Count canonical show and evidence requests, setup with question
and any supplied handles or source, evidence replies, errors and
submitted answers once with tiktoken 0.14.0 and o200k_base. Exclude
shell framing, solver instructions, receipts, reasoning, history
replay and judge traffic. Billing and live client caching are unknown.
Elapsed times include command and solver pauses from show entry to
the first required physical source line and to submission. They are
sensitive to concurrent sessions.

Only the anonymous judge packet order and IDs use the existing blind
shuffle. Solver schedules are fixed. Each solver sees both descriptions
on different tasks, so cross-task learning is possible. Eight questions
on five projects limit generalization.

## Frozen comparison

Use the [cycle 7 gateway](guidance07.py) with the original v0.8.0
global snippet in every show. Compare the v0.8.0 inspect description
(A) with [one sentence replacement](guidance08.py) (C). The candidate
adds “only (omit focus)” immediately after “2-3 known symbols” and
rewraps that sentence. Preserve server instructions, schemas, initial
evidence and replies. The full setup before question and controls
costs 1,783 → 1,788 o200k_base tokens. No project snippet or skill
body is injected by the gateway.

Run tasks 1–8 in order, one show, up to six evidence requests, one
answer. Use [fixed paired blocks](CODEX_AB.md#fixed-paired-blocks)
a/b then c/d in fresh gpt-6.2-sol high and gpt-6.2-astra high
sessions. Alternate A/C by task and reverse in c/d. Each task gets
its own description. Check all replies by replay and grade anonymous
facts against the [key](GUIDANCE08_KEY.md) with gpt-6.1-terra xhigh
before joining. Require exact ordered locations and visible source.

Primary free starts 1–4 need a triple, pair, triple and pair,
respectively. Task 5 supplies handles for a useful pair. Count a
successful compact batch when it supplies all requested sites on
1–5. Count invalid attempts per compact request and affected tasks
per eligible task. Track recoveries, single-symbol misuse (6),
parent and peer visibility (7), immediate stops (8), retries, calls,
manual reads, repeated source and time to evidence and submission.
Use [cycle 7 accounting](GUIDANCE07.md#delivery-and-accounting),
including setup and failed calls. Require fewer invalid attempts,
preserved useful batching, correctness and evidence, no extra calls
and consistent free-start savings across models and blocks. Remove
the largest saving as a sensitivity check. Keep mixed results offline.

## Reproduce

Use the [cycle 5 roots and indexes](GUIDANCE05.md#reproduce) for
Serilog 4.2.0, pflag 1.0.10, Click 8.4.1, HTTPX 0.28.1 and UUID 1.6.0.
All paths below are relative to the worktree. The cycle 7 test
includes its own separate client probe when Codex is available.

```sh
umask 077
export SYNAPSE_DATA_DIR="$PWD/.ai/cycle05/data" SYNAPSE_SHARED_WATCH=0
export GUIDANCE05_ROOTS="$PWD/.ai/cycle05/roots.json"
mkdir -p .ai/cycle08
uv run --offline --no-sync --with tiktoken==0.14.0 python -m pytest -qs \
  research/benchmarks/test_guidance08.py research/benchmarks/test_guidance07.py \
  research/benchmarks/test_guidance05.py \
  research/benchmarks/test_trial62.py research/benchmarks/test_trial68.py
for model in sol astra; do
  .venv/bin/python -m research.benchmarks.guidance08 ".ai/cycle08/$model" prepare "$GUIDANCE05_ROOTS"
done
```

Give each fresh solver the same instructions. Use only its assigned
gateway, one invocation per tool call. Display the entire raw output
of every command, including every show, without client-side filtering.
Before grading, ask each solver to confirm eight full descriptions
and to name the tasks with handles or initial evidence. Check against
the frozen assignments. Use each task's global instructions
and MCP contract in show. Run the following command with the assigned
model, session and task number.

```sh
.venv/bin/python -m research.benchmarks.guidance08 ".ai/cycle08/$model" "$session" "$task" show
```

Replace show with `orient JSON`, `inspect JSON` (omit preview and
workspace_path), `read FILE FIRST COUNT` (relative file, 1-based, at
most 60 lines) or `answer JSON`. Interpret match_fields in order.
Submit ordered physical sites and a concise fact as in the
[solver protocol](CODEX_AB.md#run-the-solvers). Require Recorded.

```sh
for model in sol astra; do
  uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.benchmarks.guidance08 \
    ".ai/cycle08/$model" blind
done
```

Give the isolated judge both anonymous judge.jsonl files and the
[behavior key](GUIDANCE08_KEY.md) only. Write one boolean verdict
per ID to the corresponding scores.jsonl. After all verdicts, run

```sh
uv run --offline --no-sync --with tiktoken==0.14.0 python - <<'PY' >.ai/cycle08/results.jsonl
from contextlib import ExitStack
import json
from pathlib import Path
from research.benchmarks.guidance08 import TASKS, experiment
from research.benchmarks.measure05 import measure
from research.benchmarks.measure68 import source_lines
from research.benchmarks.trial import wire
from research.benchmarks.trial56 import load
from research.benchmarks.trial62 import join

with ExitStack() as stack:
    trial = experiment(stack)
    for model in ("sol", "astra"):
        base = Path(".ai/cycle08") / model
        for row in join(base, trial):
            result = measure(base, row, TASKS)
            task = row["task"]
            sites = set(TASKS[task - 1][3])
            log = load(base / str(task) / row["session"])
            useful = structure = False
            for entry in log[1:-1]:
                page = json.loads(entry["reply"])
                if entry["action"] != "inspect":
                    continue
                args = json.loads(entry["args"][0])
                if args.get("mode") == "compact" and task <= 5:
                    useful |= sites <= source_lines(page)
                if task == 7:
                    for symbol in page.get("symbols", []):
                        structure |= symbol.get("parent", {}).get("n") == "ClickException" and any(
                            p["n"] == "__str__" for p in symbol.get("class_peers", [])
                        )
            print(wire(dict(model=model, useful=useful, structure=structure, **result)))
PY
```

Count compact attempts from trace, including compact! for failures.
Group the resulting rows by model, arm and task. Use total for
visible tokens, calls for evidence requests, joint for behavior,
ordered locations and source exposure together. Keep the fixtures,
logs and raw scores in ignored storage.
