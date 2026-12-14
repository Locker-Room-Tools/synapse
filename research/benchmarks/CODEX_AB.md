# Codex navigation comparisons

Use the Codex agent runner for new navigation experiments. The
[cycle 62 gateway](trial62.py) works with local indexes and the current
Codex session. It needs no Claude CLI, login or API key. The historical
cycle 56 driver is specific to its original client and transcript format.

## Freeze the trial

- Use `gpt-6.2-sol` at high effort in fresh Codex agents for both solver
  arms. Use a separate `gpt-6.1-terra` agent at xhigh for blind judgment.
  Start each with `fork_turns="none"`. Record substitutions separately
  and keep each paired block on one solver model and effort.
- Fix the tasks, key, repeats, tools, call limits, source revisions and
  decision rule before collecting answers. Keep one variable per pair.
  No solver sees the key, other runs or agent history. This separation
  relies on solver instructions. The CLI itself is not a sandbox.
- For cycle 62 use the [cycle 61 projects](TRIAL61.md#reproduce),
  [questions](follow61.py), [behavior key](TRIAL62_KEY.md) and original
  full inspection replies. The name tasks measure disambiguation and
  spelling recovery. Only the path tasks test multi-file flow.
- Test the runner first. Prepare a new private directory with pinned
  roots.json, the three capture files and the original indexes under
  SYNAPSE_DATA_DIR. Keep logs, source and scores under ignored .ai/.

```sh
python -m pytest -q research/benchmarks/test_trial62.py research/navigation/test_orient62.py
umask 077
python -m research.benchmarks.trial62 .ai/batch prepare .ai/roots.json "$cs" "$go" "$rust"
```

## Run the solvers

Launch eight isolated sessions. Assign a/b and e/f to call routes,
c/d and g/h to declaration lookups. Each solves tasks 1 through 8 in
order. Assignment alternates by task and reverses in the second block.
A solver sees each task once and uses only the gateway. Make one request
per shell and tool call with at least 7,000 output tokens available.
Use a wrapper that sets the checkout and environment once per invocation.

```sh
python -m research.benchmarks.trial62 .ai/batch a 1 show
```

Give both arms the same instructions within a task family.

- Begin each task with one show. Use up to six additional requests by
  replacing show with `orient TERM ...` (1–8 terms), `inspect HANDLE [LINE]`
  (one handle) or `read FILE FIRST COUNT` (1-based, at most 60 lines).
  Obtain concise evidence. Submit the best answer even if uncertain.
- For routes, explain that N| prefixes denote original line numbers.
  Return one shortest static route between the endpoints in order, with
  one literal call expression location per hop.
- For lookups, explain that match_fields, when present, describes matches
  and weak rows in order. Missing trailing values and nulls denote absent
  keys. The supplied name may be imprecise. Return the actual declaration
  keyword line, excluding doc comments. Include the method name in the fact.
- End each task with `answer '{"sites":[["relative/path",123]],"fact":"..."}'`.
  Use one pair per site and a concise behavioral explanation without
  line numbers, arm information or process details. Check for Recorded.
  Return only the count and any technical problems to the coordinator.

## Score once

```sh
uv run --offline --frozen --extra dev --extra events --with tiktoken==0.14.0 python -m research.benchmarks.trial62 .ai/batch blind
```

The gateway verifies each reply by replay, checks exact locations, and
shuffles only questions, facts, key references and random IDs into
judge.jsonl. Give the judge that file and the behavior key only. Keep
private.jsonl sealed until every ID has a verdict. Write one JSON object
per answer to scores.jsonl with keys `id` and `pass` (a boolean).
The join rejects missing, duplicate and foreign IDs.

```sh
python -m research.benchmarks.trial62 .ai/batch join
```

Report each arm's location accuracy, behavior accuracy, joint successes,
calls including errors, manual reads and visible exchange tokens.
These tokens count canonical JSON action arguments, replies including
question wrappers, and submitted answers in o200k_base. Exclude shell
framing, solver instructions, receipt messages, hidden reasoning and
judge traffic. Report client usage separately when available.
Treat conflicting accuracy, cost or call directions as inconclusive.
Diagnose the individual misses before changing a variable. Repeated
observations of the same tasks are paired checks, not new projects.

## Randomized paired blocks

For a new instruction trial, draw and record a seed before launch. The
[cycle 76 runner](trial76.py) shuffles task order independently per pair
of sessions and gives the two agents opposite variants on each task.
Balance variants within each task family. Adapt the family ranges when
changing questions. Keep stable IDs for the answer key and send solvers
only the shuffled positions. Save the realized assignment privately.

Report per-block differences and the contribution of the largest task
alongside pooled totals. For small balanced designs, enumerate the actual
permitted assignments conditional on task order. Independent coin flips
would give a different null distribution. The cycle 76 `stats` command
performs this check for total visible tokens after blind judgment. If
instructions can carry over, also consider separate fixed-arm sessions
with independent replication.
