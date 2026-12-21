# Agent Guidance & API Adoption · Synapse 0.9

[Roadmap track 9](ROADMAP.md#agent-guidance--api-adoption) asks whether
agents can solve more tasks with less evidence traffic by choosing existing
capabilities better. Preserve two default tools, deterministic structural
evidence and explicit gaps. The agent decides what to investigate and when
to stop. Wording and hints remain experiments. [Cycle 4](GUIDANCE-0.9-04.md)
tested delivery and changed CLI ownership checks. The installation
risks below describe the v0.8.0 baseline.

[Cycle 5](benchmarks/GUIDANCE05.md) found no remaining adoption gap
for line on the four known-coordinate questions. Keep the v0.8.0
description. For a later independent variant C, test one short
constraint such as `compact: 2–3 symbols, omit focus` against the
unchanged contract. Five attempts combined compact with source focus,
including three single-symbol requests. Include valid compact batches
and single-symbol source controls. Measure both rejected calls and
useful batching. Keep placement comparisons separate.

[Cycle 7](benchmarks/GUIDANCE07.md) verified global text in isolated
Codex prompts and supplied it through a paired gateway. B eliminated
follow-ups on the complete UUID control. The incomplete control still
elicited the needed inspection. Free-start costs diverged by model.
Keep A and validate stopping on new contexts. F still requires
confirmed delivery of the retained layer.

[Cycle 8](benchmarks/GUIDANCE08.md) tested the compact constraint.
Both arms achieved 20/20 useful batches. The one rejected attempt
in A did not cover the reminder cost. Keep the v0.8.0 description.
The [exposure check](benchmarks/GUIDANCE08.md#exposure-check)
found client-side filtering invisible in gateway logs. Require full
output and confirm receipt before grading future comparisons.

[Cycle 113](navigation/NATIVE-0.9-113.md) tested a short file-selection
prefix against the 0.9 candidate. Sol selected fewer decoys, but setup
outweighed the savings. On Apple the reminder failed to prevent invalid
calls and unsupported values. Keep the existing description. Distinguish
a search that returned no match from a claim of absence when grading.

## Evidence behind the priorities

- [0.8 cycle 74](benchmarks/TRIAL74.md#voluntary-compact-inspection)
  changed only the inspect description on the cycle 73 engine. Ten more
  tokens per setup moved voluntary compact use from 0/16 to 8/16. Both
  arms passed 16/16 with 40 calls. Visible exchange fell from 70,324 to
  68,163 (3.07%). Six verification questions suggested handles and two
  controls explicitly requested structure. Adoption clustered by session.
  The separate ranking experiment cannot be added to this effect.
- [0.8 cycle 77](benchmarks/TRIAL77.md#agent-results) changed both accepted
  arity and wording. Sol chose triples on 2/4 supplied-handle verification
  tasks and 1/4 free starts. Astra chose 4/4 in each. Both retained 10/10
  per arm. Sol saved 4.78% with calls falling 22 → 20. Astra saved 8.04%
  with calls rising 18 → 19. Model and assignment direction were coupled.
  The packaged skill was outside the gateway. This evidence supports
  testing delivery separately. It cannot isolate a wording effect.
- [The token ledger](TOKEN_SAVINGS.md#what-survived-agent-follow-ups)
  includes contrary evidence. The combined changes in 75 cost 1.81% more
  on free starts. Explicit compact guidance in [76](benchmarks/TRIAL76.md)
  cost 3.55% more with 24/24 → 23/24 and an inconclusive token result.
  Extra declaration rows helped targeted questions in 78. On
  [free starts in 79](benchmarks/TRIAL79.md) neither solver cited them
  and costs rose 1.97% and 6.22%. The two extra calls were rejected
  before any added row appeared. Avoid attributing the entire change to hints.
- Separate a fixed replay, a voluntary route and a billed session.
  The 24.95% triple replay reduction in 77 concerns replies on fixed
  requests. The 51.24% Go path gain concerns a different release interval
  and known endpoints. Neither predicts incremental savings over v0.8.0.

## Delivery audit at v0.8.0

Compared `v0.7.0` and `v0.8.0` with `git diff` and checked the 0.9
worktree at `235d87a`. At that revision production sources match `99a123c`. The two
snippets and managed skill are package data. A file being installed
does not establish that the client loaded it.

| Layer | What ships and what changed | Responsibility to test |
| --- | --- | --- |
| [Global snippet](../src/synapse/adapters/global-instructions-snippet.md) | Unchanged. Facets, orient, inspect, coverage and bounded fallback. No task-to-mode guide. | When to use Synapse, one short choice rule and when to stop. |
| [Project snippet](../src/synapse/adapters/project-instructions-snippet.md) | Four lines added for focus, path, source excerpts, line and snippet. No compact, DI or preview advice. | Repository-specific overrides and fallback for clients missing the global layer. |
| [Managed skill](../src/synapse/skills/synapse-code-context/SKILL.md) | Revised. Covers compact pairs/triples, path, line, snippet, evidence, risk checks and gaps. No DI or cold preview recipe. | Detailed method, examples, evidence semantics and recovery on demand. |
| [Server instructions](../src/synapse/mcp/instructions.py) | Revised. Covers focus including impact, line, snippet and path with source. No explicit compact or DI rule. | Stable cross-tool contract and evidence limits. |
| [Tool descriptions](../src/synapse/mcp/tools.py) | Revised. Orient covers cold preview. Inspect already recommends compact after a miss or for verification, default for hierarchy, and documents DI, impact, snippets and continuation. | Legal combinations, short contrasts between applicable modes and failure behavior. |
| Responses | Coverage, rejection fields, paths and continuation selectors already guide follow-up. | Show an available action only if it contributes new information. |

### Static cost

Measured locally on Python 3.14.4 with tiktoken 0.14.0, `o200k_base`.
Count each string separately. The last column uses the repository
estimator for its own tests. The two measures are not interchangeable.

| Surface | Tokens | Estimated / ceiling |
| --- | ---: | ---: |
| Global snippet | 372 | 405 / 500 |
| Codex project snippet | 642 | 699 / 700 |
| Packaged skill | 936 | 1,092 / 1,100 |
| Evidence reference | 498 | 588 / 600 |
| Server instructions | 624 | 742 / 750 |
| Two default tool schemas | 743 | 773 / 800 |

Use `global_snippet()`, `project_snippet("codex")`, the packaged
Markdown files, `SERVER_INSTRUCTIONS` and the [gateway](benchmarks/trial68.py)
serialization of registered default tools (name, description, inputSchema)
via `research.benchmarks.trial.wire`. The serialized instructions and
tools together cost 1,394 tokens before adding a question. The individual
descriptions cost 107 and 326 tokens and are already in the schema.
The [schema test](../tests/mcp/test_schema_budget.py) sorts JSON keys
and counts 744 tokenizer tokens with the same estimate. Respect its
800 estimated limit and the [text ceilings](../tests/cli/test_managed_workflow.py).
Replace existing text before considering additions. Recount actual
rendered client inputs, including wrappers, instead of summing this table.

### Installation, detection and safe refresh

- [Package updates](../src/synapse/cli/updates.py) check releases and can
  invoke a confirmed pinned uv tool install. A background check can issue
  a notice. Neither reapplies adapter files. Restart the MCP client for
  the new server and schemas. A running client may cache descriptions.
- [CLI entry points](../src/synapse/cli/main.py) separate global
  `synapse install <agent>` and project `synapse setup <agent>`. Reapply the relevant scope for copied content. Global install
  previews before writing and supports `--dry-run`. Setup also indexes,
  configures MCP and starts watching. Check capability and opt-out flags
  before interpreting an absent layer. Global install alone leaves the
  project copy unchanged.
- [Adapter registry](../src/synapse/cli/adapters/registry.py) and
  [paths](../src/synapse/cli/adapters/paths.py) select locations and
  supported surfaces. Codex has both instruction scopes. Cursor lacks
  global instructions. Some agents share AGENTS.md or a skill directory.
  [Doctor](../src/synapse/cli/doctor.py) checks for a project block and
  advertised server instructions. Presence does not establish freshness.
- [Skill installation](../src/synapse/cli/adapters/skills.py) compares
  managed file hashes and desired content, updates unchanged older copies
  and rejects edited managed files or new path collisions without force.
  Legacy marker migration is a distinct case. Test it separately.
- [Instruction blocks](../src/synapse/cli/adapters/instructions.py) use
  legacy paired markers first, then a recognized heading through the
  [next heading or EOF](../src/synapse/cli/marker_blocks.py). A replacement
  can remove local paragraphs in that span. Dedicated files normally
  reject differing content without force. Global install passes
  `force=True` for instructions in both preview and execution, even when
  the user omitted the flag. Cline and Kiro have dedicated global files.

**Reproduced with disposable homes.** Export the v0.7.0 src tree to a
temporary directory. Set HOME, CODEX_HOME, KIRO_HOME and SYNAPSE_DATA_DIR
inside the fixture. Use its Codex project/global instruction and global
skill installers, then switch to v0.8.0. Exercise global CLI install
offline without hooks, stubbing the missing-grammar check. Test project
instruction installation and the doctor instruction check directly.

1. Doctor reported the old project block as OK. Global dry run predicted
   a skill update and wrote nothing. Reinstall updated the unmodified skill
   and left the project snippet old. Project reapplication updated it.
2. A local paragraph inside the Codex block disappeared on reinstall.
   Text before the block and after another heading survived. A modified
   managed skill blocked reinstall and retained its local changes.
3. A user-only Kiro steering file survived dry run and was replaced by
   global install without an explicit force flag.

**Safety gate.** Do not automate rewriting on upgrade. First test a
read-only status per agent and scope against exact known renderings or
a trusted previous manifest. Distinguish current, known old, edited,
ambiguous, absent and unsupported. A heading alone cannot prove ownership.
Require a preview and preserve unknown or modified bytes. Cover partial
or duplicate markers, legacy migration, shared paths, links, user notes,
owned files, opt-outs, repeat installs and uninstall. Verify zero writes
on conflicts, dry runs and package-only updates. Treat removing the
implicit global force as a separate compatibility decision with fixtures.
Do not run an update or installer on a user's real files for this study.

## Proposed experiments

### A. Navigation choices

Use these as candidate decisions and negative controls. Do not send the
whole table to every agent. Start with one choice per comparison.

| Evidence still needed | Candidate choice | Control or stopping condition |
| --- | --- | --- |
| A call chain between known symbols | `mode="path"` for two endpoints or a required via | A miss is inconclusive. Add `focus="source"` only for needed POSIX caller excerpts. Check omissions and search limits. |
| Source and one-hop evidence for two or three known symbols | Batch plain selectors with `mode="compact"` and omit focus, coordinates and continuations | After a path miss, use only if endpoints still matter. Use default for hierarchy or siblings. Keep one selector for a single relevant declaration. |
| Incoming change impact | `focus="impact"` for callers and references | Distinguish references from proven calls. Check language coverage before interpreting empty groups. |
| A known use outside the visible window | One containing symbol and `line` | If the relevant lines are already visible, stop. For contiguous reading with no known line, send `src.next` alone. |
| A specific Python call on POSIX | `mode="snippet"` with line, adding a returned byte column if ambiguous | On rejection try the line alone. A header may not prove the entire guard. |
| TypeScript registration candidates | `mode="di"` with one supported service token or matching interface on POSIX | Preserve skipped and non-exhaustive evidence. Registration does not prove execution. |
| Early source on a cold POSIX root | `preview=true` when partial evidence can answer a first question | Wait for indexing when complete indexed relations are required. Charge the later wait and any repeated calls. |
| A missing facet | Follow a returned handle or refine terms or scope on a crowded result | Avoid repeating identical orient or rereading source. A new term, narrower scope, changed snapshot or lost context can justify recovery. |
| A guard, runtime binding or exact value beyond structural evidence | One bounded continuation or targeted file lookup for the named gap | Stop when the evidence suffices. Label unresolved hypotheses explicitly. |

The first candidate replaces part of the inspect description within
budget. **“Known use? Pass its containing symbol and line. Use src.next
alone to read forward.”** Keep the one-based convention,
incompatible parameter rules and rejection checks. Include known-use,
sequential continuation, already-visible and truncated-guard controls.
Score correct stops as well as requests.

### B. Conditional hints

First count eligible results and existing cues. Try improving an existing
field or description before adding bytes. Compare a bare response, a
short cue and only then an optional structured representation such as
`{"hint":{"mode":"compact","reason":"path_not_found"}}`. The latter
is an example for replay, outside the shipped protocol.

| Observable result | Candidate cue to evaluate |
| --- | --- |
| Path miss with two or three resolved selectors | Optional compact endpoint inspection if further evidence is needed |
| Known use with a containing handle | Line window, or snippet for a supported Python call |
| Truncated source with a continuation | Prefer the existing `src.next` field |
| Crowded results with a known scope | Refine with `path_scope` |
| Supported TypeScript service token | DI candidates |
| Explicit impact request | Make incoming groups easy to identify before prompting another call |

Derive eligibility deterministically from the request and result. Never
infer user intent, make a follow-up mandatory or issue another call.
Suppress redundant advice, including a separate hint duplicating an
existing selector. Replay the exact wire budget and reject displaced
source, handles, sites or coverage. Include already-solved, unsupported,
ambiguous and limited-search controls. A smaller conditional payload
still loses if it generates unnecessary follow-ups.

### C. Placement and duplication

Build a client-by-layer matrix for global only, project only, both,
neither, optional skill and missing server guidance. Record configured,
advertised and actually observed layers separately. Mark unknown visibility
unknown. Test Codex with both scopes, a client like Cursor without global
instructions and a schema-only gateway. Include cold and warm sessions,
skill invoked and absent, shared paths, stale copies and client restart.
Remove one duplicate at a time. Preserve evidence limits wherever the
remaining layers cannot be guaranteed. A gateway that never supplies a
snippet cannot measure its adoption effect.

### D. Refresh

Run the [installation cases](#installation-detection-and-safe-refresh)
before shipping new guidance. Compare package-only upgrade, client
restart, global reinstall and project setup as separate operations.
Validate both managed instruction text and installed skill files. Keep
the release checker independent of any future content reconciliation.

## Comparison plan

| Variant | Only deliberate difference from the paired control |
| --- | --- |
| A | Stable v0.8.0 source, schemas and actual instruction layers for the client under test |
| B | Replace a global paragraph with a shorter choice or stopping rule |
| C | Change one tool description, starting with line versus continuation |
| D | One eligible, optional response cue after checking existing fields |
| E | Combine winners only. Compare against the strongest single change, then against A |
| F | Relocate or remove one duplicated passage while preserving the underlying advice |

Cycles 4–8 covered delivery, line wording, stopping and compact constraints.
Test F before D if duplication dominates. Gate D on observed unrecovered misses and test E last. Avoid
a six-way run. A failed candidate leaves its production layer unchanged.

### Fixed paired protocol

1. Follow [CODEX_AB](benchmarks/CODEX_AB.md#fixed-paired-blocks) and
   the [evaluation skill](../.agents/skills/ab-eval/SKILL.md). Freeze
   source tags, index and grammar state, client exposure, tasks, expected
   behavior, ordered sites, call limits, repeats and decision rules.
   Self-test the gateway and replay recorded replies before judging.
2. Keep two strata. Supply handles for mode choice and hierarchy controls.
   Give **free starts** only the question and client context, no suggested
   terms, handles or modes. Prioritize free starts for adoption decisions.
   Extend the existing 50–100 task suite plan with held-out projects and
   controls. Start with real impact, flow and multi-file tasks on pinned
   projects. Include valid stops, negative evidence and recovery cases.
3. No randomized scheduling. Run fixed numerical order, alternate arms
   in a/b, reverse in c/d. Run both directions **within each model**
   where available, with fresh isolated sessions and fixed effort.
   Report Sol and Astra separately. Avoid exposure to both global texts
   in one persistent client by resetting client state between assignments.
   Use an independent blind judge before joining labels. Check ordered
   file and line evidence mechanically against returned and frozen source.
4. Record correctness, evidence accuracy, joint successes, unsupported
   claims, time to first useful evidence, total elapsed time, MCP calls,
   reads and grep. Count invalid combinations, repeated and redundant
   calls, successful recoveries per eligible miss and voluntary use
   per eligible task for each mode. Judge appropriateness separately
   from frequency. Record useful repeat orientations and necessary reads.
5. Count setup (including question, instructions and schemas), tool
   requests, replies, manual evidence, retries and submitted answers
   once using the same tokenizer. Charge loaded skill and reference
   text at delivery. Keep canonical visible exchange comparable with
   past trials and report additional client context and actual usage
   separately when available. Model one-task and long sessions with
   actual load frequency and any history replay. Report total cost,
   cost per correct answer, failures and results without the largest
   saving. Added fixed context must be repaid by avoided work.
6. Treat 5–15% less total interaction cost against **v0.8.0** as a
   research target. The older 25–35% task-input goal has a different
   baseline and scope. Require preserved or better correctness and
   evidence accuracy, fewer unnecessary calls, minimal persistent
   overhead and two default tools. Diagnose mixed results before any
   rerun. Keep private logs in ignored storage and record measured
   effects in [TOKEN_SAVINGS](TOKEN_SAVINGS.md) with their own denominators.
