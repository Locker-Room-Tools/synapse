# 0.9 cycle 108 · Plugin workspace selection

**Keep the explicit project path and restore verified paths for a
host-authorized root.** Plugin 0.9.2 forwards `SYNAPSE_TRUSTED_WORKSPACE`
from Codex to its MCP server. This is the one root the host allows
to run optional analysis. Every tool call still supplies the project
directory. See [Codex project selection](../../docs/installation.md#codex-project-selection).

## Client experiment

On macOS arm64, Codex CLI 0.177.4 loaded a local marketplace into a
temporary home. Outbound IP was blocked. The
[app server](https://developers.openai.com/codex/app-server/) started
three simultaneous ephemeral threads. The test invoked MCP tools
directly through the app server without model turns.

A temporary stdio probe recorded the working directory, path-related
environment variables, initialization capabilities and tool metadata.
For each thread compare the same probe registered directly with its
registration through a plugin with `cwd` set to `.`.

| Thread | Direct server cwd | Plugin server cwd |
| --- | --- | --- |
| First Git project | Project root | Plugin cache |
| Second Git project | Second root | Same plugin cache |
| Nested folder in a linked worktree | Nested folder | Same plugin cache |

The client sent a thread ID and progress token. It did not advertise
[MCP roots](https://modelcontextprotocol.io/specification/2025-11-25/client/roots).
The direct connection preserved the thread directory. The plugin
[configuration parser](https://github.com/openai/codex/blob/rust-v0.177.4/codex-rs/codex-mcp/src/plugin_config.rs)
resolves a relative plugin cwd within the bundle. Neither the cache
nor a thread ID identifies a project. No file in the project grants
trust. A host-supplied environment variable reached the probe after
its name was included in the plugin's `env_vars`.

## Selection and lifetime

- The [server](../../src/synapse/mcp/server.py) owns a single
  [plugin session](../../src/synapse/mcp/workspace.py) and closes
  the monitor when the stdio loop exits. A missing or unrelated
  grant bypasses selection. Relative calls still receive a path error.
- The first regular orientation or path inspection for the matching
  normalized directory asks the existing selector once. A cold partial
  preview can return before selection. The selector checks trust again
  and runs its normal capability probes. Only the background monitor
  schedules the producer. A first path can be unavailable until it
  publishes evidence.
- The grant is process-wide. A thread can request the granted root
  explicitly, even from a different project. No other directory inherits
  trust, including a parent, child or sibling worktree. This is an
  execution boundary for optional tools, not a filesystem sandbox.
- The [MCP tests](../../tests/mcp/test_backend_path.py) exercise
  orientation-first and inspection-first selection, unchanged schemas,
  concurrent requests, failed selection, restart boundaries and shutdown.

## Installed replay

Use two separate Git roots and a linked worktree nested under the
first root. Launch the third thread inside a subdirectory of the
worktree. Each root has a small Go module with an `Entry` function
calling `Leaf` and returning its result plus a numeric marker.
Install the local candidate from [the plugin catalogs](NATIVE-0.9-107.md)
using the matching wheel and a populated parser cache. Supply a
[managed Go helper and SDK path](../../docs/installation.md#optional-go-sdk-path)
outside the projects. The local Go 1.26.2 helper built with
`-trimpath` needed the SDK path in this restricted environment.
Without that path the monitor withheld the generation.

Start Codex with the canonical worktree root as the only trusted path.
Use `thread/start` for each directory, check the tool inventory with
`mcpServerStatus/list` scoped to that thread and use `mcpServer/tool/call`
to orient on the two names and inspect their handles in path mode
with source. Retry pending generations within a bounded interval.

| Case | Observed |
| --- | --- |
| Plugin call without a path in any thread | Explicit path error |
| First and second roots, including calls from the third thread | Structural path, no semantic generation |
| Absolute linked worktree root | Verified path through go/packages |
| Change marker from 73 to 97 | Temporary unavailability followed by updated source with a new generation |
| Return to the first root | Structural path |
| Restart without the grant | Same worktree stayed structural |
| Direct server in the nested folder with the same grant | Verified path without an explicit request path |

The test kept exactly two default tools. It checks client routing and
MCP execution. It does not measure whether models remember to include
the path unaided.

## Release checks

The offline 0.9.0 release build reproduced the wheel used for the
client test and passed the stable SHA-256 pin check. Only the server,
tools and workspace modules changed among 272 wheel package files.
Python 3.12 with dev and events extras passed 3,049 tests, with 20
skipped and 93.39% coverage. Python 3.14 passed 762 CLI and MCP tests
with 19 skipped. Both reported the existing AnyIO deprecation warning.
Ruff, formatting, mypy and the lock check passed. The working package
version and Git refs stayed unchanged.

The [launcher smoke test](../../tests/cli/test_plugins.py) checks both
client working directories with a path containing spaces, using the
platform launcher and cached managed Python 3.12. It ran on macOS.
There was no running local Docker service or Windows runtime. External
CI, public delivery and live Claude Code project context remain for
[cycle 109](NATIVE-0.9-109.md).
