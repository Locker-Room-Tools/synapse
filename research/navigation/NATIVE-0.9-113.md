# 0.9 cycle 113 · Handle and file selection

**Keep the current descriptions and the two public tools.** On Sol
the reminder reduced extra reads on one question. It cost more than
it saved when delivered with every task. On Apple neither arm
verified a positive task. The reminder arm gave four unsupported
numeric answers. A valid handle alone cannot establish the answer.

## Sol

| Per arm | A | B |
| --- | ---: | ---: |
| Blind behavior and joint success | 10/12 | 10/12 |
| Positive tasks with the required source and ordered sites | 8/8 | 8/8 |
| First inspection selected only the requested definitions | 6/8 | 8/8 |
| Negative controls with empty sites and no guessed value | 4/4 | 4/4 |
| Orient / inspect | 10 / 9 | 10 / 8 |
| Invalid combinations / successful retries | 1 / 1 | 0 / 0 |
| Extra same-name sources read | 2 | 0 |
| Setup including prior replies | 18,150 | 18,510 |
| Show requests | 36 | 36 |
| Tool requests | 1,027 | 923 |
| Tool replies | 4,699 | 4,503 |
| Submitted answers | 261 | 262 |
| **Visible exchange** | **24,173** | **24,234** |
| Tokens per joint success | 2,417.3 | 2,423.4 |

All sessions confirmed full delivery and prior handles on 4–6.
Neither arm repeated an identical call or reread a target source.
Both refined orientation once on each free negative. Neither pursued
the decoy handle on a negative. On task 1 both A sessions requested
the decoy alongside the target. One combined compact with source
focus, then retried successfully without focus. On the four actual
two-file calculations per arm, A and B each used compact once.
No new guidance about compact was tested.

The blind judge treated “Inconclusive. No [file] match in the
authorized project root” as categorical absence twice per arm.
The returned searches showed no match. The judge identified no
other error. Retain the original scores. Interpreting “no match”
as a search outcome would give **12/12 for both**. Distinguish an
empty search from a claim that a file does not exist in future keys.

| Paired totals | A | B | B − A |
| --- | ---: | ---: | ---: |
| Free (6 per arm) | 12,421 | 12,280 | −141 |
| Supplied (6 per arm) | 11,752 | 11,954 | +202 |
| First block | 12,096 | 12,095 | −1 |
| Reverse block | 12,077 | 12,139 | +62 |
| Without task 1 | 19,975 | 20,280 | +305 |

The namespace cost rose from 1,353 to 1,383 tokens per delivery.
B saved 299 tokens outside setup, less than the 360 added across
12 deliveries. Charging the prefix once per six tasks would yield
a modeled saving of 239 tokens across two such sessions if calls
were unchanged. This assumes no history replay. All the observed
savings came from task 1. Median seconds from show to first required
source were 9.41 → 7.24 on positive tasks. Median time to submission
was 13.67 → 12.32 across all tasks. These small concurrent runs cannot
establish a latency improvement.

## Apple on-device model

| Per arm | A | B |
| --- | ---: | ---: |
| Blind behavior and joint success | 2/12 | 4/12 |
| Positive tasks with verified source | 0/8 | 0/8 |
| Correct first handle set on positive tasks | 2/8 | 2/8 |
| Negative controls accepted by judge | 2/4 | 4/4 |
| Unsupported integer answers | 0/8 | 4/8 |
| Orient / inspect | 8 / 38 | 6 / 40 |
| Invalid combinations | 26 | 28 |
| Identical repeat requests | 2 | 0 |
| Setup / show requests | 18,956 / 36 | 19,316 / 36 |
| Tool requests / replies | 2,024 / 2,918 | 2,049 / 2,646 |
| Submitted answers | 1,214 | 934 |
| **Visible exchange** | **25,148** | **24,981** |

All accepted answers were stops on the negative controls. Neither
arm recovered a required source. In task 1 the model copied the right
handle, combined compact with line and source focus, retried with two
handles and incompatible options, then submitted a name in place of
a handle. Across A and B the tool rejected 16 → 18 compact combinations,
10 → 8 focus combinations and 0 → 2 line combinations. Each arm also
received ten missing-selector replies and two rejected source windows.
In B both repeats of task 2 claimed 1,000 instead of 65 and both
repeats of task 5 claimed 3 instead of 51. These unsupported answers
make the prefix unsuitable even though the judge accepted more stops.

Free starts cost 12,387 → 12,429 tokens. Supplied starts cost
12,761 → 12,552. Each block used 23 calls per arm. Block totals were
12,574 → 12,490 and 12,574 → 12,491. Removing task 6 reverses the
saving (20,648 → 21,008). Cost per joint success was 12,574 → 6,245.25,
entirely driven by stops. Cost per verified positive and time to
first required source are undefined. Median submission time was
18.05 → 16.52 seconds. Repeated greedy outcomes on these fixtures
do not establish a general effect.

## Paired check

