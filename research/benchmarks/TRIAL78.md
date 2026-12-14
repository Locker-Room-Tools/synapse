# Cycle 78 · Short declarations in inspection

## Missing evidence

Base `64de851`. Inspect the stored references at each use before changing
projection. The three original examples have **no outgoing reference**
to the intended declaration at the relevant use. Increasing the number
of returned references could not recover them.

- NodaTime's Duration.FromSeconds(double) uses MinDays and MaxDays on
  Duration.cs lines 1013 and 1014. Each name has three declarations across
  Duration, Instant and CalendarSystem. The relevant fields are on lines
  81 and 80 of Duration.cs. The graph already resolves some qualified
  member accesses elsewhere, including references in tests.
- In Go UUID, null.go line 14 declares jsonNull as a package **variable**
  initialized with a byte slice. The returns from MarshalText and MarshalJSON
  on lines 85 and 106 have no stored edge to that variable. Show the
  initializer as source. Its runtime value could change.

## Experiment

The [projection](../navigation/declarations78.py) runs on frozen inputs.
One path follows visible exact or scoped member accesses to single-line
C# const fields. For a second path, the probe considers an unqualified
name only once in the entire worker, checks the same file and container,
requires a unique sibling declaration and checks the tree-sitter node
at the occurrence. The supported shapes are C# arguments with simple
expression wrappers and Go identifiers directly in a return list.
These are conservative structural candidates without compiler validation.

The probe verifies indexed hashes before showing text, limits each answer
to two declarations of up to 112 characters each and returns the original
bytes when the additions would exceed the budget. It does not modify
stored edges, add file table entries, drop existing evidence or evaluate
initializers. Its second read session is suitable only on frozen indexes.
The scope checks are deliberately incomplete. For example, repeated uses,
other files with bare names, multiline declarations and complex shadowing
need separate treatment.

