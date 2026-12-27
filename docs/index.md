---
title: Quick start
description: Install Synapse with a Codex or Claude Code plugin or the CLI, then trace a call in your repository.
---
# Quick start

Synapse builds a local map of your code. Your agent can use it to find a function,
inspect the source, and trace calls across files.

<span id="get-started-with-codex"></span>

## Install Synapse

Choose **one connection per client**. The [Codex and Claude Code plugins](installation.md#codex-and-claude-code-plugins)
use uv to set up Synapse on first connection. The [OpenCode plugin](installation.md#opencode-plugin)
uses Synapse on PATH by default. Choose the CLI for other
clients, managed instructions or shell hooks. If the client already runs
Synapse, [upgrade your installation](installation.md#upgrading-from-080)
or [switch to a plugin](installation.md#codex-and-claude-code-plugins) before adding another connection.

<div id="guide-install">

For a direct CLI installation, use uv with Python 3.12 or later.

```sh
uv tool install locker-room-tools-synapse-mcp
```

Check the installation with `synapse --version`.

</div>

## Set indexing rules (optional)

<div id="guide-ignore">

Append folders such as `dist/` or `coverage/` to `.synapseignore` in your repository root only if you want to exclude them. Keep existing patterns.

</div>

## Connect your agent

<div id="cli-setup">

For a new CLI connection, register Synapse with your client. This can
download parsers. Add `--dry-run` to preview changes first. For other
clients, use a [supported agent ID](installation.md#supported-agents).

<div id="guide-client">

```sh
synapse install codex
```

From your repository, run `synapse doctor --path . --agent codex --scope user`.
This checks the global installation and tests a fresh MCP server. It can
build the index. Check the tools in your running client after restarting it.

</div>

</div>

Restart your agent in the repository. If you chose a plugin, it registers
the server automatically. Check that your
client lists `synapse_orient` and `synapse_inspect`. Client prefixes can vary.

## Try your first query

Pick a function in your project and ask a question like this one.

> Who calls `authenticate()`? Show me the calling function and the source line.

On the first request Synapse builds the index. The agent can locate the definition
with `synapse_orient` and inspect callers with `synapse_inspect`.
Check the returned source and coverage before assuming the list is exhaustive.

The SQLite index stays on your machine. Your agent receives source excerpts over
MCP, so its data handling policy still applies.

<span id="documentation"></span>

<details>
<summary>Troubleshooting</summary>

**OpenCode.** Check [the plugin setup](installation.md#opencode-plugin) for the executable and grammars.

**Codex and Claude Code.** If the skill appears before the tools, wait for the server to
connect and retry in the same conversation. Check [plugin recovery](installation.md#plugin-updates-and-recovery)
if the tools still do not appear.

**CLI.** If your shell cannot find Synapse, run `uv tool update-shell`
and restart the terminal. Check the agent ID and preview registration
with `synapse install <agent> --dry-run`.

If a file is missing, check the workspace root and ignore rules.

</details>

## Next steps

- [Installation](installation.md) covers agent setup, ignore rules, and troubleshooting.
- [MCP tools](tools.md#following-a-call-path) walks through a call path.
- [Architecture](architecture.md) explains how parsing, indexing, and queries fit together.
