---
title: Project structure
description: Find the Synapse code, tests, and guides for your next contribution.
---
# Project structure

Use this map to find where a change belongs. For the flow from local source to
an MCP response, see [Synapse Architecture](architecture.md).

## Find the code for a change

| If you need to change | Start here |
| --- | --- |
| What the engine indexes or keeps current | `src/synapse/core/indexing/` builds the structural index, `src/synapse/core/index/` owns SQLite persistence, and `src/synapse/core/watch/` updates the index as files change. |
| What orientation or inspection returns | `src/synapse/core/navigation/` assembles and bounds the evidence. Use the core packages' `__init__.py` exports when calling across package boundaries. |
| What an MCP client can call | `src/synapse/mcp/tools.py` defines the FastMCP tools and `src/synapse/mcp/profiles.py` controls their exposure. Keep reusable behavior in `core/` and check the [MCP tool reference](tools.md) for the public contract. |
| What a `synapse` command does | `src/synapse/cli/main.py` defines the entry point. Agent setup, configuration, and diagnostics live in `src/synapse/cli/`. |
| What a compiler or analyzer can verify | `src/synapse/core/semantics/` adapts analyzer output and `src/synapse/core/watch/` handles semantic project selection and refresh. Checked-in analyzer helpers live under `backends/`. See the [provider lifecycle](provider-lifecycle.md). |
| How a plugin starts Synapse | `plugins/synapse/` contains the Codex and Claude Code manifests and launcher. `plugins/opencode/` contains the OpenCode package. The engine's managed workflow skill and instruction templates live in `src/synapse/skills/` and `src/synapse/adapters/`. See the [installation guide](installation.md). |

## Add support for a language, provider, or agent

| Goal | First change | Check and continue |
| --- | --- | --- |
| Index declarations and references in a language | Register the language in [the language registry](../src/synapse/core/languages/registry.py) and add or reuse `symbols.scm` and `references.scm` under `src/synapse/queries/`. | Cover registry and query loading in `tests/core/languages/` and extraction in `tests/core/indexing/`. Follow the [language guide](extensions.md#language-structure). |
| Resolve a definition or call using an analyzer | Start with one definition in [the provider onboarding guide](provider-onboarding.md). Adapt the analyzer in `src/synapse/core/semantics/` and use the shared evidence contract before wiring verified paths. | Test analyzer output in `tests/core/semantics/` and selection or refresh in `tests/core/watch/` when the provider uses a project monitor. |
| Let an agent configure and launch Synapse | Add an `AgentAdapter` entry to [the adapter registry](../src/synapse/cli/adapters/registry.py). | Extend the matrix in `tests/cli/test_adapter_matrix.py` and follow the [agent adapter guide](extensions.md#agent-adapter). |

## Find tests, docs, and dependency files

- Put engine tests in `tests/core/`, MCP contract and delegation tests in
  `tests/mcp/`, and CLI and plugin integration tests in `tests/cli/`. Site tests
  live in `site/test/`.
- Edit guides in `docs/`. Starlight reads that Markdown directly. Site navigation,
  theme, and landing pages live under `site/`.
- Manage Python dependencies in `pyproject.toml` and `uv.lock` with `uv add` or
  `uv remove`. Website dependencies live in `site/package.json` and
  `site/package-lock.json`. Plugin engine pins live in each plugin's
  `requirements.txt`. For optional analyzer toolchains, see the
  [backend prerequisites](installation.md#check-backend-prerequisites).
