# Cycle 57 · Five-language agent trial

Historical protocol. For new comparisons use the [Codex runner](CODEX_AB.md).

**Offline rehearsal only.** No solver or judge ran. Accuracy, cost and
the effect on agent requests remain unknown.

The [cycle 56 driver](trial56.py) keeps its original 16-cell default.
With `--inputs` it prepares 32 randomized sessions, one per question
and arm. The four Python questions stay unchanged. Each new question
uses a separate source tree, identical across file tools alone, v0.7.0,
v0.8.0rc2 and v0.8.0rc3. All four additions are read-only.

| Task | Local input directory | Selection | Files | Question |
| --- | --- | --- | ---: | --- |
| ts_cancel | vscode | src/vs/base/common/**/*.ts | 158 | Cancellation and late disposal |
| go_group | cobra | *.go at repository root | 25 | Flag validation and deferred finalizers |
| cs_timeout | dapper | Dapper/**/*.cs | 51 | Timeout precedence and connection ownership |
| rs_slice | base64 | src/**/*.rs | 21 | Partial writes on a short buffer |

[Questions and SHA-256 pins](trial57.py) bind each slice to the exact
relative paths and bytes used for its answer key. A missing or changed
selection, linked path or nonregular file blocks plan creation. Only
selected files enter fresh workspaces. Keep all local inputs, frozen
sources, transcripts, indexes and scores private under `.ai/`.

## Rehearse locally

Use a POSIX checkout with the [cycle 56 prerequisites](TRIAL56.md#offline-preparation),
plus cached TypeScript, Go and Rust grammars. C# uses the locked wheel.
Place the four local snapshots under a fresh input directory. This
example uses existing sibling worktrees and preserves original line endings.

```sh
export SYNAPSE_DATA_DIR="$PWD/.ai/trial-data"
export TRIAL57_INPUTS="$PWD/.ai/trial57-inputs"
mkdir -p "$TRIAL57_INPUTS"
cp -R ../synapse-cycle41-b/.ai/vscode "$TRIAL57_INPUTS/vscode"
cp -R ../synapse-cycle47-g/.ai/cobra "$TRIAL57_INPUTS/cobra"
cp -R ../synapse-cycle55-cs/.ai/DapperLib_Dapper/Dapper-HEAD "$TRIAL57_INPUTS/dapper"
cp -R ../synapse-cycle51-rs/.ai/crates/base64-0.22.1 "$TRIAL57_INPUTS/base64"
uv sync --offline --locked --extra dev --extra events --python 3.14
.venv/bin/python -m pytest -q research/benchmarks/test_trial{,56}.py
batch="$PWD/.ai/trial57-block-1"
.venv/bin/python -m research.benchmarks.trial56 prepare "$batch" \
  --inputs "$TRIAL57_INPUTS" --model "$SONNET5_ID" --usd "$PER_JOB_CAP"
```

The expanded slow test skips without `TRIAL57_INPUTS`. Require it to
pass before collection. All 15 engine/language probes returned source
over stdio, rejected parent access, stopped private watchers and left
the workspaces unchanged. The control was checked by configuration.
Synthetic transcripts exercised both batch sizes, including failed
sessions, blind packets and shuffled scores. Live CLI behavior, human
blinding and model access remain unverified.

## Collection and interpretation

Follow the [cycle 56 protocol](TRIAL56.md#collection-and-blind-scoring)
for separate authorization, disposable host isolation, exact Sonnet 5
and Claude Code pins, transcript review, blind scoring and joining.
The driver never launches Claude. Keep the whole batch intact through
`blind` and `join`. Share only reviewed anonymous packets and the
[scoring key](TRIAL57_KEY.md) with the independent judge.

Predeclare three blocks of 32. Retain every failure at zero and record
bootstrap and edit success, token totals including cache, requests,
duration and tool counts per task and arm. Report each external pair
separately from the four previously used Python tasks. One scenario
per external project cannot estimate a language-wide effect. These
historical bundles differ in multiple ways. Diagnose mixed results
from private transcripts before testing a single change in isolation.