Use the [fixed paired protocol](CODEX_AB.md#fixed-paired-blocks) and
[trial78](trial78.py) with the same server on both sides. The candidate
adds declaration rows with file index, line and text after ordinary
inspection. No extra instructions, tools or schema changes. The two
arms receive identical setup, including any suggested handles. Tasks
5, 6 and 10 start with free orientation. Allow six evidence calls.
Sol (`gpt-6.2-sol` high) uses sessions a/b. Astra (`gpt-6.3-astra` high)
uses c/d with reversed assignments. Each solver sees all ten tasks in
numerical order with alternating arms.

Tasks 1–2 target local bindings and 3–6 target stored references. The
questions deliberately ask for declaration sites. Tasks 7–8 need no
initializer despite eligible declarations. Tasks 9–10 cover other
languages. This mix overrepresents the potential benefit.

## Agent results

All 40 traces replayed exactly. Terra (`gpt-6.1-terra` xhigh) judged
behavior against the [key](TRIAL78_KEY.md) blind to assignment. Check
ordered sites separately against the frozen task definitions. All 104 submitted sites were visible in the
evidence and matched the files. Each model scored 10/10 on both arms.

Count canonical requests, replies and submitted answers in `o200k_base`.
Setup includes the question, instructions, tool schemas and any handles
once per task. Exclude shell wrappers, solver directions, receipts, history
replay, reasoning and grading. Count evidence calls after setup, including
failed attempts. The blocks share tasks and have opposite assignments.

| Metric | Sol baseline | Sol candidate | Astra baseline | Astra candidate |
| --- | ---: | ---: | ---: | ---: |
| Ordered sites | 10 | 10 | 10 | 10 |
| Behavior | 10 | 10 | 10 | 10 |
| Joint successes | 10 | 10 | 10 | 10 |
| Evidence calls | 18 | 13 | 20 | 13 |
| Orientations | 3 | 3 | 3 | 3 |
| Inspections | 14 | 10 | 15 | 10 |
| Reads | 1 | 0 | 2 | 0 |
| Errors | 1 | 0 | 2 | 0 |
| Setup | 14,577 | 14,577 | 14,577 | 14,577 |
| Evidence replies | 18,163 | 12,986 | 15,710 | 12,683 |
| Requests | 703 | 549 | 725 | 533 |
| Answers | 706 | 740 | 716 | 718 |
| Visible exchange | 34,149 | 28,852 | 31,728 | 28,511 |

| Task | Sol tokens | Sol calls | Astra tokens | Astra calls |
| --- | ---: | ---: | ---: | ---: |
| Duration bounds | 5,577 → 2,595 | 2 → 1 | 3,361 → 2,593 | 2 → 1 |
| UUID initializer | 2,486 → 2,181 | 2 → 1 | 2,365 → 2,166 | 2 → 1 |
| LocalInstant sentinels | 3,361 → 2,749 | 3 → 1 | 3,366 → 2,758 | 3 → 1 |
| Serilog context | 3,292 → 2,368 | 2 → 1 | 3,351 → 2,370 | 3 → 1 |
| Validator default | 3,385 → 3,637 | 2 → 2 | 3,491 → 3,491 | 2 → 2 |
| LocalDate epoch | 4,783 → 3,909 | 2 → 2 | 4,567 → 3,758 | 3 → 2 |
| IncludeAllRuleSets | 2,369 → 2,397 | 1 → 1 | 2,369 → 2,398 | 1 → 1 |
| Instant seconds | 2,845 → 2,913 | 1 → 1 | 2,846 → 2,914 | 1 → 1 |
| Click cleanup | 2,991 → 2,994 | 1 → 1 | 2,991 → 2,994 | 1 → 1 |
| base64 helpers | 3,060 → 3,109 | 2 → 2 | 3,021 → 3,069 | 2 → 2 |

- Visible exchange fell **15.51% for Sol** and **10.14% for Astra**.
  Each model cited all six added sites in tasks 1–4. All four questions
  took one inspection each with the probe. For Duration alone Sol avoided
  an inspection of the parent type and Astra avoided a file read.
- Three baseline requests tried compact mode on a single symbol.
  Dropping the affected pairs per model (Sol 3, Astra 3 and 4) leaves
  savings of 15.22% and 6.51%. Tasks 1–2 alone saved 40.77% and 16.89%,
  with four calls falling to two in both blocks.
- On tasks 5–6 both candidate solvers selected the declarations themselves
  alongside the methods. The projection added nothing. Differences there
  reflect solver choices, including the use of compact inspection.
- On controls 7–10, calls stayed at five for each model and visible cost
  rose 1.31% and 1.32%. Three extra declarations per solver on 7–8 went
  uncited. No declaration appeared on the Python and Rust controls.
  These last two questions come from cycle 77.

## Cost outside the trial

Inspect every indexed method or function declaration outside test and
generated paths in the five C# and Go fixtures, one selector per request.
Compare with the projected replies on the same frozen files. Check each
added line against the file, the final character cap and equality of all
other fields except the size estimate.

| Fixture | Inspections | Changed | Declarations | Extra reply tokens |
| --- | ---: | ---: | ---: | ---: |
| NodaTime | 2,112 | 143 | 181 | 5,370 |
| Serilog | 646 | 25 | 27 | 810 |
| FluentValidation | 538 | 12 | 12 | 353 |
| Go UUID | 72 | 2 | 2 | 50 |
| pflag | 689 | 1 | 1 | 29 |
| **Total** | **4,057** | **183** | **223** | **6,612** |

Stored references changed 131 replies. Local candidates changed another
52. Average overhead was 1.63 tokens per inspection, or 36.13 per changed
reply. This checks source fidelity and cost. It does not establish that
all 223 bindings are correct or useful.

## CPU and preparation

Replay all 174 successful inspection actions from cycles 75–77.
The original replies reproduced exactly. The prototype increased reply
tokens from 234,236 to 235,092 (+0.37%). All 20 changed replies involved
the local cases above. Stored edges alone changed none. Five warm passes
gave median process CPU of 130.85 ms for all original inspections and
104.96 ms extra for projection, including the second index session,
source verification and conditional parsing.

In a separate timing probe, precompute local candidates for the frozen
fixtures in an in-memory SQLite table. Store owner handle, path, use and
declaration lines, text and file digest. Reuse one file roster and parse
tree per file. The 84 candidate sites occupied 28 KiB including SQLite
pages. On replay require a visible use line and a current file hash,
skip already selected targets, deduplicate and apply the same limits.
The precomputed local projection matched all 174 projected replies.

| Median CPU across five passes, 174 actions each | Time |
| --- | ---: |
| Original inspection | 126.17 ms |
| Additional on-demand projection | 77.21 ms |
| Additional precomputed local lookup | 5.52 ms |

This last measurement is optimistic. It uses warm in-memory storage,
excludes preparation and invalidation, and exercises no cross-file additions.
It gives no estimate of production index growth or cold indexing cost.

## Decision

Keep the [probe](../navigation/declarations78.py) offline. The clearest
benefit came from giving the agent the method handle and explicitly
requesting a declaration. Test precomputed local bindings on disk, with
watch edits and questions that leave the agent free to choose its first
symbols. Reuse the indexing parse where possible. Measure cold CPU,
database size and warm reads before considering a default change.
