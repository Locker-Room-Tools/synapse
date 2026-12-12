# Cycle 6 · Blind navigation pilot

Eight fresh GPT-6.1 Terra xhigh sessions answered four questions on the
[frozen VS Code base snapshot](CHAINS.md#reproduce). The baseline was
`83a67ea`. The candidate used `8af3ac8` with the first TypeScript binding
pass. Replaying all 17 candidate requests on the integrated engine produced
the same JSON bytes. This checks compatibility of these transcripts only.

| Task | Calls before → after | Reply tokens before → after | Visible total before → after | Score before → after |
| --- | ---: | ---: | ---: | ---: |
| Deletion and path mutation | 4 → 3 | 5,522 → 4,048 | 5,902 → 4,395 | 3 → 3 |
| Assertion and cancellation | 4 → 4 | 5,371 → 5,243 | 5,891 → 5,678 | 3 → 3 |
| Policy replacement failure | 5 → 4 | 3,373 → 5,540 | 3,856 → 6,001 | 3 → 3 |
| Reversed Markdown link claim | 6 → 6 | 4,164 → 5,022 | 4,643 → 5,442 | 3 → 3 |
| Total | 19 → 17 | 18,430 → 19,853 | 20,292 → 21,516 | 12 → 12 |

Three path requests in the candidate arm returned routes. All five baseline
path requests missed. The agents still needed source to explain conditions.
In the policy case the candidate session followed a successful route with
two ordinary inspections. Fewer requests coincided with 6.0% more visible
tokens overall. Next compare a bounded call-site excerpt on an explicit
path request with a separate source lookup. Measure the extra cost on
questions where the route alone is enough.

## Protocol

1. Prepare two isolated indexes of the same 520 files. Select each engine
   through `PYTHONPATH` and a private `SYNAPSE_DATA_DIR`. Set
   `SYNAPSE_NO_IGNORE_BOOTSTRAP=1`. Run the [gateway](trial.py) from the
   integration checkout. Keep logs outside version control.
2. Randomize opaque launcher names. Run each task once per arm in a fresh
   agent without the parent conversation, release identity, source access
   or other tools. Only the gateway can supply evidence. Allow up to eight
   requests. The same guide describes both path and ordinary inspection.
3. Shuffle the eight outputs of `blind`. Give a fresh Terra xhigh judge
   the source key below and the anonymous question/answer pairs. Award one
   point each for direction and intermediate, all requested conditions and
   outcomes, and citations of both sites without unjustified certainty.
   Keep the answer key and cost join private during the trial.
4. Join scores to `cost` only after judging. The visible total sums the
   guide and task, compact argument JSON, exact tool replies and final
   answer, counted separately with tiktoken 0.14.0 o200k_base. Wrapper
   instructions, shell syntax, transport, cached input accounting and
   private reasoning are excluded. The gateway invokes the MCP tool
   functions directly. This small pilot has no manual fallback arm,
   repeated seeds or provider billing telemetry. It cannot establish
   end-to-end savings or general accuracy.

For example, the private launcher can prefix each action with this command.

```sh
python -m research.benchmarks.trial "$ROOT" "$LOG" "$TASK" prompt
python -m research.benchmarks.trial "$ROOT" "$LOG" "$TASK" orient '{"terms":["removeProperty","parseTree"]}'
python -m research.benchmarks.trial "$ROOT" "$LOG" "$TASK" inspect "$JSON"
python -m research.benchmarks.trial "$ROOT" "$LOG" "$TASK" answer "$ANSWER"
python -m research.benchmarks.trial "$ROOT" "$LOG" "$TASK" blind
uv run --offline --frozen --extra dev --with tiktoken==0.14.0 python -m research.benchmarks.trial "$ROOT" "$LOG" "$TASK" cost
```

## Source key

- `common/jsonEdit.ts:11,15,17` passes undefined to setProperty, copies
  originalPath with slice and then calls parseTree.
- `common/assert.ts:63` reports a BugIndicatingError on a false condition.
  `common/errors.ts:109` filters cancellations in onUnexpectedError.
- `browser/domSanitize.ts:382` requests a new policy. The Monaco factory
  failure is reported in `browser/trustedTypes.ts:22`. The helper returns
  undefined and the caller rethrows the original stale error without retry.
- `common/htmlContent.ts:353,364` shows Markdown calling the link predicate.
  The latter rejects the fragment. Markdown accepts the relative target.