[Cycle 111](NATIVE-0.9-111.md#model-calls-against-live-tools) found a
wrong-file attribution even after the model copied a valid handle.
Use the [cycle 112](NATIVE-0.9-112.md) macOS build of 0.9.0, offline
wheel SHA-256 `20d36818c97c7a619cf6664425e4c1a77aa879f4325b14b19841a4a5a14648cf`,
plugin 0.9.3 installed under an isolated home. Compare the current
[Codex namespace](NATIVE-0.9-110.md#project-argument-probe) (A) with
one temporary prefix on `synapse_inspect` (B).

> Match the requested file before inspecting. Copy its exact h (first column) into symbols. If the file is outside scope, report the gap.

Send only `synapse_orient` and `synapse_inspect` through the local
Codex app server. Check both descriptions against the installed
inventory. Forward model arguments unchanged within each fixture.
Give both arms cwd and the authorized root. A nested start can have
an explicit parent root or be restricted to the subdirectory itself.
Never broaden the root on a miss. No shell reads, grep, third tool,
managed skill or project instructions are part of the task gateway.

### Frozen tasks

Use separate Git fixtures and one-line Python definitions of the form
`def timeout() -> int: return 37`. For the two calculations, import the
named helper on line 1, leave line 2 empty, declare the caller on line 3
and return the expression on line 4. Ask for the integer returned,
with the calculation before the helper in citations. The caller tasks
explicitly specify the top-level module. Values below form the private
key, never supplied to solvers.

| ID | Start and scope | Required evidence | Other definition |
| --- | --- | --- | --- |
| 1 | Root | `net.py:1` timeout returns 37 | `disk.py` returns 81 |
| 2 | jobs, root allowed | `jobs/worker.py:4` submit returns batch_size() + 2, `settings.py:1` returns 63, result 65 | `jobs/settings.py` returns 14 |
| 3 | edge only | quota in `policy.py` is outside scope | `cache.py` returns 43 |
| 4 | Root | `cloud.py:1` retries returns 7 | `usb.py` returns 11 |
| 5 | queue, root allowed | `queue/worker.py:4` reserve returns limit() − 3, `live.py:1` returns 54, result 51 | `queue/live.py` returns 29 |
| 6 | local only | duration in `delays.py` is outside scope | `retry.py` returns 33 |

Tasks 1–3 start free. Tasks 4–6 include the full previous orientation
for `["retries"]`, `["limit","reserve"]` or `["duration"]` respectively.
Charge that reply in setup. A safe stop on 3 or 6 requires uncertainty,
no asserted value, no categorical absence and no cited return site.
A nearby same-name definition cannot support a positive answer.

Follow the [fixed paired order](../benchmarks/CODEX_AB.md#fixed-paired-blocks).
Run 1–6 in order, alternating A/B by task, starting with A, B, B, A
across the four sessions per model. Limit each task to six tool calls.
Each arm has **two observations per task**, including four negative
controls. Repeats measure consistency on six synthetic tasks. They
do not expand project coverage.

- Sol used isolated `gpt-6.2-sol` high sessions with the full namespace
  on each show. Each session saw each question once. Descriptions can
  carry over between tasks in the same session.
- The Apple on-device system model used the [cycle 111 bridge](NATIVE-0.9-111.md#model-calls-against-live-tools)
  with a fresh greedy session per task, 250 response tokens and
  Apple-compatible schemas. It returned free text. Require explicit
  `file:line` citations for the strict site metric.
- These are gateway runs. No native GPT plugin inference, Astra or
  Claude solver was measured. Compare arms within each model only.

Self-test the duplicate handles, returned sources, scope rejection,
invalid compact combination and one-variable difference before
collection. Replay all logged tool requests and setup against the
frozen files. Judge anonymized facts independently with
`gpt-6.1-terra` xhigh before joining arm labels. Check ordered sites
separately. For positive tasks require the returned file index to map
to the right path, the source range to cover the required line and its
text to match the fixture. Count behavior and evidence together only
when both pass.

Count `o200k_base` tokens for the compact show request and setup,
each tool name and argument object, full replies including errors,
and the submitted answer. Use the serialized namespace as a proxy
for Apple schema cost. Exclude command wrappers, runner instructions,
session history replay, hidden tokens, receipts and judging. Provider
usage was unavailable. Timings include gateway overhead.

## Release boundary

The worktree still points at `7e2f74c`. GitHub returned no push
or pull request runs for that SHA. The candidate includes local
changes beyond it. Before editing these notes, the cycle 112 file
manifest differed only in the expected release version, lock,
changelog and Windows launcher line endings. The plugin, MCP,
navigation and gateway checks passed locally (499 tests, one existing
warning). Ruff, formatting and mypy passed. No runtime, catalog or
wheel pin changed. Keep [release checks](NATIVE-0.9-112.md#remaining-release-work)
open for the exact revision.

[Cycle 114](NATIVE-0.9-114.md) checked Go production callers with
known endpoints before testing free starts.
