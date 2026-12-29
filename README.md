<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/brand/synapse-lockup-dark.svg">
    <img src="assets/brand/synapse-lockup.svg" width="303" alt="Synapse">
  </picture>
</p>

<p align="center">Local code context for AI agents over MCP and the CLI.</p>

Synapse gives your agent a map of your repository. It can find definitions, trace
calls and references, and point you to the source behind its answers. Synapse uses
tree-sitter to parse code and keeps its SQLite index on your machine, up to date as
files change.

## Quickstart

<img align="right" width="48" src="assets/brand/synapse-mascot.svg" alt="Scout">

Choose one connection per client. The [Codex and Claude Code plugins](docs/installation.md#codex-and-claude-code-plugins)
use uv to install Synapse and parsers on first connection. The [OpenCode plugin](docs/installation.md#opencode-plugin)
uses the CLI on PATH by default. For Go and Java, run `synapse grammars install`
before adding the OpenCode plugin.

If you chose a plugin, skip the commands below. For a **CLI connection**
to Codex, use Python 3.12+ and uv. Replace `codex`
with another [supported agent ID](docs/installation.md#supported-agents) as needed.

```sh
uv tool install locker-room-tools-synapse-mcp
synapse install codex
```

Restart your agent in the repository. Pick a function or method you know
and substitute its name for `Leaf` below.

> Use Synapse to open the definition of `Leaf`. Show its file and line,
> then open one place that uses it if you can find one.

Synapse indexes the repository on first use. Go can show callers. For Java,
look for references and read the source. Empty callers do not prove a symbol
is unused. See [your first query](docs/index.md#try-your-first-query) for
examples and optional verification.

## Explore the docs

[Website](https://synapse.lockertools.org/) · [Documentation](https://synapse.lockertools.org/docs/)

| Guide | What it covers |
| --- | --- |
| [Installation](docs/installation.md) | Set up your agent, manage ignore rules, and troubleshoot. |
| [Shell navigation](docs/tools.md#navigate-from-the-shell) | Find symbols, filter JSON and pipe handles into `synapse inspect`. |
| [MCP reference](docs/tools.md) | Find code with `synapse_orient` and inspect it with `synapse_inspect`. |
| [Architecture](docs/architecture.md) | Follow code from parsing to the local index and MCP responses. |

Synapse stores source context locally and serves excerpts to your agent over MCP.
Your agent's data handling still applies. Explicit setup can download parsers.

[Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md) · [Security](SECURITY.md) · [MIT license for code](LICENSE) · [Artwork rights](ASSETS.md)
