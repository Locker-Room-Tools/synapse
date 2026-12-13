# Cycle 56 · Four-arm agent trial

Historical protocol. For new comparisons use the [Codex runner](CODEX_AB.md).

**Prepared only.** No solver or judge was run. There is no accuracy, token
saving or release decision yet. The [driver](trial56.py) prepares local
Claude Code jobs and processes returned transcripts. It never launches
Claude or sends project files anywhere.

## Design

Use a fresh session and a cold workspace per cell. Each block contains
16 jobs in random order. Repeat three independent blocks with the same
locked Claude Code build, exact Sonnet 5 model ID, effort, budget and
machine. Freeze the number of blocks before seeing answers.

| Arm | Engine commit | Expected writer |
| --- | --- | --- |
| File tools only | No MCP servers | — |
| v0.7.0 | 36e710a | 15 |
| v0.8.0rc2 | c0590cf | 27 |
| v0.8.0rc3 | 7f230a3 | 43 |

The source under study is always the 79 Python files under `src` at
`b6ee279`, exported from local Git objects. No Git history, instructions,
skills, benchmark answers or index are copied into that tree. Reuse
[trial questions](trial.py) with the same neutral instructions in every
arm. The old gateway requires orientation first, which excludes a control
without MCP. Here all solvers can use Read, Glob and Grep. Only the edit
gets Edit. Navigation is optional on the three engine arms. Measure
availability even when a solver ignores it.

| Work | Question | Blind scoring |
| --- | --- | --- |
| Architecture | `py_legacy` follows a directory rule from MCP through config migration to disk | [Cycle 8](TRIAL8_KEY.md#py_legacy) |
| Debugging | `py_owner` diagnoses a PID change during watch maintenance | [Cycle 8](TRIAL8_KEY.md#py_owner) |
| Review | `py_marker` checks a claim about malformed marker handling | [Cycle 8](TRIAL8_KEY.md#py_marker) |
| Edit | `py_list` traces nested config writes and changes one validation message | [Cycle 10](TRIAL10_KEY.md#py_list) plus the rule below |

Give one point each for route, behavior and cited evidence as in the
[existing rubric](TRIAL8_KEY.md). For the edit, the behavior point also
requires the captured diff to change only `_ensure_list` so an invalid
nested list reports `Config key a.b must be a list.` and single-component
paths, valid writes and parent checks retain their behavior. Inspect the
diff without executing submitted code. A missing edit loses that point.

## Offline preparation

Use a POSIX checkout with the full Git objects, a home-relative default
grammar cache containing Python, and the locked dev environment. From the
checkout root run the self-tests before preparing a clean batch.

```sh
export SYNAPSE_DATA_DIR="$PWD/.ai/trial-data"
uv sync --offline --locked --extra dev --extra events --python 3.14
.venv/bin/python -m pytest -q research/benchmarks/test_trial{,56}.py
batch="$PWD/.ai/block-1"
.venv/bin/python -m research.benchmarks.trial56 prepare "$batch" \
  --model "$SONNET5_ID" --usd "$PER_JOB_CAP"
```

The slow test opens actual stdio sessions from the generated configs.
All three versions indexed the frozen tree, denied parent access,
returned `write_entry` source and stopped their private watchers. The
synthetic 16-cell test checked tool separation, repeated message IDs,
edit diffs, shuffled scores and rejection of missing, duplicate and
invalid scores. The control was checked by configuration. Live CLI
compatibility, model availability, billing and human blinding remain
unverified.

## Collection and blind scoring

Keep the entire batch private. Before any separately authorized collection,
verify the pinned Claude Code supports the flags in `plan.jsonl`, managed
policies introduce no additional tools or hooks and the execution environment
is approved for the source. Never upload this checkout. Only a separate
authorized runner should execute each row once, in order, as its literal
`argv` with that `cwd`, fresh `env`, a trusted PATH and approved authentication
supplied outside the plan. Capture stdout exclusively to its new `log` and
stderr separately. Do not source shell profiles, inherit other settings,
or grant extra permissions. The MCP guard checks the runtime and working
directory and restricts workspace overrides. The guard is not an OS sandbox.
Use a disposable host containing only approved inputs.

Verify exit status, transcript format and model identity on the first
block before proceeding. Check the private watch status and writer when
navigation was used. Record bootstrap success, tool errors, denied calls
and unexpected file changes separately. Mark unused navigation N/A.
Retain failed attempts and cost. Stop and diagnose a broken block instead
of dropping failed cells, silently substituting models or retrying for a win.

```sh
.venv/bin/python -m research.benchmarks.trial56 blind "$batch"
# After an independent judge seals scores.jsonl
.venv/bin/python -m research.benchmarks.trial56 join "$batch" > "$batch/results.jsonl"
```

Before creating judge packets, the driver checks each completed workspace
against the frozen tree, including failed jobs. Added or missing files,
symlinks, hard-linked files and content changes outside the one allowed
edit file invalidate the block. The judge still checks the scope of the
edit within that file.

Valid terminal failures for execution, budget, turns or structured-output
retries receive zero automatically. Their metrics and status stay in the
private records and all 16 jobs remain in the denominator. The judge
receives only successful answers. Never submit scores for failed jobs.
Missing or malformed terminal records, unsupported errors, inconsistent
usage or mismatched profiles block scoring. Keep raw errors private.

Inspect packets for residual self-identification, including in prose and
patches. The automated string filter is incomplete. Give a separate
judge only shuffled `judge.jsonl` and the rubric with keys. Keep the
plan, session paths, raw transcripts, usage and `private.jsonl` hidden.
Return one JSON line per answer such as
`{"id":"<opaque ID>","score":2,"reason":"Missing second citation"}`.
Seal all blocks before joining by ID. Include deductions in the record.

Compare matched tasks per block, reporting individual scores, total
input including cache reads and creation, output, total tokens, duration,
distinct assistant message IDs (a request proxy excluding invisible
retries), all tool calls, navigation calls, manual reads and edit writes.
Retain failures in denominators. A smaller reply with more requests can
lose. Diagnose mixed results from private transcripts before any new trial.

These are selected, previously seen tasks on one Python slice. Tagged
source runs against shared pinned dependencies, so this measures historical
engine and instruction bundles on that environment. For attribution,
hold runtime, instructions and tools fixed except for one candidate
change per separate blinded ablation. Expand to unseen external tasks
only with approved local inputs.
