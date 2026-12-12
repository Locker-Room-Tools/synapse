# Context efficiency

**Current decision** · Keep the full handles and character cap.
[Cycle 3](#cycle-3) recovers missing imports given a file and module name.
[Cycle 4](#cycle-4) tests session-bound integers across three calls.
The cheaper token estimate still misses nine over-budget triples.
[Cycle 5](#cycle-5) tests column selection and session mix-ups.

## Cycle 1

2026-12-12 · Synapse source snapshot `b6ee279`, rendered by `c82a8ab`
(same `src/` as v0.7.0, `36e710a`). The prebuilt Python index contains 174
files and 3,779 symbols. One paired replay used an Apple M4, Python 3.14.4,
SQLite 3.50.4, tree-sitter 0.27.0, tree-sitter-language-pack 1.28.1 and
tiktoken 0.14.0 with cached `o200k_base`. No timing comparison.

### First decision

Keep the default for now. Nearest peers make related functions easier to
locate in this sample. Removing every import also removes useful locations
that even an exact module name cannot recover through scoped orientation.
Next, compare a mixed roster with a bounded import lookup. Include files with
many imports, aliases and multiline imports. Require preserved relation
sites, source prefixes and exact omission counts, then measure total task
cost at matched answer quality before considering a runtime change.

### Paired replay

The default renders up to ten other top-level symbols in source order.
The offline candidate replaces that list before budget enforcement with up
to three other top-level non-imports sorted by absolute start-line distance,
line and stable ID. A bounded result does not imply a bounded SQLite scan.
Both arms run the normal renderer. The prototype still performs the original
roster read. It changes no installed code.

The sample uses indexed production declarations with callers in both
production and tests, singly and in consecutive non-overlapping triples.
The last target has no complete triple. All costs below count tool
response text only, excluding prompts, tool inputs and model reasoning.

| Requests | Roster | Tokens | Selected | Visible | Imports | Non-imports | Repeats | Omitted |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 232 singles | Default | 291,133 | 2,200 | 2,200 | 1,741 | 459 | 0 | 4,603 |
| 232 singles | Nearest | 245,507 | 639 | 639 | 0 | 639 | 0 | 6,164 |
| 77 triples | Default | 231,846 | 2,196 | 1,419 | 1,057 | 362 | 689 | 5,380 |
| 77 triples | Nearest | 204,512 | 637 | 455 | 0 | 455 | 105 | 6,344 |

Inspection tokens fell 15.7% for singles and 11.8% for triples. Selected
counts precede normal budget drops. Repeats count visible handles already
shown as siblings for an earlier anchor in that batch. The replay checks
each visible list and exact omitted count against all eligible same-file
symbols, including filtered imports. That independent check loads the
pinned index's declaration metadata in memory.

All 2,911 single and 2,873 triple relation sites survived with the same
multiplicity, endpoints, direction, file paths, lines, resolution, confidence
and usage. All 232 and 231 source prefixes survived respectively. The
42 single hypotheses remained unchanged. Triples gained nine hypotheses
(33 to 42) and no relation sites. The replay compares file paths after
expanding local file-table indices.

### Labeled discovery

[The 12 probes](probes.csv) are hand-picked examples, each starting with
one known anchor. Success means a followable target handle appears in the
response. A missed target gets one extra `orient` with its exact indexed name
and the known file path. This generously assumes the target name is known.
A repeated anchor counts separately for each question. These are frozen
evidence checks. They do not measure autonomous search or answer quality.

| Targets | Roster | Visible on inspect | Extra calls | Unresolved | Inspect tokens | Recovery tokens | Total tokens |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Functions and constants | Default | 3/8 | 5 | 0 | 11,094 | 869 | 11,963 |
| Functions and constants | Nearest | 6/8 | 2 | 0 | 9,389 | 342 | 9,731 |
| Imports | Default | 4/4 | 0 | 0 | 6,694 | 0 | 6,694 |
| Imports | Nearest | 0/4 | 4 | 4 | 5,865 | 480 | 6,345 |

Five additional functions became visible and two constants disappeared.
For example, starting at `project_snippet` exposes `global_snippet` with
nearest selection. Starting at `enforce_budget` loses `CHARS_PER_TOKEN`.
The four import probes cover hashing, parser entry points, tree-sitter
and the gitignore pattern type. Even with the exact indexed module names,
scoped orientation returned none of those four handles.

### Bounded fallback for import lines

For each import question, use the inspected file path in the pinned
checkout and run this command once (ripgrep 15.2.0).

```sh
rg -n --no-heading --no-filename --color never -m 10 --max-columns 160 '^(from|import)\s' "$path"
```

With no hint about the module name this returned all four expected import
lines. Raw stdout, including the final newline, cost 16 tokens for
`handles.py:14`, 98 for `pipeline.py:21`, 102 for `parser.py:10` and 86
for `ignores.py:23`. Going directly to this fallback costs four shell
calls and 302 response tokens. It recovers locations only. A module beyond
the first ten matches, a long line or a multiline binding can still be
missing. A matching line carries no Synapse handle or resolution evidence.

Across the four import probes, candidate inspections followed directly
by this search cost 6,167 response tokens. Trying orientation first brings
that to 6,647 tokens and eight extra calls. The default showed all four
handles in the initial 6,694 tokens.

## Reproduce

From the repository root with development dependencies, Python grammar,
tiktoken and its `o200k_base` data already cached, create a fresh archive
and isolated index once. Skip this block for an existing pinned index.

```sh
export SYNAPSE_DATA_DIR="$PWD/.ai/workspaces-data"
mkdir -p .ai
mkdir .ai/pinned-synapse
git archive b6ee279 | tar -xf - -C .ai/pinned-synapse
PYTHONPATH=src .venv/bin/python -m synapse index .ai/pinned-synapse
```

Run the replay with the current renderer. The JSON includes per-probe results.

```sh
export SYNAPSE_DATA_DIR="$PWD/.ai/workspaces-data"
PYTHONPATH=src:. uv run --offline --frozen --extra dev --with tiktoken==0.14.0 \
  python -m research.context.replay .ai/pinned-synapse > .ai/context-replay.json
.venv/bin/ruff check research/context
.venv/bin/ruff format --check research/context
MYPYPATH=src .venv/bin/mypy --strict --explicit-package-bases research/context
.venv/bin/python -m pytest -q research/context
```

## Cycle 2

2026-12-12 · Replay `d879137`, pinned corpus `b6ee279`, same machine and
package versions as cycle 1. Run the [reproduction commands](#reproduce)
above to obtain all four arms. The comparison rules were recorded at
`af75dc6` before the new measurements. This is a response-cost comparison.
SQL limits bound the returned candidates but can still require a scan and
sort. No runtime code changed.

### Comparison plan

Use the same pinned index, 232 singles, 77 triples and [12 probes](probes.csv)
with the renderer at `4db7cc9`. A control replay reproduced the first cycle's
inspection token counts for both rosters. Freeze the following choices before
measuring the new arms.

- **Mixed** takes the nearest three non-imports and the first two imports in
  source order. Interleave them starting with a non-import, skipping empty slots.
- **Structural** uses the same slot limits and order. Rank non-imports by
  whether a relation already shows their handle, then whether their kind
  matches the anchor, then distance. Prefer unseen handles and matching kinds.
  Rank imports by distance. Break distance ties by start line and stable ID.

Apply both selections before the usual budget loop. Count overlap with
relation handles again on the final response, since budget drops can change
visibility. Keep repeated siblings across anchors separate from this measure.
Check every omitted count against all eligible peers. Compare normalized
relation sites and hypotheses with multiplicity and preserve source prefixes.
Report response tokens including follow-ups, keeping exact-name recovery
separate from the bounded import-line search. Only the former can recover a
handle. Neither measures autonomous task completion.

### Inspection results

The counts below split visible siblings into imports and other declarations.
Overlap counts siblings whose handle also appears in a visible relation of
the same anchor, once per sibling regardless of site count. Repeats count
handles shown as siblings of earlier anchors within a request.

| Requests | Roster | Tokens | Saved | Selected | Imports | Others | Overlap | Repeats | Omitted |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 232 singles | Default | 291,133 | — | 2,200 | 1,741 | 459 | 27 | 0 | 4,603 |
| | Nearest | 245,507 | 15.7% | 639 | 0 | 639 | 86 | 0 | 6,164 |
| | Mixed | 258,484 | 11.2% | 1,100 | 461 | 639 | 86 | 0 | 5,703 |
| | Structural | 259,680 | 10.8% | 1,100 | 461 | 639 | 14 | 0 | 5,703 |
| 77 triples | Default | 231,846 | — | 2,196 | 1,057 | 362 | 13 | 689 | 5,380 |
| | Nearest | 204,512 | 11.8% | 637 | 0 | 455 | 49 | 105 | 6,344 |
| | Mixed | 213,328 | 8.0% | 1,096 | 323 | 446 | 46 | 259 | 6,030 |
| | Structural | 213,916 | 7.7% | 1,096 | 322 | 443 | 11 | 268 | 6,034 |

Across all arms, the independent roster check matched pre-budget selections,
visible ordered prefixes and exact omissions. The normalized relation sites
matched with multiplicity (2,911 singles, 2,873 triples). The 232 and 231
source prefixes preserved all 3,551 and 3,158 lines. All arms returned 42
single hypotheses. Each alternative kept the 33 triple hypotheses and added
nine. Structural ranking reduced relation overlap compared with mixed
selection, but repeated nine more sibling handles across triple anchors.

### Discovery and follow-up costs

Each row starts with 12 inspections. The first two columns of results count
immediately available handles. Each miss gets one exact-name scoped
orientation. Every unresolved handle is an import.

| Roster | Declarations | Imports | Extra calls | Unresolved | Inspect tokens | Orient tokens | Total tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Default | 3/8 | 4/4 | 5 | 0 | 17,788 | 869 | 18,657 |
| Nearest | 6/8 | 0/4 | 6 | 4 | 15,254 | 822 | 16,076 |
| Mixed | 6/8 | 1/4 | 5 | 3 | 15,935 | 705 | 16,640 |
| Structural | 6/8 | 2/4 | 4 | 2 | 15,993 | 582 | 16,575 |

Both new arms found the same six functions as nearest and lost the two
constants. Mixed exposed `hashlib`. Structural also exposed the gitignore
pattern module. Neither exposed the pipeline parser import or `tree_sitter`.
Lower totals here include unresolved questions, so they cannot demonstrate
savings at equal answer quality.

If the task accepts a location, use the bounded search directly for import
misses and keep scoped orientation for declaration misses. This replaces
four, three and two orientation calls with the same number of shell calls,
costing 302, 286 and 200 shell response tokens for nearest, mixed and
structural respectively. Across the 12 probes these routes cost 15,898,
16,563 and 16,535 tokens. Searching only after trying orientation adds
those shell calls to the table and raises totals to 16,378, 16,926 and
16,775 tokens. Neither route restores a missing import handle.

### How much import evidence does the line search recover?

The [bounded search](#bounded-fallback-for-import-lines) still found all four
labeled import locations for 302 tokens across four calls. Three statements
fit on one line. The result for `pipeline.py:21` ended with an opening
parenthesis and omitted the five names on lines 22–26.

To test a wider sample, run that same command once per Python file with at
least one top-level import under the pinned checkout's `src/`. Use Python
3.14.4's `ast.parse` and count direct `ast.Import` and `ast.ImportFrom` nodes
in the module body. Each node counts once regardless of how many names it
binds. Match each numbered output line to its exact source text. A header
requires the node's `lineno`, a complete statement requires every line
through `end_lineno`. Count raw stdout with `o200k_base` separately per call.
The alias subset includes nodes with any nonempty `asname`. Subsets overlap.

| Statements | Files | Total | Headers found | Complete statements | Response tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| All | 74 | 474 | 423 | 366 | 4,496 |
| In files with over ten imports | 13 | 181 | 130 | 109 | 1,327 |
| Multiline | 33 | 69 | 57 | 0 | 2,562 |
| With aliases | 4 | 7 | 6 | 5 | 368 |

The ten-match cap skipped all 51 missing headers. For example, the tenth
import in `parser.py` starts at line 23 and hides its alias on the next line.
The eleventh at line 26 is missing entirely. This sweep measures file
contents independently of the 12 probes. Its 74 calls are separate from
the per-probe recovery costs.

## Cycle 3

2026-12-12 · Renderer `56e9c72`, source archive `b6ee279`, same cached Python
index, hardware and versions as cycle 1. Use the [pinned setup](#reproduce).
Run from this worktree with the tokenizer and encoding cached locally.

```sh
. .ai/env.sh
export SYNAPSE_NO_IGNORE_BOOTSTRAP=1 PYTHONPATH=src:.
uv run --offline --frozen --extra dev --with tiktoken==0.14.0 python -m research.context.recovery .ai/pinned-synapse
uv run --offline --frozen --extra dev --with tiktoken==0.14.0 python -m research.context.cost .ai/pinned-synapse
```

All figures count compact JSON response tokens with `o200k_base`. The pilots
measure frozen evidence. They exclude prompts, tool inputs and decisions
made by an agent. The three experiments overlap and their savings cannot be added.

### C1 · Recover a complete import from a known file and module

Repeat the 12 questions, starting from the same known anchors. Keep the
scoped orientation for declaration misses. For each missing import handle,
instead query the index directly by file and exact module. Charge one
simulated response per miss. The response includes up to four top-level
statements in source order, with handles, line spans, exact text, module,
path, indexed count and omitted count. Verify the file hash before reading
the indexed byte ranges. Omit statements over 1,024 bytes. These limits
bound the returned rows and text. Counting matches may scan more rows.

| Roster | Initial inspections | Follow-ups | Missing handles | Total tokens |
| --- | ---: | ---: | ---: | ---: |
| Default | 12 | 5 | 0 | 18,657 |
| Nearest | 12 | 6 | 0 | 15,914 |
| Mixed | 12 | 5 | 0 | 16,531 |
| Structural | 12 | 4 | 0 | 16,511 |

Structural recovered the parser and tree-sitter imports and saved 11.5%
on these questions. Success here requires a followable handle. An initially
visible handle can still lack the binding text. Agents may also lack the
module name, which this replay supplies.

Separately, query once per top-level AST import statement under `src/`.
Require one returned statement matching the entire Python AST source
segment and line range, plus a handle that resolves in the index. Alias
and multiline subsets overlap. This matches the containing statement,
including all bindings, without assigning separate identities to aliases.

| Subset | Calls | Complete matches | Tokens |
| --- | ---: | ---: | ---: |
| All | 474 | 466 | 36,097 |
| Multiline | 69 | 69 | 7,987 |
| Aliased | 7 | 7 | 1,061 |

All eight misses were `from __future__ import annotations`. No indexed
statement was available for these directives. The sample comes from the
same repository as the probes. Next, withhold module hints on unseen tasks
and measure how often a binding name alone recovers the right import.

### C2 · Identity across requests

[The churn projection](CHURN.md) shows a unique prefix silently changing
targets. Eleven digest characters happened to be unique here. Reject that
design for cross-call use. The other two candidates replace handles with
zero-based integers. Local numbers index a full handle legend attached to
each response. Tagged numbers index the sorted set of 3,779 handles.
Each tagged response carries a base64url BLAKE2b-128 digest of that set.
Reordering inputs is harmless. A changed set invalidates the mapping.

| Requests | Full handles | Eleven characters | Local legend | Tagged numbers |
| --- | ---: | ---: | ---: | ---: |
| 232 singles | 291,134 | 255,774 | 298,933 | 224,259 |
| 77 triples | 231,847 | 202,991 | 219,119 | 174,557 |

Tagged numbers cut response costs by 23.0% and 24.7% respectively.
The local legend increased single costs by 2.7% and saved 5.5% on triples.

All three variants decoded to the original serialized responses, preserving
source and continuation tokens. This is post-processing after budget drops.
The legend or digest is charged in every response. A tagged follow-up would
need the matching digest and a mapping built under one read snapshot.
The digest binds identities only. Source can change without altering that
set. Before adoption, measure mapping construction, decoder instructions,
follow-up inputs and retries after edits. Keep the installed handles.

### C3 · Character estimates on the original payloads

| Requests | Mean absolute error at 4 chars/token | At 3 chars/token | Actual over 2,400 | Missed at 4 | Missed at 3 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 232 singles | 341.0 | 52.6 | 0 | 0 | 0 |
| 77 triples | 858.1 | 184.2 | 74 | 74 | 9 |

Both estimates round up. Dividing by three flagged 65 triples without
false positives but still underestimated triples by 140.6 tokens on
average. Keep the 9,600-character inspection limit. This comparison
does not rerender after drops or test estimator CPU. Next, replay the
drop loop on held-out languages and orientations, measuring retained
evidence and CPU with the hard character ceiling enforced independently.

## Cycle 4

2026-12-12 · Numeric handles across calls, offline only. Renderer
`61bed23`, pinned Synapse archive `b6ee279`, same index and tokenizer as
[cycle 3](#cycle-3). From this worktree with the pinned setup, run

```sh
. .ai/env.sh
export SYNAPSE_NO_IGNORE_BOOTSTRAP=1 PYTHONPATH=src:.
uv run --offline --frozen --extra dev --with tiktoken==0.14.0 python -m research.context.trajectories .ai/pinned-synapse
python -m pytest -q research/context
```

### Cross-call protocol

A single process keeps a workspace table of up to 8,192 aliases. Each
number names one full handle and stable ID. A session nonce accompanies
each response and each numeric inspection. Only visible handles enter the
table. Check the full identity under the same SQLite transaction as the
inspection. Unrelated additions and deletions need no global rebuild.
Changed source with the same stable ID is allowed. Existing continuation
tokens carry their own freshness checks and stay untouched.

[Temporary SQLite tests](test_aliases.py) replace a declaration while a
reader holds a WAL snapshot. The old selector still resolves to its original
target in that transaction. The next transaction rejects it, even when the
old handle is forced onto a different stable ID. A new session, a cloned
workspace with identical rows, an evicted alias, and malformed or mixed
batches also fail closed. Evicted integers are never reassigned in-session.

### Paired trajectories

For each of 232 production targets with both production and test callers,
orient by its exact name. Pick its known handle only if visible in matches
or weak results. Inspect it, then inspect the first visible non-self callee,
falling back to the first non-self caller. This uses known identities to
disambiguate results. Agent accuracy remains unmeasured.
Each call opens a fresh read-only SQLite transaction. Compare the numeric
inspection with an independent full-handle inspection under that snapshot.
After restoring aliases, require byte-for-byte identical responses.

| Step | Calls | Full input | Full response | Numeric input | Numeric response |
| --- | ---: | ---: | ---: | ---: | ---: |
| Orient | 232 | 1,853 | 69,290 | 1,853 | 60,991 |
| Inspect | 232 | 5,001 | 291,134 | 5,444 | 222,086 |
| Follow | 232 | 5,046 | 264,238 | 5,413 | 200,847 |
| Total | 696 | 11,900 | 624,662 | 12,710 | 483,924 |

All 232 targets and 232 follow-ups resolved. All 696 responses round-tripped
and stayed within the existing character limits. The replay substitutes
integers after normal budget drops. It keeps existing budget metadata for
comparison. Other payloads with few handles could exceed the cap once the
nonce is added. A runtime implementation would need to budget that field.

Compact JSON arguments and responses cost 636,562 tokens with full handles
and 496,634 with aliases, down 22.0%. The session increases request cost.
For repeatability, the measurement fixes one 22-character nonce using the
cycle 3 digest as sample text. The actual codec uses a random 128-bit nonce.
A sample instruction adds 26 tokens, or 6,032 if repeated per task. Excludes
MCP envelopes, schemas, model reasoning and other prompts. As a sensitivity
check, one rejection before every first inspection adds 69,912 tokens.
This charges each failed request, a compact alias error and a repeat of the
original numeric orientation at the same token cost. It models retries and
does not estimate their frequency.

### Cost and decision

A warm scan of all 3,779 handle and ID pairs, validation, sorting, reverse
lookup construction and hashing took 3.469 ms median across 31 runs.
Median alias encoding took 139 µs across 696 calls. Decoding took 226 µs
across 464 calls, including the first SQLite lookup in a new transaction.
Timers exclude rendering and connection setup. These operations cover
different work and do not predict end-to-end latency. The table scales with
recent visible identities up to capacity. The full rebuild scales with the
entire symbol set. This corpus is smaller than the table limit.

Keep installed full handles. A valid selector is the pair of session and
integer. Transplanting an integer into another valid session can name
another symbol. The server cannot infer the original session from a bare
number. Before adopting a stateful protocol, measure larger repositories,
eviction and session mix-ups with real clients and include schema overhead.

## Cycle 5

2026-12-12 · Engine `676e52d` on archive `b6ee279`, the same Python
index and cached `o200k_base` tokenizer as [cycle 4](#cycle-4). Use the
[pinned archive setup](../navigation/SNIPPETS4.md#reproduction), then run

```sh
export SYNAPSE_NO_IGNORE_BOOTSTRAP=1 PYTHONPATH=src:.
uv run --offline --frozen --extra dev --with tiktoken==0.14.0 python -m research.context.columns "$root"
uv run --offline --frozen --extra dev --with tiktoken==0.14.0 python -m research.context.trajectories "$root"
python -m pytest -q tests/core/navigation/test_snippet.py research/context
```

### Python call columns

[The paired replay](columns.py) uses the same 2,477 exact or scoped
Python sites as the [line-only census](../navigation/SNIPPETS4.md).
Supply the one-based UTF-8 byte column of the callee identifier. For a
method, use the method name after the dot. All 2,477 call texts matched
the corresponding CPython AST source spans by line, column and name.
The 1,727 previously accepted snippets were unchanged apart from the
echoed column. All 750 ambiguous requests succeeded with a column.
Each ambiguous reply offered the requested column among up to eight
sorted positions. None hit the limit. Dynamic targets can contribute to
ambiguity but have no selectable identifier. Calls sharing an identifier
with a dynamic target such as `factory()()` select the direct inner call.

| Input available | Requests | Argument and response tokens |
| --- | ---: | ---: |
| Caller, line and column | 2,477 | 413,480 |
| Caller and line, then a correct retry on ambiguity | 3,227 | 476,613 |

This assumes an oracle for choosing the correct position. Ordinary
relation rows omit the column. A human or agent with only the line may
need a window to identify the right call. Both arms exclude discovery,
MCP envelopes and model reasoning. The selector addresses the current
snapshot. A completed reindex can change which call occupies that
position. Keep explicit selection optional and test edits between calls.

### Session-bound selectors

In the [cycle 4 trajectory](trajectories.py), encode the complete random
128-bit session nonce in 39 decimal digits before each integer alias and
send the result as one string. A new process or cloned workspace gets a
fresh nonce. [Tests](test_aliases.py) transplant a complete selector
between sessions in which integer zero names different symbols. A foreign
prefix, malformed decimal suffix or noncanonical representation fails
before normal eviction and snapshot checks. An edited suffix that happens
to name another live alias in the same session remains possible.
Persistent integer ranges alone risk reuse after a database restore.

| Encoding | Input tokens | Response tokens | Total tokens |
| --- | ---: | ---: | ---: |
| Full handle | 11,900 | 624,662 | 636,562 |
| Separate session and integer | 12,710 | 483,924 | 496,634 |
| Session embedded in every selector | 10,874 | 603,909 | 614,783 |

All 696 projected responses round-tripped. Nine would exceed the character
limit, so the costs use the full response and any following full-handle
request in those cases. The projection preserves original budget metadata
and reuses the same alias assignments, including assignments hidden by
fallback. It excludes schema, instructions and retries. The 3.4% saving
does not justify state and longer strings. Keep installed full handles.
