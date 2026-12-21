---
title: Quick start
description: Connect Synapse to Codex or another MCP client and trace your first call.
---
# Quick start

Synapse builds a local map of your code. Your agent can use it to find a function,
inspect the source, and trace calls across files.

<span id="get-started-with-codex"></span>

## Install Synapse

<div id="guide-install">

With Python 3.12+ and uv installed, run the following command.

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

Setup registers a user-level MCP server and can download parsers. Add
`--dry-run` to preview changes first. For other clients, use a
[supported agent ID](installation.md#supported-agents).

<div id="guide-client">

```sh
synapse install codex
```

Check the connection with `synapse doctor --path . --agent codex`.

</div>

## Try your first query

Restart your agent and open a repository. Pick a function in your project and
ask a question like this one.

> Who calls `authenticate()`? Show me the calling function and the source line.

On the first request Synapse builds the index. The agent can locate the definition
with `synapse_orient` and inspect callers with `synapse_inspect`.
Check the returned source and coverage before assuming the list is exhaustive.

The SQLite index stays on your machine. Your agent receives source excerpts over
MCP, so its data handling policy still applies.

<span id="documentation"></span>

<details>
<summary>Troubleshooting</summary>

If your shell cannot find Synapse, run `uv tool update-shell` and restart the terminal.
For a missing tool, confirm the agent ID, check the existing MCP entry with
`--dry-run` and restart the agent. Review ignore rules if a file is missing.

</details>

## Next steps

- [Installation](installation.md) covers agent setup, ignore rules, and troubleshooting.
- [MCP tools](tools.md#following-a-call-path) walks through a call path.
- [Architecture](architecture.md) explains how parsing, indexing, and queries fit together.
