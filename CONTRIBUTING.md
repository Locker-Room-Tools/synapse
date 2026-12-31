# Contributing to Synapse

Thanks for helping improve Synapse. This file covers the human workflow: environment,
the quality gate, and the two changes contributors make most often (adding a language,
adding an MCP tool).

[AGENTS.md](AGENTS.md) is the architecture contract for this repository and
[docs/architecture.md](docs/architecture.md) explains how Synapse works. Read both before
changing project structure. Use the [project structure guide](docs/project-structure.md)
to find the code and tests for a change.

The recurring maintenance tasks each have a step-by-step checklist under
[.agents/skills/](.agents/skills/) (adding a language, adding an agent adapter, adding an
MCP tool, changing index persistence, cutting a release, running an A/B evaluation).
They use the cross-agent SKILL.md format in the shared Agent Skills catalog, which most
coding agents (Claude Code, Codex, Copilot, Cursor, Amp, Zed, Goose, and others) discover
automatically; for everyone else they are plain markdown checklists that stay in sync
with the test suites they cite.

## Setup

```bash
uv venv && uv pip install -e ".[dev]"
```

Then install the parser binaries once:

```bash
synapse grammars install
```

Grammar installation is the only network operation in the project, and it is always
explicit. Indexing, watching, querying, and MCP serving read the local grammar cache and
never download anything implicitly — that guarantee is what "local-first" means here, so
do not add network calls to the index path.

Optionally install the pre-commit hooks, which run ruff and mypy on staged changes:

```bash
pre-commit install
```

## Quality gate

Run the same four checks CI runs. A change is ready when all of them pass:

```bash
uv run ruff check
```

```bash
uv run ruff format --check
```

```bash
uv run mypy
```

```bash
uv run pytest -q --cov=synapse
```

`mypy` runs in `--strict` mode over both `src` and `tests`; every signature and dataclass
needs full type hints. Coverage has an 85% floor. No new errors, no lowered floor.

CI additionally runs the suite on Ubuntu across Python 3.12–3.14, shards it across
Windows, audits locked dependencies with `pip-audit`, and builds the wheel to verify it
ships the packaged data (query files, adapter snippets, and the managed skill). If you add packaged data, make sure it lands inside
`src/synapse/` so the wheel picks it up.

## Website

Edit the Markdown in `docs/`. Starlight reads those files directly. The landing
page, theme, and navigation live in `site/`. With Node 24, run the following
commands from `site/`.

```sh
npm ci
npm run check
npm test
npm run dev
```

The test builds the site and checks internal links, fragments, and legacy URLs.
Use `npm run preview` after a build to try Pagefind search. Changes confined
to the site, documentation, or brand assets skip the Python matrix. Pages
publishes the tested site from `main`.

