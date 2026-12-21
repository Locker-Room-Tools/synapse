---
title: Quick start
description: Connect Synapse to Codex or another MCP client and trace your first call.
---
# Quick start

Synapse builds a local map of your code. Your agent can use it to find a function,
inspect the source, and trace calls across files.

<span id="get-started-with-codex"></span>

## Install Synapse

With Python 3.12+ and uv installed, run:

```sh
uv tool install locker-room-tools-synapse-mcp
synapse install codex
```

Setup can download parsers. Add `--dry-run` to preview the changes first.
For other clients, use a [supported agent ID](installation.md#supported-agents).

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

## Next steps

- [Installation](installation.md) covers agent setup, ignore rules, and troubleshooting.
- [MCP tools](tools.md#following-a-call-path) walks through a call path.
- [Architecture](architecture.md) explains how parsing, indexing, and queries fit together.
