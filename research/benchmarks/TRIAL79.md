# Cycle 79 · Free choice of declarations

## Agent results

Keep the [cycle 78 projection](../navigation/declarations78.py) offline.
When both models started with orientation, they selected the needed
declarations in their first inspection. No extra row saved a follow-up.

Use [trial79](trial79.py) with the [fixed paired protocol](CODEX_AB.md#fixed-paired-blocks).
Use the same store for preparation and replay (this run used
`SYNAPSE_SHARED_WATCH=0`). Both arms used the cycle 78 gateway and frozen
fixtures. Only the candidate added declaration rows. All six tasks
started with no handles and required orientation. Allow up to six evidence
requests. The first five questions are new. Task 6 repeats a Rust control.

Four independent agents each saw the questions in numerical order.
Sol (`gpt-6.2-sol` high) used sessions a/b with alternating assignments.
Astra (`gpt-6.3-astra` high) used c/d with reversed assignments. Terra
(`gpt-6.1-terra` xhigh) judged all answers against the [key](TRIAL79_KEY.md)
before joining assignments. All 24 behaviors and all 24 ordered location
lists passed. All 60 sites matched source visible in the evidence.

Count canonical requests, replies and answers with `o200k_base`. Setup
includes question, tool schemas and instructions once. Omit shell wrappers,
solver directions, receipts, repeated history, reasoning and grading.
Calls include rejected evidence requests and exclude setup and submission.

| Metric | Sol baseline | Sol candidate | Astra baseline | Astra candidate |
| --- | ---: | ---: | ---: | ---: |
| Joint successes | 6 | 6 | 6 | 6 |
| Evidence calls | 12 | 13 | 12 | 13 |
| Rejections | 0 | 1 | 0 | 1 |
| Manual reads | 0 | 0 | 0 | 0 |
| Setup | 8,649 | 8,649 | 8,649 | 8,649 |
| Evidence replies | 11,423 | 11,811 | 9,931 | 11,098 |
| Requests | 567 | 583 | 539 | 592 |
| Answers | 453 | 465 | 453 | 451 |
| Visible exchange | 21,092 | 21,508 | 19,572 | 20,790 |
| Change | | +1.97% | | +6.22% |

| Question | Sol tokens | Astra tokens |
| --- | ---: | ---: |
| Placeholder write | 3,986 → 3,765 | 3,753 → 3,754 |
| Invalid UUID | 3,048 → 3,182 | 3,026 → 3,025 |
| Badi calendar | 4,320 → 4,042 | 3,783 → 4,222 |
| Logger context | 2,871 → 3,756 | 3,317 → 3,432 |
| Placeholder helpers | 3,461 → 2,745 | 2,660 → 3,335 |
| Rust base64 | 3,406 → 4,018 | 3,033 → 3,022 |

Questions 1–2 explicitly require the declarations. Both models included
the declaration in the same triple as the methods, so the projection
added nothing. On questions 3–5 each candidate saw five extra rows
and cited none. Both extra calls were rejected compact requests on
question 3 before seeing any declaration. All other tasks took two
calls each. The Rust control had no eligible additions, yet Sol's cost
rose 17.97% as inspection mode changed. Avoid attributing the full
observed difference to the projection.

All logged replies replayed exactly. Applying both projections to each
of the 24 successful inspection requests changed 12 responses. Sol's
fixed requests rose from 13,359 to 13,637 reply tokens and Astra's from
11,225 to 11,504. This isolates 557 extra tokens for the same requests.

## Disk prototype

Separate local experiment on five cycle 78 repositories. Reuse the
tree already parsed by `parse_source` and group declarations by container
once per file. Apply the cycle 78 local rules to that roster. In the
same write transaction, replace a file's rows in a scratch SQLite table
keyed by owner handle and declaration line. Store file ID, use line and
declaration text, index the file ID and cascade deletes from files.
Keep these candidates out of the call graph. No production schema change.

Rebuild NodaTime, Serilog, FluentValidation, Go UUID and pflag in that
order. Six paired forced builds alternating which arm went first after
three exploratory pairs. Report medians of five-project totals on macOS
with Python 3.14. Filesystem caches were warm.

| 1,007 files | Baseline | Probe |
| --- | ---: | ---: |
| Process CPU | 3.273 s | 3.337 s |
| Wall time | 3.537 s | 3.608 s |
| Main SQLite files | 142,147,584 B | 142,204,928 B |

84 local sites cost 56 KiB. Median CPU rose 1.97%. The ranges overlap.
Nine incremental WatchWorker batches covered an initializer edit, parameter
shadowing in both languages, duplicate fields, Unicode, two renames and
two deletions. Compare against a clean rebuild after every step. The final
empty workspace had no files and no candidates.

On 174 historical requests, join the file digest, require a visible use
line, verify the current bytes, skip selected declarations and apply
the same budget. All projected replies matched cycle 78 exactly. Twenty
changed relative to the baseline. Over ten warm passes the median additional
CPU was 4.97 ms on 123.90 ms of inspection. This uses already open
read-only connections for the five eligible fixtures and skips the rest.
It excludes cross-file projection, connection setup and daemon scheduling.
The scratch table and instrumentation were discarded from the release.
