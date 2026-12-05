<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/brand/synapse-lockup-dark.svg">
    <img src="assets/brand/synapse-lockup.svg" width="320" alt="Synapse">
  </picture>
</p>

<h1 align="center">Synapse MCP</h1>

<p align="center">Local-first code context for AI coding agents.</p>

Synapse gives your agent a map of your repository. It can find definitions, trace
calls and references, and point you to the source behind its answers. Synapse uses
tree-sitter to parse code and keeps its SQLite index on your machine, up to date as
files change.

## Quickstart

With Python 3.12+ and uv installed, run:

```sh
uv tool install locker-room-tools-synapse-mcp
synapse install codex
```

Restart Codex, open a repository, and ask:

> Where is authentication handled, and what calls it? Include source locations.

Synapse builds the index on the first request. For Claude Code, Cursor, Gemini,
Copilot, and other agents, see the [supported agents](docs/installation.md#supported-agents).

## Explore the docs

[Browse the Synapse documentation site](https://locker-room-tools.github.io/synapse/).

| Guide | What it covers |
| --- | --- |
| [Installation](docs/installation.md) | Set up your agent, manage ignore rules, and troubleshoot. |
| [MCP reference](docs/tools.md) | Find code with `synapse_orient` and inspect it with `synapse_inspect`. |
| [Architecture](docs/architecture.md) | Follow code from parsing to the local index and MCP responses. |

Synapse stores source context locally and serves excerpts to your agent over MCP.
Your agent's data handling still applies. Explicit setup can download parsers.

[Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md) · [Security](SECURITY.md) · [MIT License](LICENSE)
