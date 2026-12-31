# AGENTS.md — Working on Synapse

Synapse is a local-first, AST-based code context engine exposed to AI agents over MCP.
This file is the contract for any human or AI agent contributing to THIS repository.

## Setup
- Python >=3.12. Use `uv`: `uv venv && uv pip install -e ".[dev]"`.
- The C# parser ships as a package dependency. Install the other parser binaries with `synapse grammars install`; indexing never
  downloads grammars implicitly.
- Configure an agent once with `synapse install <agent>`; on the adapters that support
  context-injecting hooks (claude-code, qwen, crush) this also registers a suggest-only
  pre-shell hook — skip it with `--no-hook`. `synapse hook <codec>` is the internal hook
  entry point, not a user command. Initialize a workspace manually with
  `synapse init --path .` only for diagnostics.
- Run the MCP server directly for diagnostics: `python -m synapse serve --workspace .`.
- Remove global managed integration with `synapse uninstall <agent> --global`; this does not
  delete index/cache data.

## Project structure
- `src/synapse/core` — core logic: model, parsing, indexing, querying. No MCP imports.
  Grouped into cohesive sub-packages, each with a re-export `__init__.py` that is the
  package's public surface — import from the package, not its private submodules:
  - `core/models` — normalized symbol model.
  - `core/semantics` — [backend evidence contract](docs/architecture.md#initial-backend-contract)
    with Rust SCIP import, Roslyn points and Go package evidence. Keep refresh independent
    of structural navigation.
  - `core/config` — ordered ignore layers (`settings.py`), the shared gitignore-style matcher
    (`ignores.py`), and the ecosystem templates plus first-run bootstrap (`ignore_presets.py`).
  - `core/languages` — the language seam: `registry.py`, `grammars.py`, `grammar_install.py`,
    `queries.py` (`.scm` loading).
  - `core/index` — SQLite index: `symbol_index.py` entry object over `schema.py`,
    `writes.py`, `reads.py`; `handles.py` (compact wire handles), `source.py`
    (bounded source slices), `repo_map.py` (the materialized repository map),
    `integrity.py` (read-only handle-integrity probes plus deterministic repair),
    `contract.py` (`SCHEMA_VERSION` / `INDEX_WRITER_CONTRACT_VERSION`).
  - `core/navigation` — the two-call navigation contract: `orient.py`,
    `inspection.py`, `matching.py`, `traversal.py`, `continuation.py` (stateless
    source-continuation tokens), `render.py`, `budget.py`, `preview.py` (partial cold source).
  - `core/indexing` — the pipeline: `crawler.py` → `parser.py` → `pipeline.py` →
    `references.py` → `resolution.py` (conservative structural reference resolution).
    `python_imports.py` tracks indexed Python bindings and watch dependencies.
    `module_calls.py` checks TypeScript module functions, lexical helpers and named imports.
  - `core/watch` — incremental watch daemon and the separately activated
    `SemanticWorkspace` for backend refresh. Keep builds off the structural path.
  - `core/workspace.py`, `core/lifecycle.py`, `core/provenance.py` — flat: a universal
    leaf, the top-level facade, and running-build provenance.
- `backends/go` — separately built helper for trusted Go modules with offline dependencies.
- `backends/typescript/calls.cjs` — external compiler host for trusted TypeScript
  projects. The POSIX discovery worker in `core/watch/typescript.py` supplies
  bounded project inputs when the complete tree exceeds the byte limit.
- `backends/roslyn` and `backends/roslyn-project` — separately built C# helpers for
  explicit point queries. MSBuild project evaluation requires a trusted local project.
- `src/synapse/mcp` — FastMCP presentation layer; thin, delegates to `core`.
- `src/synapse/cli` — CLI entrypoints for indexing, agent setup, and MCP install helpers.
  `cli/adapters/` is the declarative agent registry (`registry.py`, `model.py`,
  `skills.py`, `instructions.py`); `cli/hooks/` is the agent-independent suggest-only
  pre-shell hook (`core.py`, per-agent wire shapes in `codecs.py`, installer).
- `src/synapse/adapters/` — the shared instruction snippet templates (packaged data);
  per-agent metadata lives in code at `cli/adapters/registry.py`.
- `src/synapse/queries/<lang>/*.scm` — declarative tree-sitter queries (the language-agnostic seam, packaged data).
- `src/synapse/skills/synapse-code-context/` — the managed cross-agent workflow skill
  (packaged data; the CI wheel gate asserts it ships).
- `docs/architecture.md` — read this before changing structure.
- [0.9.0 handoff](research/NEXT.md) — start here for engine performance,
  context cost or navigation work. Record results and the next step in the
  [optimization roadmap](research/ROADMAP.md).

## Architecture rules
- Keep core logic separate from presentation: `mcp` may import `core`; `core` never imports `mcp`.
- Start simple. Introduce interfaces/abstractions only when a real second implementation appears.
- Follow the [accepted semantic backend architecture](docs/architecture.md#semantic-backend-architecture).
  Delegate language semantics to existing analyzers. Maintain the 0.8.0 structural
  fallback during migration. Do not add custom resolvers or extend language-specific
  inference in the parser, fallback or adapters.
- Add structural syntax support through declarative `.scm` queries and normalized
  symbol mappings. Keep backend-specific code outside navigation and MCP.

## Coding conventions
- English only (code, comments, docs). KISS, DRY, SOLID; no premature abstraction.
- Full type hints on every signature and dataclass. Prefer `@dataclass(slots=True)`/`StrEnum`.
- Format & lint with ruff; type-check with `mypy --strict`. No new errors.
- Match surrounding comment density; no narration comments.

## Testing
- `pytest`. Unit-test `core` logic directly; test MCP tools as thin delegators.
- Add tests in `tests/`, mirroring the package path. Cover edge cases.

## MCP tool conventions
- Optimize for the total tokens and model turns needed to complete a user task, not
  merely for the size of one tool response. Many individually compact, sequential
  tool calls can cost more context than one bounded, task-oriented response because
  every result remains in the agent history.
- Tools are deterministic, evidence-first, and token-frugal at both levels: each
  response must be concise, and a normal workflow must avoid unnecessary round trips,
  repeated metadata, and duplicated projections. Typed params/returns; concise
  docstrings (the docstring is the agent-facing contract). Return structural data, not
  prose.
- Keep low-level index operations reusable in `core`, but do not expose every helper
  as an MCP tool. For multi-file architecture, lifecycle, impact, or flow questions,
  prefer a bounded high-level context operation that performs search, traversal,
  ranking, deduplication, and projection server-side. A high-level MCP tool must call
  core APIs directly, never invoke other MCP tools.
- Every bounded or partial result must make its coverage explicit. Empty, paginated,
  truncated, ambiguous, heuristic, and unindexed results must never look like proof of
  absence or complete coverage.
- The MCP surface is profile-tiered (`synapse serve --profile default|full`; the
  registry lives in `mcp/profiles.py`). The default profile is exactly the two-call
  navigation surface: `synapse_orient`, `synapse_inspect` — both initialize the
  workspace lazily. The full profile adds: `synapse_ensure_workspace`,
  `synapse_index_workspace`, `synapse_search_symbols`, `synapse_get_definition`,
  `synapse_get_file_outline`, `synapse_get_dependencies`, `synapse_workspace_stats`,
  `synapse_project_map`, `synapse_get_file_dependencies`, `synapse_get_symbol_context`,
  `synapse_find_references`, `synapse_related_symbols`, `synapse_compact_context`,
  `synapse_watch_status`, `synapse_get_config`, `synapse_add_ignored_directories`,
  `synapse_remove_ignored_directories` (19 tools total).
- The navigation contract (`core/navigation`): Synapse supplies compact structural
  evidence; the agent supplies semantic interpretation, query expansion, planning,
  and synthesis. `synapse_orient` evaluates up to 12 agent-chosen repository terms
  literally (exact-name, prefix/substring, literal path, trusted centrality,
  entrypoint, repository map, plus a simple crowd penalty — no intent or cluster
  inference) and returns ranked production-first matches with compact handles
  (`s_` + 22 base64url chars of the stable-ID digest). Name and path retrieval are
  separate channels, and matched files are returned explicitly (including files with
  no declarations). Decode packed `matches` and `weak` using `match_fields` when
  present. `synapse_inspect` resolves 1–8 handles or stable IDs under one
  read snapshot and returns definitions, bounded source slices, parents/children,
  and four relation groups — `callers`, `callees`, `refs_in`, `refs_out` — with
  stored resolution, confidence, and usage kind verbatim. Decode endpoint rows
  by `group_fields` and their nested sites by `site_fields`. Group locations
  identify declarations, site locations identify uses. Standalone `hypotheses`
  also use `site_fields`. Missing values are `null`. The trailing `more` count
  is absent when zero. A truncated source slice
  carries `src.next`, a continuation token accepted back as a `symbols` entry for the
  next non-overlapping window (`remaining_lines` gives the exact unreturned count;
  stale tokens land in `continuation_rejected`). For a known use line, pass
  `line` and just the containing symbol to open a verified source-only window
  in the current snapshot. Check `window_rejected` and both omission counts.
  `mode="path"` takes `[start, end]` or `[start, via, end]` and searches for a
  bounded chain of exact or scoped calls through the supplied symbols. Check `coverage.limits_hit`. `mode="snippet"` takes one
  symbol and a line for a Python call and optional branch header on POSIX.
  For ambiguous calls, `column` selects the callee's one-based UTF-8 byte
  position. If the position is unknown, use the ordinary line window.
  For source and one-hop evidence without hierarchy, `mode="compact"` takes
  one to three plain selectors and optional `focus="source"`. Omit line and continuation tokens.
  Repeated sibling lists may use `{"from": i}` to reference `symbols[i].siblings`.
  Optional `focus` prioritizes source, callers, callees, impact (incoming calls and
  references), or structure. Omit it with line or snippet. A lone `src.next` accepts `focus="source"`.
  `mode="di"` takes one TypeScript service token or matching interface on
  POSIX, without focus or coordinates. Follow candidate class handles and
  check `coverage.skipped`. Registration evidence is always non-exhaustive.
  With `mode="path"`, only `focus="source"` adds caller excerpts on POSIX.
  Read `src[hop.src]`, checking `coverage.source_omitted` and `source_rejected`.
  Both tools return one compact JSON string so the budget binds the exact wire payload (orient: 800
  estimated tokens, inspect: 2400), always report `payload_complete` and bounded
  `coverage`, and never claim task completeness. The MCP tools expose no
  `token_budget` parameter — the core requests stay configurable, but an agent
  cannot enlarge a navigation payload, so gaps are closed with narrower calls.
- Call semantics are evidence-based. `callers`/`callees` hold only sites whose stored
  usage kind proves a call (`LanguageSpec.call_usage_kinds`; C#, TypeScript, TSX, and
  JavaScript: `invocation`, `object-creation`; Python, C, Go and Rust: `invocation`). A call is never
  inferred from either
  endpoint's declaration kind, so a `declared-type` or `base-type` reference is
  neutral `refs_in`/`refs_out`, and a language advertising no call kinds returns no
  callers or callees at all — `coverage.extraction[].call_kinds` says so.
- Navigation readiness lives entirely in `core.lifecycle`
  (`navigation_repair_reason`, `ensure_navigation_ready`): no index, not ready, a watch
  daemon with an older or unknown writer contract, a stale
  reference fingerprint, or incomplete persisted handles all force a repair before the
  call returns indexed evidence. Opt-in `synapse_orient(preview=True)` on a fresh
  POSIX workspace may return partial source while the first index builds.
  `synapse_inspect` waits for the build. Navigation uses cached parsers and reports
  any missing grammar required by the workspace. The probe is read-only; `mcp` only delegates.
- Handles round-trip or navigation fails. Orientation renders a handle from the stable
  id while inspection resolves the persisted `symbols.handle`, so completeness is an
  invariant, not a detail: the column is `NOT NULL` and shape-checked in the schema,
  `INDEX_WRITER_CONTRACT_VERSION` (`core/index/contract.py`) identifies the persistence
  contract a watch daemon implements. Stop older or unknown writers before repair.
  Leave a newer live writer in place and ask the client to restart with an
  updated installation. Bump the writer
  contract whenever symbol or reference write invariants change, including
  the meaning of persisted Python bindings. Preserve file order when retaining
  matching rows and skip FTS writes for location or signature updates alone.
  The package version is insufficient,
  since two development builds share one version.

### Agent workflow

```
list the evidence facets the task needs, then translate them into repository
vocabulary (identifiers, files, paths)

synapse_orient(terms=[...])            # 4–8 discriminative terms, 12 maximum
→ ranked production-first matches with compact handles, weak candidates,
  explicit file matches, crowded/unmatched terms, and coverage
  (no terms → repository map with areas, entrypoints, and bridges)

synapse_inspect(symbols=[...])         # 2–3 initial facet-diverse anchors
→ definitions, bounded source, call-proven callers/callees plus neutral
  refs_in/refs_out, all with stored resolution, confidence, and usage kind;
  follow 1–2 returned relation handles for facets still open

mark each facet verified / partial / missing; give a partial/missing facet one
bounded close attempt, then report it verified or unresolved
```

Two calls remain the common fast path, not a cap; a weakly matched orientation may need
one more `synapse_orient` with better terms or a `path_scope`, and a follow-up
`synapse_inspect` may reuse relation handles from a previous inspection. Stop once every
requested facet is verified or explicitly reported unresolved. The canonical detailed
workflow is the managed skill `src/synapse/skills/synapse-code-context/SKILL.md`; the
server handshake and adapter snippets are deliberately short pointers to it.

Avoid intermediate searches or manual `grep` when a handle or `symbol_id` is available.
Use grep or whole-file reads only for exact-text verification, unsupported syntax,
generated files, or an explicit index-coverage gap. Do not repeat a successful Synapse
investigation as a full shell investigation merely for reassurance.

## Commits / PRs
- Follow [GitFlow](CONTRIBUTING.md#gitflow). Branch from current `dev` and target
  `dev` for routine PRs, including research and site changes.
- Only `release/X.Y.Z` and `hotfix/X.Y.Z` from this repository target `main`.
  Sync `main` back into `dev` after promotion. Keep release and sync merge ancestry.
- Follow the [release checklist](.agents/skills/release/SKILL.md). Never push a
  release tag without explicit authorization to publish that version.
- Do not commit `.venv/`, `__pycache__/`, `.idea/`, or `.ai/` output.
- Small, focused commits; conventional style (`feat:`, `fix:`, `docs:`, `refactor:`).
- Add a `CHANGELOG.md` entry under `## [Unreleased]` for anything user-visible; mark
  breaking behavior with **Breaking:**.

## Do NOT
- Upload code anywhere or add network calls in the index path (local-first guarantee).
- Edit `pyproject.toml` deps by hand — use `uv add` / `uv remove`.