Shared layouts, setup controls and release views come from [LRT Web Kit](https://github.com/Locker-Room-Tools/web-kit). Keep artwork, commands and release data in this repository. When upgrading, pin the exact published version in `site/` and commit both package files.

## Adding a language

Languages are data, not code. There is no per-language branching in the parser.

1. Add `src/synapse/queries/<lang>/symbols.scm` and
   `src/synapse/queries/<lang>/references.scm`.
2. Register the language in
   [src/synapse/core/languages/registry.py](src/synapse/core/languages/registry.py),
   using `_language("id", ".ext")` and `_replace` for exceptions. Update
   `test_registry_order_and_identities` in the registry tests. There is no separate grammar
   list — `synapse grammars install` derives the set from `LanguageSpec.tree_sitter_name`,
   so the grammar must be one `tree-sitter-language-pack` ships.
3. Add a sample tuple to the matching `TIER*_SAMPLES` table in
   `tests/core/indexing/test_parser_tier*.py` (or a dedicated test in `test_parser.py`
   for Tier-1 coverage), add the language to the corresponding `TIERn_LANGUAGES` list in
   `tests/core/languages/test_queries.py`, and add an extension line to
   `test_detect_language_by_extension` in `tests/core/languages/test_registry.py`.

If a language seems to need a special case in the parser, raise an issue first — that
usually means the model or the query needs adjusting instead.

## Adding an MCP tool

MCP tools are the agent-facing contract, so they are deterministic and token-frugal.

- Typed parameters and typed returns. Return structural data, not prose.
- The docstring *is* the contract: document parameter rules, the return shape, and how the
  tool differs from neighbouring ones.
- Keep the presentation layer thin. `mcp` may import `core`; `core` must never import
  `mcp`.
- Register it with `@tool()` (full profile) or `@tool(ToolProfile.DEFAULT, ...)` in
  `src/synapse/mcp/tools.py`; the wire name is the function name and there is no second
  list to edit. Bump the hard tool count asserted in `tests/mcp/test_profiles.py`.
- Add tests under `tests/mcp/` that exercise the tool as a thin delegator, and unit-test
  the underlying logic directly in `tests/core/`.
- Update the tool roster and the `(N tools total)` count in [AGENTS.md](AGENTS.md), the
  reference in [docs/tools.md](docs/tools.md), and the roster line in
  [docs/architecture.md](docs/architecture.md).

## Conventions

- English only, in code, comments, and docs.
- KISS, DRY, SOLID. Introduce an interface when a second implementation actually exists,
  not before.
- Match the surrounding comment density; no narration comments.
- Manage dependencies with `uv add` / `uv remove` rather than editing `pyproject.toml` by
  hand, and commit the resulting `uv.lock`.

## GitFlow

Keep `main` as the default branch and the source of the public website.
Start feature, fix, research, documentation and maintenance branches from the
current `dev`. Open the PR against `dev`, including for site changes.
Use `gh pr create --base dev` to override the GitHub default. Reference related
issues with `Refs #123` and put closing keywords on the PR into `main`.

| Work | Start from | Pull request target |
| --- | --- | --- |
| Topic branch, including `codex/*` | `dev` | `dev` |
| `release/X.Y.Z` | Tested `dev` commit | `main` |
| Stabilization fix | Active release branch | Same release branch |
| `hotfix/X.Y.Z` | `main` | `main` |
| Sync after a release or hotfix | Updated `main` | `dev` and any active release branch |

Use a merge commit for promotion and synchronization PRs to keep shared
ancestry. Squash or rebase individual topic PRs as appropriate. Resolve sync
conflicts on a temporary branch from the destination. Preserve newer
unreleased work and the intended version on any active release branch.

Only upstream release and hotfix branches with a matching final package
version can pass the GitFlow check into `main`. Wait for all applicable checks
before merging. Regular Dependabot version updates target `dev`. If GitHub
opens a security update against `main`, review the patch and carry it through
a hotfix or retarget it to `dev` as appropriate.

Merging never publishes a package. See the [release checklist](.agents/skills/release/SKILL.md)
for release candidates, stable tags and the PyPI workflow.

## Commits and pull requests

- Small, focused commits with conventional prefixes: `feat:`, `fix:`, `docs:`,
  `refactor:`, `test:`, `chore:`.
- Never commit `.venv/`, `__pycache__/`, `.idea/`, or `.ai/` output.
- Add a `CHANGELOG.md` entry under `## [Unreleased]` for anything user-visible, and mark
  behavior changes that break existing usage with **Breaking:**.
- Fill in the pull request template, including the quality-gate checklist.

## Reporting bugs

Open an issue using the bug report form and include the `synapse doctor` and
`synapse watch status --json` output it asks for — most reports are diagnosed straight
from those two blocks. For security issues, follow [SECURITY.md](SECURITY.md) instead of
opening a public issue.

## Website release notes

Synapse takes the matching dated section of `CHANGELOG.md`. The four historical entries without GitHub Releases are explicitly marked as archived. Publish as usual. The Pages workflow rebuilds after a successful Release workflow. The overview and changelog use the same published versions. Drafts stay private and pre-releases stay off the overview.

The first `npm run dev` or `npm test` in `site/` loads public release data from GitHub. Run `npm run releases` to refresh the ignored local cache. CI refreshes it on every build. The deployed pages need no API access. To refresh after editing an existing GitHub Release, rerun the website workflow on `main`.

A headline and short first paragraph in the original notes work best. No separate website entry is required. An optional `site/src/art/<tag>.astro` illustration appears only while that version is featured.
