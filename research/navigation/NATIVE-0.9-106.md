# 0.9 cycle 106 · Release candidate and plugins

**Include Codex and Claude Code plugins in 0.9.0.** Both clients installed
`synapse@locker-room-tools` from local marketplace roots. The same
[plugin directory](../../plugins/synapse) supplies one portable stdio
server and the navigation skill. The [installation guide](../../docs/installation.md#codex-and-claude-code-plugins)
covers setup, switching and removal. OpenCode and other plugin clients
follow in 0.9.x. Their existing CLI adapters remain available.

## Installation contract

- The [Codex catalog](../../.agents/plugins/marketplace.json) follows
  [OpenAI's repository marketplace format](https://developers.openai.com/plugins/build/plugins).
  The plugin uses the supported Codex manifest with explicit paths
  to the shared skill directory and MCP file.
- The [Claude Code catalog](../../.claude-plugin/marketplace.json)
  follows [Anthropic's marketplace format](https://code.claude.com/docs/en/plugins/create-marketplace).
  The [Claude manifest](https://code.claude.com/docs/en/plugins/manifest-reference)
  lets the client discover the standard directories and MCP file.
- Both clients cache the plugin outside the source checkout. The
  bundle contains copies of all three managed skill files. The
  [contract tests](../../tests/cli/test_plugins.py) compare them with
  the Python package, check both catalog targets and compare the
  MCP entry with the CLI's portable command. Keep plugin versions
  synchronized across clients when the bundle changes.
- The user installs Synapse and grammars once. The plugin starts
  `synapse serve` on PATH. It adds no bootstrap downloads, agent file
  edits, hooks or workspace trust grants. Existing direct installations
  still provide the managed instruction and hook options.

## Local client checks

On macOS arm64, use a temporary home for each run, a disposable
project with a Python function and a local runtime on PATH. Use
the commands in the installation guide with the absolute checkout
or unpacked sdist root as the marketplace source. The experiments
denied outbound IP, protected the real home from writes and used
offline wheels and a populated parser cache.

| Check | Result |
| --- | --- |
| Codex CLI 0.177.4 | Local add and install succeeded. The app server reported one enabled Synapse skill and exactly `synapse_orient` and `synapse_inspect`. |
| Claude Code 2.1.337 | Strict validation passed for both the catalog and plugin. The client listed one skill, one server and zero hooks. An optional directory submission check flagged the missing PNG icon. |
| Effective server configuration | From each client's JSON inventory the MCP SDK started the registered command, found `hello` in `demo.py` and inspected its source. Both clients cached identical skill files. |
| Direct installation to plugin | In a separate pass, installed both CLI adapters, appended personal notes, previewed and removed both managed integrations. Both notes survived, including removal of the Claude hook. Each plugin exposed a single server again. |
| Removal | Both clients dropped their plugin registrations. The CLI remained available at 0.9.0. |

Claude Code left the connection check pending trust for the disposable
folder. The stdio check used the registered command independently.
No real user trust settings were changed. No model sessions, remote
catalog installations or public directory submissions were tested.

## Release file review

Before recording these findings the snapshot contained 1,121 tracked
files including 47 modified since 7e2f74c. Changes covered two backend
helpers, 15 runtime files, 12 test files, 12 research files, three guides,
the README, changelog and release skill. The 107 untracked inputs were
42 cycle reports, 49 Python files, five patches, two shell scripts and
nine plugin, catalog and test files. The report itself follows the build.
No unrelated file group was identified. Include the hidden manifests
and the untracked files when preparing the release commit.

The build copied regular files from this inventory, excluding private
state, environments and generated artifacts. Only the disposable copy
received the version change and dated release notes. The offline lock
changed only the root version. The local release workflow checks extracted
5,254 bytes including the breaking change. All 1,230 sdist files matched
the snapshot plus generated notes and metadata. The 272 wheel package
files matched [cycle 105](NATIVE-0.9-105.md) byte for byte. Both clients
also installed from the unpacked sdist with the rebuilt wheel on PATH.

Python 3.12.13 with dev and events extras passed 3,039 tests with
20 skipped, 93.35% coverage and the existing AnyIO deprecation warning.
Ruff, formatting, mypy and the lock check passed. The working package
version, lock and Git refs stayed unchanged.

## Before release

[Cycle 107](NATIVE-0.9-107.md) checked Git-backed updates and replaced
the manual runtime prerequisite with first-launch setup. Rebuild from the final commit, run the
[Ubuntu and Windows matrix and dependency audit](../../.github/workflows/ci.yml)
and check publication readiness before tagging. Keep optional analyzer
limits and the [upgrade instructions](../../docs/installation.md#upgrading-from-080)
visible to users.
