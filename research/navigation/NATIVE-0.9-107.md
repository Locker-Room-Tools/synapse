# 0.9 cycle 107 · Plugin bootstrap and upgrades

**Adopt first-launch setup for both clients.** The Codex and Claude Code
plugins use uv to prepare one local runtime per engine version. This
supersedes the CLI prerequisite from [cycle 106](NATIVE-0.9-106.md).
See [installation and recovery](../../docs/installation.md#codex-and-claude-code-plugins).
Plugin 0.9.1 targets the unpublished 0.9.0 wheel. The working package
version and repository refs are unchanged.

## Launch contract

The Synod reference uses platform launchers, a verified native binary
and a minimum version. For Synapse, [POSIX](../../plugins/synapse/launch)
and [Windows](../../plugins/synapse/launch.cmd) launchers locate uv in
the user's local bin directory or on PATH. An isolated managed Python
3.12 runs the [installer](../../plugins/synapse/bootstrap.py) without
loading the repository's project, environment file or Python imports.

- uv installs wheels into a private staging directory. The [release pin](../../plugins/synapse/requirements.txt)
  constrains the engine version and SHA-256. Dependencies are resolved
  separately. The [stable release workflow](../../.github/workflows/release.yml)
  compares the built wheel with the pin before publication.
- A completed environment and its digest move into a version directory
  together. Reconnects check the local file digest. A newer installation
  satisfies an older plugin. Unexpected or modified files stop startup.
  A local receipt assumes user-controlled storage. See the [trust
  boundary](../../SECURITY.md#threat-model).
- The runtime checks the actual package version and fills missing
  grammars before starting MCP. Direct CLI installations remain separate.
  Launcher diagnostics go to stderr. No index or query path downloads
  a dependency.

## Workspace selection

With Codex CLI 0.177.4, the compatibility manifest passed
`${PLUGIN_ROOT}` literally in an argument. An isolated probe recorded
the plugin cache as the working directory when using the Synod-style
relative command and explicit `cwd`. The plugin tells the model to
supply an absolute `workspace_path` on every call and refuses relative
requests there. This prevents indexing the plugin cache. This mode
provides structural navigation without a project-bound semantic adapter.
A server launched in the actual project retains the normal workspace
behavior. Direct client configurations are unchanged.

## Experiments

Tests ran on macOS arm64 with uv 0.11.6, Codex CLI 0.177.4 and Claude
Code 2.1.337. Temporary homes separated the clients from existing
configuration. The 0.9.0 wheel and dependency wheels were local inputs.
The clean Python and parser download check allowed outbound requests.
The client and reuse checks blocked outbound IP.

| Scenario | Result |
| --- | --- |
| Clean setup | uv downloaded Python 3.12.13 and installed the local wheel set. Parser setup filled the empty cache. No supported grammar was missing. |
| Offline reuse | Startup succeeded with a fresh uv cache, an empty wheel directory and outbound IP blocked. |
| Missing uv | Clear diagnostic on stderr and empty stdout. |
| Bad wheel pin | uv rejected a changed SHA-256. No runtime was published. |
| Modified installed module | The receipt check stopped startup. Restoring the original bytes allowed another offline launch. |
| Two simultaneous first launches | Both succeeded with one published environment. A separate CLI file, manual MCP entry and project configuration remained byte-identical. |
| Client discovery | Codex app-server listed one enabled skill and two tools. Claude strict validation passed. The SDK used both registered launch commands to find and inspect a Python function. A relative Codex call returned an explicit path error. |
| Local Git upgrade | Both clients installed 0.9.1, upgraded to a test-only 0.9.2, and returned to 0.9.1 after a revert. Claude retained its disabled state during the upgrade. |
| Removal | Removing both plugins cleared client registrations and left the shared engine available. |

For the Git replay, a disposable Git repository contained the two
catalogs and the plugin. A private Git URL rewrite pointed the test
clients at the local repository. Only the two manifest versions
changed in the second revision. Follow the [update commands](../../docs/installation.md#plugin-updates-and-recovery)
after each revision. Both client caches preserved the executable bit.
The SDK exercised the registered commands at upgrade and rollback.
The test did not publish anything or change the real branch.

## Release checks and limits

The disposable 0.9.0 build matched the engine pin. The wheel contained
272 package files. Only MCP server and workspace modules changed since
cycle 106. The source archive retained the executable launcher.
Python 3.12 with dev and events extras passed 3,045 tests with 20 skipped
and 93.35% coverage. Python 3.14 passed 758 CLI and MCP tests with
19 skipped. Both reported the existing AnyIO warning. Ruff, formatting,
mypy and the offline lock check passed.

[Cycle 108](NATIVE-0.9-108.md) checked project selection and enabled
trusted paths in Codex plugin sessions. Windows and Linux execution,
a live Claude model session, public marketplace and PyPI delivery,
and the CI dependency audit remain open. Rebuild and recheck the pin
after any change affecting wheel bytes, including README changes.
