---
title: Quick start
description: Install Synapse, open your first definition, and find guides for using or contributing to Synapse.
---
# Quick start

Synapse builds a local map of your code. Your agent can use it to find a function,
inspect the source, and trace calls across files.

<span id="get-started-with-codex"></span>

## Install Synapse

Choose **one connection per client**. The [Codex and Claude Code plugins](installation.md#codex-and-claude-code-plugins)
use uv to set up Synapse on first connection. The [OpenCode plugin](installation.md#opencode-plugin)
uses Synapse on PATH by default. For Go and Java, run `synapse grammars install`
before adding the OpenCode plugin. Choose the CLI for other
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

<span id="connect-your-agent"></span>

## Check your connection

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

Choose a function or method you know. Replace `Leaf` with its exact name
and include the file if several definitions share that name.

```text
Use Synapse to open the definition of Leaf. Show its file and line,
then open one place that uses it if you can find one.
```

Compare the file and line with your editor. If the definition matches,
basic navigation works even if the agent cannot find a caller.
If the definition is missing or points to a different file,
[check the name, file and workspace](installation.md#missing-or-wrong-definition).

The first request builds the index if needed. The agent finds the name with
`synapse_orient`, then passes the matching handle to `synapse_inspect` to
open the source. With the [Codex plugin](installation.md#codex-project-selection),
the agent must pass the absolute repository root as `workspace_path` on both calls.

- **Go** — If `Start` calls `Leaf()`, inspect `Leaf` and look for `Start` in `callers`.
  Open the reported site to see the invocation.
- **Java** — If `start` calls `leaf()`, inspect `leaf` and look for `start`
  in `refs_in`. Open `start` to read the line. A reference alone does not identify the overload.

**Empty or missing callers** do not prove the symbol is unused. Check
`coverage.extraction[].call_kinds` and `coverage.relations_omitted`. Go
coverage is partial. Java has no structural call kinds. If no site appears,
ask Synapse to open a method you expect to use the symbol.

**Optional verification** requires a [trusted project and local tools](installation.md#verified-paths-in-trusted-projects).
Go needs the Go SDK and helper. Java needs a JDK, the `javac` helper and
explicitly approved sources.
Ask the agent to check a proposed caller and target with `mode="path"`.
A verified path has both `status="found"` and
`coverage.scope="verified-backend-calls"`. Look for `go/packages` or `javac`
in `coverage.provider`. If you get a structural path or no result,
[check verification in the running client](provider-troubleshooting.md).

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

</details>

## Next steps

### Set up and maintain your installation

- [Installation](installation.md) covers agent setup, ignore rules, upgrades,
  and troubleshooting.

### Understand how Synapse works

- [Architecture](architecture.md) follows a request through parsing, indexing,
  and navigation.
- [Semantic provider lifecycle](provider-lifecycle.md) explains when verification
  starts, how providers select projects, and when evidence becomes stale.
- [Architecture decisions](adrs/README.md) records the rationale and tradeoffs
  behind the design.

### Look up tools and language support

- [MCP tools](tools.md) documents tool inputs, responses, and coverage.
  [Follow a call path](tools.md#following-a-call-path) for a worked example.
- [Language support](language-support.md) shows which languages support structural
  navigation, saved definitions, or verified paths.
- [Troubleshooting verified paths](provider-troubleshooting.md) helps diagnose
  missing or stale verification in your agent.

### Contribute to Synapse

- [Contributing guide](../CONTRIBUTING.md) covers development setup and local
  checks.
- [Project structure](project-structure.md) helps you find the source and tests
  for a change.
- [Extending Synapse](extensions.md) shows where to add language support, a
  semantic provider, or an agent adapter.
- [Adding a semantic provider](provider-onboarding.md) walks through collecting
  and validating definition and call evidence.

### Explore the research

- [Caller visibility and response cost](research/inspection.md) measures the
  evidence returned by inspection and what it costs.
- [First declaration lookup](research/lazy-lookup.md) and
  [large-repository lookup](research/large-lookup.md) evaluate early results
  while indexing is in progress.
- [Python import evidence](research/python-imports.md) and
  [module-level registration evidence](research/registrations.md) measure
  coverage for specific navigation tasks.
