---
title: Installation and Lifecycle
description: Install Synapse MCP, connect a supported coding agent, configure ignore rules, and troubleshoot your workspace.
---
# Installation and Lifecycle

Choose the [Codex or Claude Code plugin](#codex-and-claude-code-plugins),
the [OpenCode plugin](#opencode-plugin), or [install the CLI](#global-install) to configure any supported
agent. Use one connection per client. Synapse indexes each repository
on its first request. [Upgrading from 0.8.0](#upgrading-from-080) covers
existing installations and shared watchers.

After connecting, restart the client in your repository and
[try your first query](index.md#try-your-first-query). Check that the
agent opens the right definition before setting up optional verification.

## Requirements

- `uv` for managed CLI and plugin installations. For Codex and Claude Code plugins, put it on the client’s PATH or in `~/.local/bin`.
- Python 3.12 or newer for the CLI. Codex and Claude Code plugins use uv to obtain managed Python 3.12.
- One of the supported agents listed in [Supported agents](#supported-agents)

## Global install

Install the published CLI and connect it to an agent:

```console
uv tool install locker-room-tools-synapse-mcp
synapse install codex
```

Replace `codex` with any id from [Supported agents](#supported-agents), then restart that
agent once. The install command:

1. Downloads missing supported tree-sitter grammars.
2. Adds a portable user-scoped MCP entry that runs `synapse serve`.
3. Adds a short global instruction where supported.
4. Installs the managed `synapse-code-context` skill.
5. Where the agent supports it, registers a suggest-only pre-shell hook that reminds the
   agent about Synapse tools when it runs shell exploration commands (grep/cat/find) in an
   indexed workspace. The hook never blocks or auto-approves anything, and stays silent on
   any error. See [Hooks](#hooks) for which agents qualify.

Use `--dry-run` to detect conflicts without writing files or downloading grammars. Use
`--offline` to reject missing grammars instead of downloading them, `--no-skill` to install
only the mandatory instruction, `--no-hook` to skip the hook, or `--force` to
replace a conflicting Synapse MCP entry, skill or dedicated instruction file.
Review the affected files first. See [Merge safety](#merge-safety).

## OpenCode plugin

If you already ran `synapse install opencode`, keep that connection.
For a fresh setup with the native plugin, install the CLI with
`uv tool install locker-room-tools-synapse-mcp` if needed. Check that
`synapse --version` works in the environment that launches OpenCode.
The npm package uses the CLI on PATH by default. It includes the skill
and registers the MCP server. Skip `synapse install opencode` on this route.

For languages other than C#, download the parsers explicitly with
`synapse grammars install`. Then run

```console
opencode plugin add @locker-room-tools/synapse-opencode
```

Restart OpenCode in your repository. Check `/mcp` for one connected Synapse
server and `/skills` for `synapse-code-context`. Ask the agent to find a
known function and open its source. If the server cannot start, check PATH.
If a parser is missing, install the grammars and retry. For an isolated
runtime or migration from the unscoped package, see the
[OpenCode guide](https://github.com/Locker-Room-Tools/synapse/blob/main/plugins/opencode/README.md).

## Codex and Claude Code plugins

Choose one connection per client. The plugin provides the local MCP
server and the `synapse-code-context` skill. Choose [global install](#global-install)
if you want managed instruction files or the Claude Code shell hook.

Install uv in `~/.local/bin` or on the client's PATH. The first connection
needs network access to obtain managed Python 3.12 if missing, install
the pinned Synapse wheel and dependencies, and fetch missing parsers.
Allow time for setup and reconnect if the client times out. Both plugins
share this runtime. They leave any separate CLI installation alone.
You can reconnect offline with the runtime, managed Python and grammars
in place.

**Switching an existing client?** Preview removal with
`synapse uninstall codex --global --dry-run` (use `claude-code` for Claude
Code). Review the files, preserve your edits and repeat without
`--dry-run` to remove the managed integration. Check for
[project overrides](#existing-project-scoped-installations) or manual MCP
entries too. Resolve any remaining duplicates before enabling the plugin.
Keep the CLI if you use it directly or with other agents.

Use the commands for your client. For a local checkout, replace
`Locker-Room-Tools/synapse` with the absolute path to the checkout root.
The GitHub commands require the plugin catalogs and the pinned wheel
to be published. Keep local marketplace directories available.

### Codex

```console
codex plugin marketplace add Locker-Room-Tools/synapse
codex plugin add synapse@locker-room-tools
codex mcp list
```

### Claude Code

```console
claude plugin marketplace add Locker-Room-Tools/synapse
claude plugin install synapse@locker-room-tools
claude plugin details synapse@locker-room-tools
```

Restart the client in your project and review its usual trust prompts.
Ask it to find a known symbol with `synapse_orient` and verify the source
with `synapse_inspect`. Client-specific prefixes may appear on the tools.
The CLI's config checks inspect direct installations. Use the client
commands above to check plugin registration.

Codex can list the skill while the server is still starting. If the
tools are missing on the first request, wait for Synapse to connect
and retry in the **same thread**. This worked in the
[two-turn check](../research/navigation/NATIVE-0.9-110.md#codex-readiness).
If startup failed, check uv and the setup logs before reconnecting.
[Claude Code](../research/navigation/NATIVE-0.9-109.md#clients-and-project-selection)
used the current Git project automatically once connected, including
from a subdirectory of a linked worktree.

### Codex project selection

Codex launches the bundled server inside the plugin cache. The server
instructs the agent to pass the absolute project root as `workspace_path`
on **both** tools. For a linked worktree use its own root, even when
starting Codex in a subdirectory. An absolute subdirectory limits the
search to that directory. If expected files are missing, check the
root in the tool arguments. A missing or relative path returns an error.

Structural navigation needs no trust grant. For experimental verified
paths, first read [trusted project requirements](#verified-paths-in-trusted-projects).
The plugin forwards `SYNAPSE_TRUSTED_WORKSPACE` from the process that
launches Codex. Set it for that process only, to the canonical absolute
root of one project whose build tools you allow to run. Restart Codex
to change or remove the grant. It applies across threads in that process.
The agent must still pass the root explicitly.

With a grant, the plugin advertises [definition lookup](tools.md#opening-a-verified-call-by-position)
before it checks for a provider. The first indexed orientation, path or
definition request for that root selects the monitor. Other roots stay
structural and reject definition requests. If no provider is available,
expect `definition_rejected` and use ordinary inspection for source.
For paths, check `coverage.scope` for `verified-backend-calls`.
An unavailable first result may mean the monitor is still working.
If an optional tool was missing at selection time, install it and
restart the client.

### Plugin updates and recovery

For a Git marketplace, refresh the catalog and update the installed plugin.
Run the pair for your client, then reconnect.

```console
codex plugin marketplace upgrade locker-room-tools
codex plugin add synapse@locker-room-tools
```

```console
claude plugin marketplace update locker-room-tools
claude plugin update synapse@locker-room-tools
```

A higher required Synapse version installs alongside the previous one in
`~/.local/share/synapse/plugin-runtimes/` under your home directory.
The launcher reuses the newest compatible installation across clients.
Rolling a plugin back keeps the newer runtime. A checksum mismatch stops
startup. Review the reported directory and move it aside only if you
recognize it, then reconnect. For an incomplete parser download, restore
connectivity and reconnect. Direct CLI updates are independent.

Remove the plugin with `codex plugin remove synapse@locker-room-tools`
or `claude plugin uninstall synapse@locker-room-tools`. This leaves the
runtime, grammars and indexes available to other clients.

## Upgrading from 0.8.0

For a uv tool installation, run `uv tool upgrade locker-room-tools-synapse-mcp`
and `synapse grammars install`. Existing direct installations can stay in
place. Preview guidance updates with `synapse install <agent> --dry-run`
and repeat without `--dry-run` after reviewing the changes. For a pinned
project use `synapse setup <agent> --path . --dry-run` in that project
instead. See [merge safety](#merge-safety) before replacing edited files.
Plugin users update their plugin through the client separately.

On macOS and Linux, several projects can share one background watcher.
Closing the MCP clients can leave their watch sessions running. If you
have several active projects, close all clients using Synapse and use
the updated CLI to stop each project's session before reopening them.
Use the same account and Synapse data directory as the clients.

```sh
synapse watch stop --workspace /path/to/first-project
synapse watch stop --workspace /path/to/second-project
```

Repeat for any other active projects. If startup reports
`Shared watch version or settings differ`, follow the same steps or
let the old sessions expire. Stopping an already stopped workspace
is safe. Keep the indexes and avoid sending signals to the shared PID.
If an old client reports a newer writer contract, restart that client
with the updated installation. See [shared watcher settings](#shared-automatic-watcher)
for details.

Restart the clients to load the updated runtime. Structural
navigation still uses two tools. Verified paths depend on local tools,
project trust and build inputs. See [trusted projects](#verified-paths-in-trusted-projects)
for the supported configurations and limits.

## Worktrees, branch switches and index cleanup

Each workspace has a private SQLite database. Synapse uses the SHA-256
digest of its resolved absolute root path as the directory name under
`workspaces` in the Synapse data directory. The default data directory
is `~/.local/share/synapse` on macOS and Linux and `%LOCALAPPDATA%/synapse`
on Windows. `SYNAPSE_DATA_DIR` overrides it.

- A linked Git worktree gets its own database and watcher on first use.
  Synapse can start from a verified SQLite snapshot of the main checkout.
  Creating the worktree itself does no indexing. Symlinks to the same
  resolved directory share its index.
- A branch switch keeps one active index at the same path. A running
  watcher can reuse a recent branch snapshot. Queries can still see the
  previous state until the next sweep. A checkout can span several sweeps.
  Run `synapse index .` for an explicit scan.
- Removing a worktree stops its watcher on a subsequent sweep. The database
  stays in the global store. A missing path can also mean an unmounted
  drive. Reusing the same path can reuse the previous database until the
  workspace has been reconciled.

### Reusing a worktree index

Reuse is automatic on a cache miss. The main checkout must have a successful
clean build made by a version that records checksums. Its watcher may keep
running. Ordinary watch batches and incremental indexing update the evidence
for reuse, including files whose references changed because of another edit.

Synapse checks the Git links in both directions, parser binaries, extraction
rules and a sample of file hashes. For a clean index it verifies a private
SQLite backup. After edits in the main checkout it estimates how much
work a copy would require. Moving or removing a widely referenced file can
make a fresh build cheaper. When it chooses reuse, Synapse copies and
verifies the current rows and rebuilds search indexes. Both paths scan the
new worktree using its own ignore rules before publishing the index.

Synapse falls back to a fresh build if verification fails. This can happen
after an interrupted update, a change to the set of grammar binaries or a
write by an older installation. Older checksums that cover only the clean
database keep working until the first change. A new clean build enables
incremental checksums. No database migration or manual setup is required.
Worktrees with a separate Git directory, bare repositories and chains of
copies from other linked worktrees are outside this optimization.
The cost of a full database on disk remains per checkout.

To refresh the checksum manually, run `synapse index . --force` from
the main checkout while its watcher is stopped. An explicit `--force`
always bypasses reuse.
Set `SYNAPSE_WORKTREE_REUSE=0` to disable both snapshot creation for reuse
and importing a snapshot. Existing indexes continue to work normally.

### Returning to a Git branch

The running watcher detects changes between named local branches, including
in linked worktrees. It considers a snapshot when at least eight paths
change or a sweep finds both removals and new or changed files. It skips
small, independent changes such as moving a short file with no known
references from other files. The first switch can take longer while Synapse
saves the departing index. Returning to that branch can reuse the saved
work. A branch pointing at the same Git tree can share the copy within
that checkout.

Every restore compares the index against the **current working directory**.
Untracked files follow the usual language and ignore rules. Files you
deleted stay deleted. If a staged file has further edits, the on-disk
version wins. Synapse never checks out files, modifies staging or moves
untracked files.

When an automatic watcher goes idle, it saves a hash of the last branch
name, its Git tree ID and an index checksum locally. At wake it can reuse
a snapshot even if you switched branches while the watcher was asleep.
The first request still waits for reconciliation. A manual restart
without that hint, detached HEAD, unavailable Git or failed verification
uses ordinary reconciliation.

Synapse can keep **two additional copies per checkout**, each up to
128 MiB. As with the active index, they can retain information about
local files, including untracked files that have since been removed.
Inspect them with `synapse cache list`. Each copy has its own age. The
least recently used copies can be replaced to fit the shared storage
limit (5 decimal GB by default), even with daily cleanup disabled. Making
room for a snapshot never evicts a workspace index. Temporary files need
additional space during capture or restoration. On supported macOS and
Linux filesystems, Synapse tries to share unchanged disk blocks when
restoring a snapshot. The cache budget still counts the full file size.

Set `SYNAPSE_BRANCH_SNAPSHOTS=0` in the watcher's environment and restart
the watcher to disable branch copies only. `SYNAPSE_WORKTREE_REUSE=0`
disables both forms of reuse. Disabling reuse leaves existing copies
available for normal cache cleanup.

### Idle watchers

A watcher started automatically by MCP or setup exits after about 24 hours
without foreground use. It releases its process and writer lock. Connecting
an MCP client alone leaves a sleeping workspace asleep. The next navigation
request starts the watcher and waits for a successful scan before returning
indexed results. A large checkout can make that first request slower.

Set `SYNAPSE_WATCH_IDLE_HOURS` in the environment of the process that
launches the watcher. Positive values accept fractions. Zero keeps it
running. Invalid values use the default. Watchers poll for expiry and
coalesce usage timestamps, so the default threshold is approximate to
within about an hour plus the polling interval. A watcher started directly
with `synapse watch start` keeps running. Use `synapse watch restart` to
replace an existing automatic watcher with a manual one.

An automatic watcher also exits between sweeps when it detects that its
installed package version has changed, even with idle expiry disabled.
Restart the MCP client after updating. Watchers started by older releases
lack this check. Use `synapse watch status --workspace PATH` to inspect
one and `synapse watch stop --workspace PATH` to stop it explicitly.

On POSIX, the watcher can reuse hashes for unchanged files. Each poll
still discovers new, removed and ignored files. When a filesystem hides
a content change behind identical file metadata, detection can wait for
the periodic content check (600 seconds by default, plus polling and
scan time). Set `watch.reconcile_interval_s` to 1 in the global JSON
configuration and restart the watcher to hash on every poll. Windows
continues to hash on every poll.

### Native file events (experimental)

Install the `events` extra in the environment running Synapse, for example
`uv sync --extra dev --extra events` in a development checkout. Set
`SYNAPSE_WATCH_EVENTS=1` in the MCP server environment or in the shell
running a manual watcher. Stop an existing workspace watcher once and
restart the client for the change to take effect. For a shared host the
setting applies to each new session.

Check `synapse watch status --workspace PATH --json` for `events` or
`shared-events`. A file notification wakes the normal reconciliation
sweep early. Events confined to files inside ignored directories usually
skip the early sweep. Add noisy output directories to `.synapseignore`.
With the default five-second interval, a quiet automatic
watcher waits 5, 10, 20 and then up to 30 seconds between safety sweeps.
A missed event can therefore delay detection by 30 seconds plus scan time.
On resuming navigation after about 30 seconds without requests, an
automatic native watcher at the default interval gets an early scan
hint. Concurrent navigation requests for that workspace share a wait
of up to 300 ms for the writer. Separate native clients also try to
lock the existing use marker for up to 300 ms. Small workspaces can
skip the writer wait when all source paths and hashes match. A slow
sweep, unsupported locking or timeout can still leave a stale answer.
A detected edit returns the watcher to the initial interval. Manual polling,
an explicit interval argument or a non-default `watch.poll_interval_s`
keeps a fixed interval. The periodic content check remains in force.
Missing dependencies, failed native watches and a data directory inside
the workspace fall back to polling. Large checkouts and noisy generated
directories can make frequent sweeps expensive. Unset the variable and
restart the watcher to return to regular polling.

### Shared automatic watcher

On macOS and Linux, automatic watchers use one process per Synapse data
directory by default. No flag is needed. Restart MCP clients after upgrading.
Windows keeps per-workspace watchers. To use the previous behavior on macOS
or Linux, set `SYNAPSE_SHARED_WATCH=0` for both CLI and MCP clients and
restart them. Setting it to `1` still selects the shared host.

Two scans can run concurrently. During contention, a newly opened or
waking workspace can use a third slot for startup. This can temporarily
increase peak memory. Each workspace sleeps independently. The process
exits shortly after the last workspace stops. Use
`synapse watch stop --workspace PATH` to stop one workspace.
If `synapse doctor` reports a shared watch conflict, check the CLI and
plugin versions and their watch settings. Restart clients with matching
settings. If an older host remains active, close its clients and check
`synapse watch status --workspace PATH` for each affected workspace.
Stop those watchers individually and run `synapse doctor` again.
Sending a signal to the process affects every workspace.
A manual watcher started on a stopped workspace still runs separately.

Use the same Synapse version, global config path, idle timeout and reuse
settings across clients. If an existing host rejects a new session after
a settings change, stop its active workspaces or let them sleep before
retrying. A host crash interrupts every attached workspace. The next
navigation request restarts the watcher and reconciles that workspace.

Older installations can stop a watcher by PID. To isolate them, this
mode stores its indexes in `workspaces-shared-v1` under the Synapse data
directory. On first use, Synapse can clone a verified index from the
original store on filesystems supporting copy-on-write, such as APFS.
The original stays in place. Synapse checks the current checkout for
edits before publishing the new index. An active writer, missing full
checksum or unavailable clone support can require a fresh index.
Set `SYNAPSE_WORKTREE_REUSE=0` to skip this optimization as well as
worktree reuse. Both stores remain on disk. They share a cleanup policy,
with separate size limits and daily runs. Cache commands and automatic
collection only see the selected store.

Old automatic watchers from recent releases retire when they detect a
package upgrade. A manual watcher or a client still using the original
store can keep running. To inspect or stop one on macOS or Linux, run

```sh
SYNAPSE_SHARED_WATCH=0 synapse watch status --workspace PATH
SYNAPSE_SHARED_WATCH=0 synapse watch stop --workspace PATH
```

Use `SYNAPSE_SHARED_WATCH=0 synapse cache list` to check the original
store before reclaiming disk space. Switching stores never deletes it.

### Automatic index cleanup

Cleanup is off by default. Interactive installation and setup offer a
one-time choice. After you opt in, MCP sessions check for due work in the
background at startup and hourly. One session runs cleanup per shared
data directory every 24 hours at most. No system scheduler is installed.
When all clients are closed, cleanup waits until a later launch.

Review the policy, preview the default limit, enable it or turn it off.

```console
synapse cache auto
synapse cache prune --max-gb 5
synapse cache auto --enable --max-gb 5 --unused-days 30 --missing-days 7
synapse cache auto --disable
```

The settings apply across all projects that share this data directory.
Enable cleanup before launching the client. Disabling it also prevents
further passes in open sessions. Settings persist in `cache-policy.json`.
The last completed pass records aggregate counts and bytes without project
paths in `cache-last-run.json`.

1. Select indexes unused for 30 days by default, or 7 days for missing
   paths. Both options accept positive whole days. Age measures time since
   recorded use, including explicit indexing and foreground navigation.
   Polling alone never resets it. For older databases without a marker,
   Synapse uses the newer database or metadata modification time.
2. If remaining SQLite storage exceeds the soft limit (5 decimal GB by
   default), select branch snapshots first, then existing projects in order
   of least recent use. Keep workspace indexes used within the last day
   and the full missing-path grace period. Storage counts include SQLite
   sidecars.
3. Protect active indexes, unverifiable identities and the workspace index
   of the session running cleanup. Immutable snapshots age independently.
   Recheck workspace indexes under the writer lock. Skip changed or busy
   databases. Protected data can leave the
   store above the limit.

### Manual cleanup

```console
synapse cache list
synapse cache prune --missing-only
synapse cache prune --unused-days 60 --missing-days 14 --json
```

Manual commands use their own options. Without `--max-gb`, only age
thresholds apply. `prune` previews by default. Append `--apply` to delete
eligible databases. For example, `synapse cache prune --missing-only --apply`
limits deletion to missing paths. Both manual and automatic cleanup leave
project files, metadata, logs, settings and grammars in place. Navigation
rebuilds a removed index on demand.

## Checking for updates

Run `synapse update` to check PyPI now and choose whether to install the latest
compatible release. Use `synapse update --check` for a report without a prompt.
Stable installations follow stable releases. Release candidates can also receive
newer release candidates. Synapse skips yanked files and incompatible Python versions.

Automatic checks are off by default. Interactive install and setup ask
once. These choices are independent of index cleanup. Settings commands
work offline.

- Press **Enter** or run `synapse update --disable` to stay offline.
- Enter **y** or run `synapse update --enable` for interactive checks after
  successful `install`, `setup`, `doctor` or `status` commands. Redirected
  input or output, `--offline`, `--dry-run` and `--json` suppress prompts.
- Enter **b** or run `synapse update --background` to authorize a separate
  helper on MCP launch. This replaces interactive checks. Existing
  interactive consent never enables this mode.

The background helper checks public PyPI metadata at most once per 24
hours when clients start. It receives no project argument and runs with
its own standard streams. Startup does not wait for the result. A later
connection can include a cached version in the agent instructions once
per day. The client decides how to present it. A continuously open session
does not receive new notices. Ignore the notice to defer, or run
`synapse update --skip 0.8.0rc2` with the offered version to skip it.
Use `synapse update` to confirm an installation. The helper cannot install.
Doctor's internal MCP probe runs neither maintenance task.

When the interactive CLI offers an update, choose one of the following options.

- Press **Enter** to defer. Automatic checks run at most once every 24 hours.
- Enter **s** to skip this version until a newer release is available.
- Enter **y** to approve a pinned upgrade. Synapse verifies that it runs from
  the matching uv tool environment and that the launcher resolves inside it
  before invoking `uv tool install --force` with the exact version.
  Otherwise it prints a pinned manual command. For editable or project
  installations, use your existing package manager with the displayed pin.

An explicit `synapse update` bypasses both the waiting period and the skipped
version. It only reports when input or output is redirected. Preferences, the
last check time, and the skipped version are stored in `updates.json` in the
Synapse data directory (overridable with `SYNAPSE_DATA_DIR`). Background
checks store timing and release information in `update-schedule.json` and
`update-release.json`. Results expire after seven days. Restart your MCP
client after upgrading. Run `synapse doctor` in an existing workspace to
check the installed version and writer contract. Doctor can replace an
older incompatible watch writer. It probes a fresh MCP process and cannot
refresh tool descriptions cached in a running client.

The `server_instructions` check in `synapse doctor` and project setup
reports the navigation capabilities advertised by that fresh server.
Structural navigation is a healthy result. In an eligible
[trusted project](#verified-paths-in-trusted-projects), the
server can also advertise verified call paths.

The `mcp_call` check verifies the response format of `synapse_orient`.
An MCP error or malformed reply fails the check. An empty index can still
return a valid response, so check `indexed_files` for missing source.
Doctor leaves paths untested. If the server offers only structural
navigation, check the `path_verification` message. An explicit session
grant overrides saved trust, even if the variable is empty. For a trusted
root with one recognized manifest, run the suggested prerequisite check
from that root, for example `synapse backend list typescript --workspace .`.
Follow its next step, restart the client and verify a known call. If an
analyzer upgrade fails, check the active installation before retrying.
Avoid deleting the working installation.

A path can remain unavailable even after a
successful build, for example with a [linked C# source](../research/navigation/NATIVE-0.9-95.md).
For a specific call, check the status and `coverage.scope` of the
`synapse_inspect` result with `mode="path"`. Use the same environment as
your MCP client when checking a project. With `doctor --json`, read the
message of the same check.

Upgrading the package leaves installed instructions and skills in place.
To refresh copies, preview the scope you previously configured with
`synapse install <agent> --dry-run` for global files or
`synapse setup <agent> --path . --dry-run` for a supported project.
Resolve conflicts, then repeat without `--dry-run`. Project setup also
configures MCP, indexes the workspace and starts watching. Use the same
opt-outs and custom paths as before. Restart the client after refreshing.
After a global install, run `synapse doctor --agent codex --scope user`
to check the user MCP entry and global instructions. The check respects
the agent's home override, such as `CODEX_HOME`. Adapters without a
global instruction target report that the check is unsupported.

Without `--scope`, doctor checks the adapter's default MCP location
and the default project instruction path. Use `--scope project` to
check both project files. Project setup checks the file it wrote,
including a custom `--instructions-output` path, even when
`setup --scope user` places the MCP entry in user settings.
`setup --no-instructions` skips the instruction check.
These checks cannot verify what the model received.

## Supported agents

Every path below was verified against official documentation on 2026-08-17, and against upstream
source code where the documentation was ambiguous or wrong. Capabilities are independent: an
agent may support global MCP but no project MCP, or skills but no always-on instruction file.
Unsupported capabilities are skipped with a message, never guessed.

### Global files

| Agent | id | MCP config | Instructions | Skill | Home override |
|---|---|---|---|---|---|
| Claude Code | `claude-code` | `~/.claude.json` (hook: `~/.claude/settings.json`) | `~/.claude/CLAUDE.md` | `~/.claude/skills/synapse-code-context` | — |
| Codex | `codex` | `~/.codex/config.toml` | `~/.codex/AGENTS.md` | `~/.codex/skills/synapse-code-context` | `CODEX_HOME` |
| OpenCode | `opencode` | `~/.config/opencode/opencode.json` | `~/.config/opencode/AGENTS.md` | `~/.config/opencode/skills/synapse-code-context` | `XDG_CONFIG_HOME` |
| Hermes | `hermes` | `~/.hermes/config.yaml` | *(unsupported)* | `~/.hermes/skills/synapse-code-context` | `HERMES_HOME` |
| Gemini CLI | `gemini` | `~/.gemini/settings.json` | `~/.gemini/GEMINI.md` | `~/.gemini/skills/synapse-code-context` | — |
| GitHub Copilot CLI | `copilot` | `~/.copilot/mcp-config.json` | `~/.copilot/copilot-instructions.md` | `~/.copilot/skills/synapse-code-context` | `COPILOT_HOME` |
| Cursor | `cursor` | `~/.cursor/mcp.json` | *(unsupported)* | `~/.cursor/skills/synapse-code-context` | — |
| Windsurf | `windsurf` | `~/.codeium/windsurf/mcp_config.json` | `~/.codeium/windsurf/memories/global_rules.md` | `~/.codeium/windsurf/skills/synapse-code-context` | — |
| Cline | `cline` | `~/.cline/data/settings/cline_mcp_settings.json` | `~/.cline/rules/synapse.md` | `~/.cline/skills/synapse-code-context` | `CLINE_DATA_DIR`, `CLINE_MCP_SETTINGS_PATH` |
| Kiro CLI | `kiro` | `~/.kiro/settings/mcp.json` | `~/.kiro/steering/synapse.md` | `~/.kiro/skills/synapse-code-context` | `KIRO_HOME` |
| Qwen Code | `qwen` | `~/.qwen/settings.json` (hook: same file) | `~/.qwen/QWEN.md` | `~/.qwen/skills/synapse-code-context` | `QWEN_HOME` |
| Continue CLI | `continue` | `~/.continue/config.yaml` | *(unsupported)* | *(unsupported)* | `CONTINUE_GLOBAL_DIR` |
| Kimi Code CLI | `kimi` | `~/.kimi-code/mcp.json` | `~/.kimi-code/AGENTS.md` | `~/.kimi-code/skills/synapse-code-context` | `KIMI_CODE_HOME` |
| Factory Droid | `droid` | `~/.factory/mcp.json` | `~/.factory/AGENTS.md` | `~/.factory/skills/synapse-code-context` | — |
| Crush | `crush` | `~/.config/crush/crush.json` (hook: same file) | `~/.config/crush/CRUSH.md` | `~/.config/crush/skills/synapse-code-context` | `XDG_CONFIG_HOME` |
| Amp | `amp` | `~/.config/amp/settings.json` | `~/.config/amp/AGENTS.md` | `~/.config/amp/skills/synapse-code-context` | `XDG_CONFIG_HOME` |
| Zed | `zed` | `~/.config/zed/settings.json` | `~/.config/zed/AGENTS.md` | `~/.agents/skills/synapse-code-context` | `XDG_CONFIG_HOME` |
| Google Antigravity | `antigravity` | `~/.gemini/config/mcp_config.json` | `~/.gemini/GEMINI.md` | `~/.gemini/config/skills/synapse-code-context` | — |
| Goose | `goose` | `~/.config/goose/config.yaml` | `~/.config/goose/.goosehints` | `~/.agents/skills/synapse-code-context` | `XDG_CONFIG_HOME` |
| OpenClaw | `openclaw` | `~/.openclaw/openclaw.json` | *(unsupported)* | `~/.openclaw/skills/synapse-code-context` | `OPENCLAW_HOME` |
| GitHub Copilot (VS Code) | `copilot-vscode` | *(unsupported)* | *(unsupported)* | *(unsupported)* | — |
| Roo Code | `roo` | *(unsupported)* | *(unsupported)* | `~/.roo/skills/synapse-code-context` | — |

Home overrides are **per path**, not per agent. Cline is the clearest case: `CLINE_DATA_DIR`
replaces `~/.cline/data/`, which holds only the MCP settings file, while the global rules and
skill sit directly under `~/.cline/` and do not move. `CLINE_MCP_SETTINGS_PATH` overrides the
MCP settings file outright and wins over `CLINE_DATA_DIR`.

Copilot (VS Code) and Roo Code are project-scope only, so `synapse install copilot-vscode`
reports its global MCP config as unsupported and writes nothing; use
`synapse setup <agent> --path .` instead.

### Project files

`synapse setup <agent> --path .` writes project-scoped configuration.

| Agent | MCP config | Instructions | Skill |
|---|---|---|---|
| Claude Code | `.mcp.json` | `CLAUDE.md` | `.claude/skills/synapse-code-context` |
| Codex | `.codex/config.toml` | `AGENTS.md` | *(unsupported)* |
| OpenCode | `opencode.json` | `AGENTS.md` | *(unsupported)* |
| Hermes | *(unsupported)* | `.hermes.md` | *(unsupported)* |
| Gemini CLI | `.gemini/settings.json` | `GEMINI.md` | `.gemini/skills/synapse-code-context` |
| GitHub Copilot CLI | `.github/mcp.json` | `.github/copilot-instructions.md` | `.github/skills/synapse-code-context` |
| Cursor | `.cursor/mcp.json` | `.cursor/rules/synapse.mdc` | `.cursor/skills/synapse-code-context` |
| Windsurf | *(unsupported)* | `.windsurf/rules/synapse.md` | `.windsurf/skills/synapse-code-context` |
| Cline | `.cline/mcp.json` | `.cline/rules/synapse.md` | `.cline/skills/synapse-code-context` |
| Kiro CLI | `.kiro/settings/mcp.json` | `.kiro/steering/synapse.md` | `.kiro/skills/synapse-code-context` |
| Qwen Code | `.qwen/settings.json` | `QWEN.md` | `.qwen/skills/synapse-code-context` |
| Continue CLI | `.continue/mcpServers/synapse.yaml` | `.continue/rules/synapse.md` | *(unsupported)* |
| Kimi Code CLI | `.kimi-code/mcp.json` | `AGENTS.md` | `.kimi-code/skills/synapse-code-context` |
| Factory Droid | `.factory/mcp.json` | `AGENTS.md` | `.factory/skills/synapse-code-context` |
| Crush | `crush.json` | `CRUSH.md` | `.crush/skills/synapse-code-context` |
| Amp | `.amp/settings.json` | `AGENTS.md` | `.agents/skills/synapse-code-context` |
| Zed | `.zed/settings.json` | `.rules` | `.agents/skills/synapse-code-context` |
| Google Antigravity | `.agents/mcp_config.json` | `.agents/rules/synapse.md` | `.agents/skills/synapse-code-context` |
| Goose | *(unsupported)* | `.goosehints` | `.agents/skills/synapse-code-context` |
| OpenClaw | *(unsupported)* | *(unsupported)* | *(unsupported)* |
| GitHub Copilot (VS Code) | `.vscode/mcp.json` | `.github/copilot-instructions.md` | `.github/skills/synapse-code-context` |
| Roo Code | `.roo/mcp.json` | `.roo/rules/synapse.md` | `.roo/skills/synapse-code-context` |

Hermes, Windsurf, Goose and OpenClaw document no project MCP path, so `synapse setup` for those
agents fails with a message pointing at `synapse install`.

Several adapters share `AGENTS.md` (Codex, OpenCode, Kimi, Amp, Droid), and both Copilot
adapters share `.github/copilot-instructions.md`. The file keeps **exactly one** Synapse block
when installing multiple adapters. A recognized block is replaced in place.
Without a block, Synapse appends one. To keep the block for another agent
when uninstalling, use `--keep-instructions`.

The same block rule covers the shared global instruction file `~/.gemini/GEMINI.md`, which
Gemini CLI and Google Antigravity both read.

The same sharing applies to skills directories (`.agents/skills/` for Amp, Zed, Antigravity,
and Goose; `.github/skills/` for both Copilot adapters; the global `~/.agents/skills/` for Zed
and Goose): uninstalling one agent keeps the shared skill as long as another installed agent
still resolves to it, and the last uninstall removes it — at project and user scope alike.

### Per-agent notes

- **Hermes** — Synapse never writes `SOUL.md`; Hermes documents it as personality and tone
  configuration. `.hermes.md` is the dedicated project target because Hermes loads exactly one
  project context file, preferring it over `AGENTS.md`, `CLAUDE.md`, and `.cursorrules`.
- **Copilot CLI** — both `.mcp.json` and `.github/mcp.json` are documented for the CLI.
  Synapse writes `.github/mcp.json` because `.mcp.json` is already Claude Code's project path,
  and sharing one file would make entry ownership ambiguous on uninstall. Copilot reads
  `.github/copilot-instructions.md`, `AGENTS.md`, `CLAUDE.md` and `GEMINI.md` with **no
  documented precedence** between them, so the Synapse block is additive, not an override.
- **Cursor** — the only adapter that requires an explicit `"type": "stdio"` discriminator.
  Cursor User Rules are stored by the UI with no documented file, so global instructions are
  unsupported. The project rule sets `alwaysApply: true`; Cursor ignores globs and description
  for always-applied rules.
- **Windsurf** — `docs.windsurf.com` now redirects to `docs.devin.ai` and the product is
  documented as "Devin Desktop", where `.windsurf/rules/` is a supported legacy fallback
  behind `.devin/rules/`. Synapse writes `.windsurf/` to stay consistent with the
  `~/.codeium/windsurf/` MCP and skill paths, which were not rebranded.
- **Cline** — Cline's own docs advertise `~/.cline/mcp.json`, but its shared resolver reads
  `~/.cline/data/settings/cline_mcp_settings.json`; the discrepancy is a known upstream docs bug
  ([cline#11671](https://github.com/cline/cline/issues/11671)). Synapse follows the code. Because
  `~/.cline/` is documented as applying across the CLI, IDE and SDK, this one adapter covers the
  VS Code extension too; the historical extension-local globalStorage file is never written.
  **Upgrading from 0.5.4 or earlier:** that release wrote `~/.cline/mcp.json`,
  `~/.cline/data/settings/rules/synapse.md` and `~/.cline/data/settings/skills/`. Those paths are
  no longer managed, so delete them by hand — or run `synapse uninstall cline --global` on the
  older version *before* upgrading.
- **Kiro CLI** — `inclusion: always` is documented on the IDE steering page, not the CLI
  steering page, which shows no frontmatter at all. This is a cross-surface inference.
- **Gemini CLI / Qwen Code / Copilot CLI** — the context filename is user-configurable
  (`context.fileName`), so `GEMINI.md` / `QWEN.md` are documented defaults, not guarantees.
- **Continue CLI** — `config.yaml` has mandatory `name`, `version`, and `schema` keys, so
  Synapse **never creates it**; `synapse install continue` fails with a clear message when the
  file is absent, and uninstall removes the Synapse list entry without deleting the file. The
  project target is a standalone block file Synapse owns end to end. Continue is the only
  adapter whose servers are a YAML **list** matched on an inner `name` field.
- **Goose** — the only adapter that spells the executable `cmd` instead of `command`, and its
  entries carry a required, non-defaulted `enabled: true`. MCP config is global-only, but Goose
  does read a project `.goosehints`, so the adapter declares project instruction and skill
  targets. Note that `synapse setup goose` fails (no project MCP path), so those project files
  are not written by any command today.
- **Crush** — every MCP entry needs `"type": "stdio"`, and the schema is
  `additionalProperties: false`, so Synapse emits exactly `type`, `command`, `args`. Hooks and
  MCP servers share one `crush.json`; installing both leaves a single file and uninstalling both
  removes it. Upstream now prefers a `crushrc` shell script and documents `crush.json` as
  deprecated but still supported — Synapse writes the JSON form.
- **Amp** — servers live under the single literal settings key `"amp.mcpServers"` (one key
  containing a dot, not a nested path), which is why the same key works inside VS Code settings.
  Workspace-config servers require in-app approval before Amp will start them. Amp documents no
  `.amp/skills/`, so the project skill goes to the shared `.agents/skills/`.
- **Zed** — Zed picks the **first** match from a fixed list of nine instruction filenames, in
  which `.rules` ranks first, so Synapse writes `.rules` to guarantee the block is the file Zed
  reads. Zed settings are JSONC; Synapse writes strict JSON, which Zed accepts, but a config
  that already contains comments cannot be round-tripped and is reported as an error rather than
  rewritten. The `"source": "custom"` field seen in older third-party guides is absent from
  current docs and is not emitted.
- **Google Antigravity** — the global skills directory is `~/.gemini/config/skills/`, *not* the
  `~/.agents/skills/` that Zed and Goose use. Synapse writes the owned `.agents/rules/synapse.md`
  rather than joining `AGENTS.md`, keeping one fewer writer on that shared file.
- **OpenClaw** — a single global config, with servers nested under `mcp.servers` rather than a
  top-level `mcpServers`. Its config format is JSON5, but OpenClaw itself reserializes to strict
  JSON on write, so Synapse's strict-JSON round-trip loses nothing it would have kept. OpenClaw's
  "workspace" is the agent home (`~/.openclaw/workspace`), not your repository, so there is no
  project instruction target — a repo-root `AGENTS.md` would never be read.
- **GitHub Copilot (VS Code)** — reads `.vscode/mcp.json` under the root key **`servers`**, not
  `mcpServers`. Project scope only: the user-profile `mcp.json` path is undocumented and moves
  with VS Code builds and profiles, so Synapse will not guess it. This adapter shares
  `.github/copilot-instructions.md` and `.github/skills/` with the `copilot` CLI adapter.
- **Roo Code** — project MCP only. The global `mcp_settings.json` lives under a storage base the
  user can relocate, so it is not safely addressable; the global *skills* directory `~/.roo/skills/`
  is a documented plain path and is supported. Roo rule files use no frontmatter convention.

### Merge safety

JSON and YAML configs are merged structurally: installing adds or updates only the `synapse`
entry and uninstalling removes only that entry. YAML is read and written round-trip, so
comments, key order, and anchor/alias pairs in a user's `config.yaml` survive; an anchor with
no alias is dropped, which changes formatting but not meaning. Codex TOML uses explicit managed
markers. Invalid configuration stops the merge.

After a tool upgrade, run `synapse setup codex --path . --dry-run` to check
the planned MCP change. Setup checks for conflicts before downloading
grammars or indexing. A managed project command stays unchanged if only
`bin/python` and `bin/python3` differ and both point to the same file in
the active virtual environment. Review any other differences before
using `--force`.

In shared instruction files such as `AGENTS.md`, Synapse checks the
section text against known templates. A heading alone is insufficient.
An edited section, duplicate headings or broken legacy markers stop
installation. Uninstall leaves the affected section in place. Move your
notes under a separate heading and review any remaining differences
before retrying. Unknown older templates may need manual migration.

Dedicated rule files such as Kiro's `steering/synapse.md` include any
required frontmatter in the check. Only explicit `--force` can replace a
conflicting dedicated file or edited skill. Back up your edits first.
Managed skills use file hashes from their manifest. For marker-only
0.5.0 installations Synapse checks the packaged release hashes. An
unrecognized or changed skill is left in place during removal.

### Hooks

The Synapse hook is **suggest-only**: it adds a line of context reminding the agent to prefer
`synapse_orient`/`synapse_inspect` when it is about to run `grep`, `rg`, `cat`, `find` or `tree`
in an indexed workspace. It never blocks, never auto-approves, and returns silently on any error.

An agent therefore qualifies only if its hook system can **inject context while allowing the
call**. A hook that can only block or deny cannot express a nudge, and Synapse will not repurpose
a denial to deliver one.

| Agent | Hook file | Qualifies |
|---|---|---|
| Claude Code | `~/.claude/settings.json` | yes — `hookSpecificOutput.additionalContext` |
| Crush | `~/.config/crush/crush.json` | yes — `context`, with the decision omitted so the normal permission prompt still runs |
| Qwen Code | `~/.qwen/settings.json` | yes — `additionalContext`, alongside a required explicit `"allow"` decision |
| Gemini CLI | — | no — has no `PreToolUse` event; `BeforeTool` has no `additionalContext` |
| Factory Droid | — | no — docs explicitly exclude `additionalContext` from `PreToolUse` |
| Cursor | — | no — `agent_message` is documented only for denials |
| Cline | — | no — context lands on the *next* turn, too late to redirect the current call |

Crush and Qwen keep hooks in the same file as their MCP config; installing both leaves one file,
and uninstalling both removes it. Skip the hook with `synapse install <agent> --no-hook`, and
keep it on uninstall with `synapse uninstall <agent> --global --keep-hook`.

Qwen's documentation states that `PreToolUse` supports context injection, but every worked
example pairs `additionalContext` with a `deny` decision, so delivery on the allow path is
unconfirmed upstream. If your Qwen build ignores it, `--no-hook` disables it cleanly.

### Investigated and deferred

These agents were researched against official documentation and deliberately not implemented.

| Agent | Blocker |
|---|---|
| Amazon Q Developer CLI | `~/.aws/amazonq/mcp.json` is now legacy, read only when an agent sets `useLegacyMcpJson: true` (default undocumented). The current per-agent file contract has no single canonical target to merge into. |
| JetBrains Junie | No technical blocker — `.junie/mcp/mcp.json` and `~/.junie/mcp/mcp.json` fit the adapter model. Held back only by the scope of this release. |
| Trae | No officially documented config file path; MCP setup is an in-IDE flow. The `~/.trae/mcp.json` path in circulation comes from a third-party repository. |
| Aider | No MCP client at all — MCP support is an open feature request, so there is nothing to configure. |

## First request in a repository

The first navigation call initializes the workspace lazily:

```text
synapse_orient(terms=["..."])
```

The MCP server resolves the nearest Git root from its current directory, or uses that
directory when no Git root exists. Both navigation tools use the local grammar cache.
A Python-only workspace can initialize with just the Python grammar installed. If a
source file included in the index needs a missing grammar, navigation reports its name.
Run `synapse grammars install` while online, then retry. Navigation creates or updates
the index and starts the detached daemon as needed.

In a running workspace the watcher discovers new files on its next polling sweep.
Until then, navigation serves the previous index. If a new file requires an
unavailable parser, the sweep fails and subsequent navigation reports that parser.

On `--profile full`, `synapse_ensure_workspace` explicitly prepares the workspace
and can download missing supported grammars. Full-profile query tools require an
initialized, healthy workspace.

To prepare a workspace manually and check its status, run:

```console
synapse init --path .
synapse status --path . --json
```

`status` is read-only and reports `uninitialized`, `initializing`, `ready`, or `degraded`
without creating cache directories. `init --dry-run` previews initialization, and
`init --offline` forbids grammar downloads.

### Missing or wrong definition

Save the file. Ask the agent to search for the exact name and the file
in the same request. For example, for a Go function in the repository root:

```text
Use synapse_orient with terms ["Leaf", "Demo.go"]. Show which term
matched each result and open Leaf only if it is in Demo.go.
```

- **Wrong definition.** If several files declare `Leaf`, repeat the name
  search with `path_scope="Demo.go"`. Use the repository-relative path.
- **File found, name missing.** A file match can surface other declarations.
  If `Leaf` is in `unmatched_terms`, check the spelling and read the saved
  file before concluding that the function is missing.
- **File missing.** Confirm the client opened the right repository or
  worktree. If `coverage.reason` is `empty-index`, the index contains no
  files. Check whether `.synapseignore` excludes the source directory.

For a CLI connection, run `synapse ignore list --path .` from the repository
root to see the effective rules. Correct only unintended exclusions.
Wait for the next watcher scan or run `synapse index .` with the same CLI
and data directory as the server. Repeat the search and compare the
definition's file and line with your editor.

## Data and daemon lifecycle

SQLite indexes, metadata, daemon status, journal, and logs are stored outside repositories in
a deterministic per-workspace data directory. Multiple repositories receive independent
indexes and daemon processes.

For an initialized workspace, MCP startup restores a missing daemon before exposing query
tools. A new workspace may start MCP without a daemon; the navigation tools (and
`synapse_ensure_workspace` on the full profile) initialize it on first use. Once
initialized, daemon failure is a hard error.

Manual diagnostics remain available:

```console
synapse watch status --workspace . --json
synapse watch restart --workspace .
synapse doctor --path . --agent codex --scope user
```

## Existing project-scoped installations

`synapse install` never removes any project-scoped file, including `.mcp.json`,
`.codex/config.toml`, `opencode.json`, `AGENTS.md`, and `CLAUDE.md`. When a project-scoped
Synapse MCP entry exists in the current repository, install reports that it overrides the
global entry and prints a safe removal command:

```console
synapse uninstall codex --path . --scope project
```

Keep project scope when the integration is intended to be committed or pinned to one
workspace. The compatible advanced setup command remains:

```console
synapse setup codex --path .
```

It installs grammars, indexes immediately, writes project-scoped MCP, instruction, and skill
files for the capabilities that agent supports, starts the daemon, and runs doctor. Use
`--no-instructions` or `--no-skill` to skip an artifact. For an agent with no documented
project MCP path (Hermes, Windsurf, Goose, OpenClaw) it fails and points at `synapse install`
instead.

## Upgrading from `synapse-mcp`

The distribution was renamed while the executable and Python package stayed the same:

```console
uv tool uninstall synapse-mcp
uv tool install --upgrade locker-room-tools-synapse-mcp
synapse install codex
synapse --version
```

Restart the agent after updating its global MCP integration.

If `synapse` raises `ModuleNotFoundError: No module named 'synapse'` instead of running,
`~/.local/bin/synapse` resolves to a stale shim rather than a real install — most often an old
**editable** `uv tool install synapse-mcp` whose source checkout was moved or deleted. Confirm
with:

```console
which -a synapse
uv tool list
```

Uninstall the stale tool (`uv tool uninstall synapse-mcp`) and reinstall as shown above. If a
`pipx` install of `locker-room-tools-synapse-mcp` is also present, keep only one manager on
`PATH` — a second manager cannot claim `~/.local/bin/synapse` while another owns it.

## Developing against a local checkout

`uv tool install <path>` builds a **snapshot**: the installed tool keeps serving that
copy no matter how much you edit the checkout afterwards. Tests then run green in the
repository while your editor's MCP host answers from stale code — validation that looks
convincing and is not.

Install the checkout as editable so the tool and the repository are the same code:

```console
uv tool install --force --editable /path/to/synapse
```

Then **restart every MCP host** (editor, agent, CLI daemon). Hosts keep the server
process alive across requests, so a replaced executable is not picked up until that
process restarts; a running watch daemon also holds the old code, so stop it with
`synapse watch stop` first if one is running.

To check which build is actually answering:

```console
synapse status --json
```

The `runtime` block reports `package_version`, `package_location` (the directory the
code was imported from), and `editable`. `editable: false` with a `source_url` pointing
at your checkout is exactly the misleading case above: a snapshot built from the repo
path rather than a live link. The same block is returned by `synapse_ensure_workspace`
and `synapse_workspace_stats`, so an agent can check it without shell access.

Run the CLI reinstall yourself. Plugin updates use a separate managed environment.

<span id="trusted-projects-in-the-09-development-build"></span>

### Verified paths in trusted projects

#### Detect projects and install a helper

Run `synapse backend install --detect` from the repository root to preview
Go, C#, TypeScript, checked JavaScript, Python and Rust project manifests.
For these languages the preview checks names and file metadata only.
For Rust it reports a missing
or linked Cargo.lock. Use `synapse backend list rust --workspace .` to check
tool and helper files. If none of these manifests match on POSIX,
the preview checks for a [self-contained JVM project](#source-only-jvm-projects).
It may read a POM or Gradle scripts up to 64 KiB each. It runs no build tools.

The preview cannot verify SDK readiness or membership in a shared build. If several
projects match, review the suggested [manifest choices](#select-projects-by-manifest).

On Linux x86_64, macOS arm64 or Windows x64, choose the command for your
language. Windows x64 requires Synapse 0.44.0 or later. Go requires the native
Go 1.26.2 SDK. Roslyn requires a .NET 11 SDK and runtime with RID `linux-x64`,
`osx-arm64` or `win-x64` matching the host. Restore the C# project separately
before using it.

```sh
synapse backend install go
synapse backend install csharp
```

Each command downloads only that helper from the matching public GitHub
release over HTTPS. Synapse checks the size and SHA-256 recorded in the
installed package before extraction or execution. No GitHub login or GitHub
CLI is needed. If you work offline or the matching release has no helper
for your host, use the
[local Go executable](#offline-go-helper) or [Roslyn directory](#offline-roslyn-helper).
Installation runs no project tools and grants no workspace access.

With Node.js on PATH, install the compiler or language server for the
selected family. Each command fetches one official npm archive over HTTPS
and verifies its pinned size and SHA-256 before unpacking it. Synapse runs
the helper check on isolated inputs without npm or workspace approval.

```sh
synapse backend install typescript
synapse backend install python
```

The pins are [TypeScript 6.0.3](https://github.com/microsoft/TypeScript/releases/tag/v6.0.3)
and [Pyright 1.1.414](https://github.com/microsoft/pyright/releases/tag/1.1.414).
Use [`--package DIR`](#offline-typescript-and-python-tools) for a trusted
local copy. Restart Synapse after installing a helper and grant project
access separately before verifying a saved call.

For Python, check the root `pyrightconfig.json` before restarting. For
example, a Synapse server running Python 3.12 accepts
`{"pythonVersion": "3.12"}`. Match the server interpreter, which may
differ from your shell Python. Extra keys such as `include` leave this
integration in structural mode even when Pyright is installed. Review
the [supported settings](#check-backend-prerequisites) before changing an
existing project configuration.

#### Remember a trusted workspace

Review the project and its build inputs first. Granting trust
allows project code to run. From the exact workspace root, run

```sh
synapse trust .
synapse trust status .
```

Restart the MCP server to use the saved grant. The grant belongs to the
host profile and the selected directory. Sibling directories need their own
approval. To withdraw the grant, run `synapse trust revoke .` and restart
the server. Already running tools can continue until shutdown. An explicit
session grant takes precedence and must be removed separately.

On Windows, saved approvals require Synapse 0.44.0 or later and an
owner-controlled directory on a fixed local NTFS drive. Use the exact path
and capitalization. Synapse rejects junctions, network
paths and directories writable by other ordinary users. It keeps grants
in a private `trust-windows` directory under the Synapse data directory.
Replacing a project directory invalidates its grant. Revoke the old grant
at that path before approving the replacement. If the checks fail, structural
navigation remains available.

#### Start one trusted client session

If you already use the Synapse plugin in Codex, Claude Code or OpenCode,
you can enable navigation for one client process without editing MCP
settings. Use one supported root manifest or select a C# entry explicitly.
Install the client and runtime on PATH outside your project.

| Root manifest | Prerequisites | Expected definition provider |
| --- | --- | --- |
| `go.mod` | Go SDK and [Go helper](#offline-go-helper) | `go/packages` |
| One `*.csproj` | .NET SDK, [Roslyn helper](#offline-roslyn-helper) and a restored single-target project | `Roslyn` |
| `tsconfig.json` or `jsconfig.json` | Node.js and [TypeScript tools](#offline-typescript-and-python-tools) | `TypeScript` |

Preview the selected project, helper files, runtime, client and absolute
workspace path. The preview runs no project tools.

```sh
synapse backend start codex --workspace .
```

For a C# project that references a sibling library, start at the repository
root. Use the same entry for the preview and the trusted launch.

```sh
synapse backend list csharp --workspace .
synapse backend start codex --workspace . --project Api/Api.csproj
# After reviewing the preview and trusting the workspace:
synapse backend start codex --workspace . --project Api/Api.csproj --trust
```

This requires a server running Synapse 0.35.0 or later. Update the Codex or
Claude Code plugin along with the CLI. For OpenCode, use the updated
`synapse` on PATH. An older managed runtime may ignore the selection and
open a different root project. Explicit server manifest flags take precedence.
The launcher checks for `obj/project.assets.json` beside the selected project.

If C# restore output is missing, review the project before running
`dotnet restore`. For a missing TypeScript compiler, run
`synapse backend install typescript`.
The launcher never runs these setup steps for you.

If you trust this project and its build
inputs, repeat the command with explicit approval.

```sh
synapse backend start codex --workspace . --trust
```

Use `claude-code` or `opencode` instead of `codex` for those clients.
The launcher sets `SYNAPSE_TRUSTED_WORKSPACE` for the client and its
descendants, including other threads in that process. It leaves the parent
shell and client configuration unchanged. Exit the client and restart it
normally without that variable. If you also saved a workspace grant, revoke it to return to structural navigation.

Starting the client does not verify a call. Ask the agent to
[open a known call](tools.md#opening-a-verified-call-by-position) and check
the returned file, line and provider against the table above. If the project has a
`go.work` or multiple manifests, use [explicit selection](#select-projects-by-manifest).

#### Check backend prerequisites

Run `synapse backend list` in the same environment as your server to
check local grammars, helper files and host tools. Add a language ID to
focus on one setup, for example `synapse backend list java`,
`synapse backend list swift` or `synapse backend list tsx`. Languages
without a semantic backend show only structural support. The command shows
which queries each backend supports and how to enable it. It does not
download tools, run them, start a server or modify the workspace.
`found` means a file was detected. Explicit tool paths can differ from
PATH. Only the server can verify activation, versions, project inputs and
current evidence. For a verified path, check for `status="found"` and
`coverage.scope="verified-backend-calls"` in the inspect response.

To diagnose a specific project, run `synapse backend list go --workspace .`
from its root. Replace `go` with another language ID or omit it for the
full inventory. Check the canonical directory, effective trust and the root
manifest. An explicit `SYNAPSE_TRUSTED_WORKSPACE` overrides saved trust,
even when empty. Multiple candidates
disable automatic selection. For a nested C# project, choose the entry
explicitly when starting the server. An exact trust match does not prove
that a backend loaded.

Read the `Next` line under each of the five manifest-based backends.
It prioritizes root manifest issues (including a missing Rust lockfile),
missing PATH tools and helper files, trust, then explicit project selection.
For example, if Go is on PATH but the helper is missing, stage the
[Go helper](#offline-go-helper) in the displayed data directory.
Rerun the command after addressing each issue. A language filter narrows
the report but does not change automatic selection when serving.

Even if all files are present, the command has checked no calls. Start
the server and use `synapse_inspect` in `path` mode with the caller and
target handles for a known saved call. Require both `status="found"` and
`coverage.scope="verified-backend-calls"`. A structural path alone cannot
confirm semantic analysis. Structural navigation remains available without
granting trust.

Choose the setup for your language. The first five rows use automatic
selection with one supported root manifest in a trusted workspace.
Run `synapse serve --workspace DIR` after setup. For `mode="path"`,
pass the caller and destination handles from `synapse_orient`. For
`mode="definition"`, pass one caller handle, line and UTF-8 byte column.

| Language ID | Prerequisites and activation | Inspect mode |
| --- | --- | --- |
| `typescript`, `tsx`, [`javascript`](#checked-javascript) | Node.js, [offline installer](#offline-typescript-and-python-tools) and one root `tsconfig.json` or `jsconfig.json` | `path`, [`definition`](tools.md#opening-a-verified-call-by-position) |
| `python` | Node.js, [Pyright](#offline-typescript-and-python-tools) and `pyrightconfig.json` | `path`, [`definition`](tools.md#opening-a-verified-call-by-position) |
| `go` | Go SDK, [Go helper](#offline-go-helper) and `go.mod`, [independent modules](#independent-go-modules) or [a shared workspace](#go-workspaces) | `path`, [`definition`](tools.md#opening-a-verified-call-by-position) |
| `rust` | Cargo, rustc, Node.js, [Rust tools](#offline-rust-tools), cached dependencies and a current `Cargo.lock` beside `Cargo.toml` | `path`, [`definition`](tools.md#opening-a-verified-call-by-position) |
| `csharp` | .NET SDK, [Roslyn helper](#offline-roslyn-helper) and a restored single-target `.csproj` | `path`, [`definition`](tools.md#opening-a-verified-call-by-position) |
| `java` | [Full JDK](language-support.md#java-cli-setup), `JAVA_HOME`, `synapse backend install java`, then trust a [self-contained project](#source-only-jvm-projects) or add `--java-source-dir src` to serve | `path`, `definition` |
| `c`, `cpp` | [clangd on POSIX](language-support.md#clangd-header-definitions), `--clangd PATH` and repeated `--clang-source FILE` for one source and its sibling headers | `definition` |
| `php` | [PHPantom on POSIX](language-support.md#php-saved-file-definitions), `--phpantom PATH` and either `--php-source-dir DIR` or repeated `--php-source FILE` for one Composer PSR-4 mapping | `definition` |
| `swift` | Install a Swift toolchain with SourceKit-LSP on POSIX. Add `--swift-sourcekit-lsp` for a [supported Swift package](language-support.md#swift-saved-file-definitions) | `definition` |
| `kotlin` | [POSIX setup](../backends/kotlin/README.md#cli-setup) with `JAVA_HOME`, `KOTLIN_HOME`, `synapse backend install kotlin` and a [source-only project](#source-only-jvm-projects) or explicit file approvals | `definition` between top-level Kotlin functions or `path` to static Java methods |

Structural navigation works
without any extra tools or trust grants. To enable verification,
the launching host can set `SYNAPSE_TRUSTED_WORKSPACE` to the canonical
absolute path of one trusted project for that server process. Only grant
trust where running local project tools is acceptable. Keep the tool
directory outside the project and under host control. Never source the
grant from a checkout. Remove it and restart the server to disable analysis.

Synapse recognizes a [Go module](../research/navigation/NATIVE-0.9-26.md),
[Rust workspace](../research/navigation/NATIVE-0.9-27.md),
[C# SDK project](../research/navigation/NATIVE-0.9-29.md),
[TypeScript project](../research/navigation/NATIVE-0.9-31.md) or
[Python project](../research/navigation/NATIVE-0.9-33.md) when the local
tools have already been provisioned. Multiple recognized root manifests
keep structural navigation by default. You can
[select projects by manifest](#select-projects-by-manifest).
Rust requires a current lockfile and offline dependencies.
Automatic C# selection requires one root `.csproj`, one target framework and
existing restore assets. Synapse uses Debug and never runs a package
restore. Build scripts and MSBuild evaluation can execute project code.
The wheel does not install or download these tools. Agent configuration
and tool selection stay the same.

Roslyn can follow a direct call from a root `App.csproj` to a referenced
`Library/Library.csproj` in the same workspace. Restore both projects for
the same framework. If the root project uses SDK compile globs, exclude
the library sources from its own compilation with
`<Compile Remove="Library/**/*.cs" />` alongside the `ProjectReference`.
A solution file alone does not select an entry project.

For sibling projects, open the trusted solution root and explicitly select
the API project. For example, `Api/Api.csproj` can reference
`../Library/Library.csproj` with `ProjectReference`. Restore both projects
before starting the server. Keep their sources inside the trusted root.

```sh
SYNAPSE_TRUSTED_WORKSPACE="$(pwd -P)" synapse serve --workspace . \
  --approve-manifest Api/Api.csproj
```

Use one relative path with forward slashes and no links or parent traversal.
This selects the entry project and its project references. Synapse does not
parse the solution or run restore. Check a direct static call using
`synapse_inspect` in `definition` or `path` mode. If an input leaves the
workspace or restore assets are missing, use structural navigation.

In trusted C# projects, creating or removing a local file can change
which sources MSBuild includes. Synapse [checks file names](../research/navigation/NATIVE-0.9-78.md)
during refresh, so even unrelated additions can temporarily suspend
verified paths. If a custom build reads the contents of a file outside
the tracked input types, restart the server after changing that file.

A [linked C# source](../research/navigation/NATIVE-0.9-95.md) outside
the workspace can leave verified paths `unavailable` across the project,
even when the project builds and `synapse doctor` reports support.
MSBuild can read files outside the granted directory during evaluation.
The grant controls when Synapse starts analysis. It does not sandbox
MSBuild. Keep the grant scoped to the project. Open the parent separately
without a grant for structural navigation across both directories.

If any directory above the C# workspace contains `Directory.Build.props`
or `Directory.Build.targets`, the server starts with structural navigation.
This includes [settings shared by several projects](../research/navigation/NATIVE-0.9-75.md).
The check applies even if the workspace has its own file of the same
name. An active verified session suspends paths while a parent file is
present and can recover after removal. A session that started structural
needs a restart to recheck eligibility. Keep the trust grant limited to
the intended workspace.

For a [multi-target C# project](../research/navigation/NATIVE-0.9-47.md),
the server starts in structural mode. If you later switch to one target
and restore it, restart that session to enable verified paths. An
already active C# session can recover after a matching single-target
restore without restarting.

Verified C# paths require the [Roslyn project helper](#offline-roslyn-helper)
with protocol `synapse-roslyn/2`. Run `dotnet RoslynProject.dll --info`
in the helper directory to check it. Upgrade the complete helper directory
and restart the server. A protocol 1 helper leaves the session structural.

An explicit import outside the workspace or an unsupported MSBuild
`Exists` condition can make verified paths unavailable for the project.
If `coverage.reason` is `unsupported-inputs`, use compact inspection.
Retrying the same inputs cannot restore verification. A supported local
project can recover in the same session when the inputs change.

For the Rust trial, check that the host has matching `rust-src` and
can resolve the standard library's locked dependencies offline in the
server's Cargo home. A successful project build alone can still leave
some calls unresolved. The [offline check](../research/navigation/NATIVE-0.9-43.md#offline-check)
uses the host toolchain outside the project. If the library manifest
is missing, check the matching rust-src component first. If Cargo
reports missing packages, check the host's offline registry cache.
The [two-crate comparison](../research/navigation/NATIVE-0.9-44.md)
shows why the server can still verify some paths in either case.
Restart the server after changing the toolchain or its cache.

The TypeScript backend supports self-contained TS, TSX and checked JavaScript projects with a
single root `tsconfig.json` or `jsconfig.json`. Use the [offline installer](#offline-typescript-and-python-tools)
and restart the server. Existing fixed layouts with `calls.cjs` and
`node_modules/typescript` under `typescript/` still work when no managed
slot is selected. Synapse never searches the project for a compiler.
An older helper with the `synapse-typescript/2` handshake can still
supply paths without program membership. Without that handshake,
ordinary capture stays structural.

Installed dependencies are supported when the project has a
root `package.json` and package imports resolve to declarations.
The usual 2,048-file and 8 MiB limits cover local .ts, .tsx, .js and .json inputs
plus all files under node_modules, including unused packages.

On POSIX, if that content exceeds 8 MiB, the current helper can
request just the files TypeScript reads. This requires a bounded
inventory of at most 2,048 entries, including directories. The project
files read by the compiler and required root metadata must together
fit 8 MiB. Captured bytes must be UTF-8. Changes to package metadata
can make a previously unused file necessary. A failed read then
withholds verified paths until recovery.

For a TypeScript app with one local library, run the
[offline installer](#offline-typescript-and-python-tools) again to update
the helper, then restart the server. In the root `tsconfig.json`, use
`"files": ["main.ts"]` and `"references": [{"path": "./lib"}]`.
Set `"composite": true` in the compiler options of `lib/tsconfig.json`
and list `rates.ts` in its `files`. A direct call in `main.ts` to an
import from `./lib/rates` can now open `lib/rates.ts` through
`synapse_inspect` in `definition` or `path` mode. No build is required.
Keep both projects within the whole-tree limit of 2,048 captured files
and 8 MiB. The root must include application files. A solution config with
an empty `files` list and no application sources stays structural. The
library must have no further project references.

If the library is already built, keep its `outDir` inside the library,
for example `"outDir": "dist"`. Synapse follows the saved TypeScript source
even when the generated declarations are stale. Only JavaScript outputs
predicted by the compiler get this exception. Unrelated `.js` files in
the same directory still require [checked JavaScript](#checked-javascript).

Missing helper support, links (including linked package binaries),
other nested project configs, both root configs together and local `.jsx`, `.mjs`, `.cjs`, `.mts`
or `.cts` files leave the server structural at startup. The compiler runs in the background on larger trees. Verified
paths can be unavailable during analysis or if the compiler rejects
the configuration, references, ambient types or selected sources.
Structural source and relation queries remain available. Synapse
never installs packages or runs their scripts.

The Python trial uses the server's own external interpreter. Provide
Node.js on PATH and run `synapse backend install python` to stage Pyright
in the Synapse data directory. A single root
`pyrightconfig.json` must specify `pythonVersion` matching the server's
major and minor version. The supported optional settings are
`typeCheckingMode` set to `basic`, `extraPaths` and `stubPath`. Use
relative directories containing captured Python files or stubs.
The same 2,048-file and 8 MiB limits cover .py, .pyi and configuration
files together. Projects with local virtual environments, links or
native extensions keep structural navigation at startup. Restart
the MCP server after installing, replacing or removing a package in
its interpreter environment, or after changing tools. The running
server does not monitor host package changes. The
[import check](../research/navigation/NATIVE-0.9-49.md) withholds
unproven calls through external re-exports. It does not refresh the
interpreter environment.

#### Checked JavaScript

For a project with local `.js` files, run `synapse backend list javascript`.
Use the [TypeScript installer](#offline-typescript-and-python-tools) from
Synapse 0.15.0 or later, even if an older helper already handles TS.
Restart the server after updating the helper.

The compiler must check the JavaScript. For example, a project with
`app.js` importing a named function from `lib.js` can use this root
`jsconfig.json`. This enables JavaScript type checking for the project.

```json
{
  "compilerOptions": { "checkJs": true, "types": [] },
  "files": ["app.js"]
}
```

If you already use `tsconfig.json`, set both `allowJs` and `checkJs` to
`true` there. Use only one root config. The compiler enables `allowJs`
by default in `jsconfig.json`.

In a [trusted workspace](#verified-paths-in-trusted-projects), ask the
agent to follow a direct call from a named top-level function in `app.js`
to its implementation in `lib.js`. Look for provider `TypeScript` in the
[definition](tools.md#opening-a-verified-call-by-position) or verified path.

The updated TypeScript helper also resolves direct calls to top-level
`const` arrows such as `export const fee = () => 7` in TS and checked JS.
Reinstall the helper and restart the server after upgrading. The caller
must be a named top-level function. Mutable bindings and locally shadowed
names do not qualify for this lookup.

A selected JavaScript file with `@ts-nocheck`, disabled checking or compiler
errors prevents verification. Ordinary structural inspection remains available.

<span id="go-and-typescript-in-one-server"></span>

#### Select projects by manifest

From 0.23.0, use `--workspace` and repeat `--approve-manifest` for the
projects you trust. Install each backend outside the checkout. Project tools
can execute build scripts. Keep the exact canonical root grant in the host.

To preview a client configuration from the root manifests (0.24.0 or later),
run one of these commands with Synapse installed in a persistent environment.

```sh
synapse backend list --workspace . --mcp-config codex
synapse backend list go --workspace . --mcp-config claude-code
synapse backend list --workspace . --mcp-config opencode
```

The first and third commands include all supported root manifests. The
second selects only Go. Review the printed entry and merge it into your
host configuration. It pins the current Python executable and workspace.
The command writes no settings and grants no trust. Configure
`SYNAPSE_TRUSTED_WORKSPACE` separately in the host after review.
The preview checks manifest names and paths only. If the selection is
empty, linked or ambiguous, review the project paths before proceeding.

For an API that references a sibling library, keep the repository root
and choose the API as the entry project.

```sh
synapse backend list csharp --workspace .
synapse backend list csharp --workspace . --project Api/Api.csproj --mcp-config codex
```

The C# inventory lists up to 20 choices without loading MSBuild. It skips
linked directories, `.git`, `bin`, `obj` and `node_modules`. A partial list
means the scan reached its limit or could not read a directory. You can
still supply a known relative path with forward slashes. The preview
passes `--approve-manifest Api/Api.csproj` to the server. Restore both
projects before verification. The general inventory still checks root manifests only.

For a mixed-language selection, choose one entry per family. Go accepts `go.mod` or `go.work`,
Rust accepts `Cargo.toml`, TypeScript and JavaScript share `tsconfig.json`
or `jsconfig.json`, and Python uses `pyrightconfig.json`. These files must
be at the root. C# accepts a workspace-relative `.csproj` path.

```sh
root=/absolute/path/to/project
SYNAPSE_TRUSTED_WORKSPACE="$root" synapse serve --workspace "$root" \
  --approve-manifest Cargo.toml --approve-manifest tsconfig.json \
  --approve-manifest pyrightconfig.json
```

For a Go module and a nested C# project, use
`--approve-manifest go.mod --approve-manifest Api/Api.csproj`.
If the root also contains `pyrightconfig.json`, Python stays structural
unless you approve it. A Python path can still be found with
`coverage.scope="indexed-exact-scoped-calls"`. A verified path reports
`verified-backend-calls` and the provider. A path crossing Go and C# is
unavailable.

Unknown names, conflicting selections and malformed paths exit with code 2
before stdio starts. Without matching trust
the server stays structural. Remove all flags to restore automatic selection.
Remove the grant to disable project analysis. Restart after changing settings.

##### TypeScript with Go or Rust in one server

Install the [TypeScript tools](#offline-typescript-and-python-tools) and the
selected backend.

For Rust (0.22.0 or later), use the Cargo workspace root with a current
`Cargo.lock`, rust-analyzer and offline dependencies. Cargo build scripts
can run project code. Only approve builds you trust.

```sh
root=/absolute/path/to/project
SYNAPSE_TRUSTED_WORKSPACE="$root" synapse serve --workspace "$root" \
  --approve-manifest Cargo.toml --approve-manifest tsconfig.json
```

For Go (0.9.2 or later), install the [Go helper](#offline-go-helper).

```sh
root=/absolute/path/to/project
SYNAPSE_TRUSTED_WORKSPACE="$root" synapse serve --workspace "$root" \
  --approve-manifest go.mod --approve-manifest tsconfig.json
```

For a host-managed MCP entry with `command` set to `synapse`, use the
same environment variable and this argument list for Go. Substitute
`Cargo.toml` for `go.mod` for Rust.

```json
["serve", "--workspace", "/absolute/path/to/project",
 "--approve-manifest", "go.mod", "--approve-manifest", "tsconfig.json"]
```

Verify a known direct call in each language with `synapse_inspect` in
`mode="path"`. Look for `coverage.scope` of `verified-backend-calls` and
`coverage.provider` of `rust-analyzer`, `go/packages` or `TypeScript`. TypeScript also
covers TSX and checked JavaScript. A path mixing owners, including a waypoint, is
unavailable. Unclaimed languages stay structural.

- If a manifest or tool is missing at startup, fix it and restart the
  server. Other providers can still verify calls.
- If an active Rust or TypeScript project stops working after an edit,
  restore the invalid manifest or missing `Cargo.lock`. The same server
  can recover. A request immediately after the fix may still report
  `analysis-failed` until the monitor sees the change. Wait for analysis
  to finish before checking the call again.

Test in the configured client. `synapse doctor` starts a separate server
without these arguments. The CLI tests cover
[Go and TypeScript](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/cli/test_serve_stdio.py)
and [Go with C# and Rust with TypeScript and Python](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/cli/test_project_definitions.py).

#### Optional tool directories

Hosts that stage tools outside the checkout can switch installations
independently for each language. Existing setups can keep
the fixed paths. The optional layout is relative to the Synapse data
directory. The examples use `v1`. Each family can use its own slot.

| Active file | Required contents of the selected directory |
| --- | --- |
| `managed/go/active` | `managed/go/v1/synapse-go` built for the host platform (`.exe` on Windows) |
| `managed/rust/active` | `managed/rust/v1/bin/rust-analyzer` and `managed/rust/v1/scip/node_modules` with the SCIP and protobuf packages |
| `managed/csharp/active` | Complete Roslyn output with `RoslynProject.dll` and `BuildHost-netcore/` directly under `managed/csharp/v1/` |
| `managed/typescript/active` | `managed/typescript/v1/typescript/` containing the complete TypeScript package and Synapse's `calls.cjs` |
| `managed/python/active` | Complete Pyright 1.1.414 package with `langserver.index.js`, `index.js`, `package.json` and `dist/` directly under `managed/python/v1/` |

Use the tested rust-analyzer build `1.92.0 (ded5c06c 2025-12-08)`
and TypeScript `6.0.3`. Include the .NET MSBuild host DLL with Roslyn.
Keep the SDKs, Node, server interpreter and package caches stable and
outside these directories. The [installed replay](../research/navigation/NATIVE-0.9-64.md)
covered macOS arm64. Project restore and trust requirements still apply.

1. Prepare and validate the complete directory under host control.
   Keep both the directory and its contents free of symlinks.
2. Atomically replace the family's `active` file with a regular file
   containing exactly `v1` or `v2` without a newline. A new server
   uses that directory. To roll back, select the previous directory.
3. Keep every selected directory intact until its last server exits.
   The Go, C#, TypeScript, Python and Rust installers use a free slot.
   Cleanup of previous versions is manual.

An absent active file selects the fixed layout. A broken selection or
failed startup check leaves structural navigation available. The host
still needs to grant trust to the exact workspace.

#### Recover a backend update

Run `synapse backend list <language>` and check which directory it reports.
A rejected package or failed selection leaves the previous helper selected.
Correct the package or file permissions and retry the install. If both slots
are occupied after an interruption, stop the clients using that helper.
Read `active` and move only the **inactive** directory outside the managed
directory before retrying. If the selection is invalid, restore the last
known working selection first. Keep the indexes and trust settings intact.

Restart the clients and verify a known call in the approved project.
The global CLI and plugin runtime can have different versions. If the
client still reports a shared watcher mismatch, follow the
[plugin recovery steps](#plugin-updates-and-recovery) for every active
workspace using that data directory.

#### Optional Go SDK path

For a portable Go helper built with `-trimpath`, the host can put a
regular file named `goroot` beside `synapse-go` in the selected v1 or
v2 directory. Write the canonical absolute path to the host SDK in
UTF-8, at most 4096 bytes, without quotes or a trailing newline.
Resolve the SDK on the target machine outside the project. Keep the
record, SDK and helper under host control and stable for the session.
The SDK and project must be separate trees. Avoid links in these paths.

On a trusted startup Synapse checks the Go executable, compiler and
runtime source, and compares host OS, architecture and Go version
with the helper. A failed check keeps navigation structural even if
another SDK is on PATH. The server leaves its own environment unchanged.
Fixed helpers and managed directories without the record retain the
previous SDK lookup behavior.

Older servers ignore this file. During a rolling upgrade, pass the
approved `GOROOT` to those server and doctor processes or wait to
activate the portable helper until those servers have been upgraded.
[Check a real call](../research/navigation/NATIVE-0.9-92.md#installed-results)
after staging. Doctor reports what the server advertises.

<span id="offline-go-helper-for-the-development-build"></span>

#### Independent Go modules

For two independent builds in one repository, install the [Go helper](#offline-go-helper)
and select each module from the trusted repository root (0.36.0 or later).

```sh
SYNAPSE_TRUSTED_WORKSPACE="$(pwd -P)" synapse serve --workspace . \
  --approve-manifest alpha/go.mod --approve-manifest beta/go.mod
```

With a `Total` function in each module, use `synapse_orient` with
`path_scope="alpha"` to find the first caller. Its verified calls stay in
`alpha`. A path with an endpoint or waypoint in `beta` returns `unavailable`.
To withdraw approval for `alpha`, restart with only `--approve-manifest beta/go.mod`.
Structural navigation still covers the repository.

Select one or two direct children using forward slashes. Keep this selection
separate from other manifest flags. Each module runs offline on a temporary
copy of its Go sources and manifests, up to 2,048 inputs and 8 MiB per module.
A missing or linked entry, nested module, local `go.work` or `replace` directive
prevents verification for that module. The other can still answer.
For calls between modules that build together, use a shared workspace below.

#### Go workspaces

To follow a direct call between sibling modules, rebuild the
[Go helper](#offline-go-helper) with workspace support. Check that
`synapse-go --info` reports `"Workspace":true`. A sibling `go.work`
does not change automatic selection of an existing root manifest.
From a trusted
root containing `go.work` and no root `go.mod`, run:

```sh
SYNAPSE_TRUSTED_WORKSPACE="$(pwd -P)" synapse serve --workspace . \
  --approve-manifest go.work
```

For example, use `use ./api` and `use ./rates` in the workspace.
Each directory must contain its own `go.mod`. Use `synapse_inspect`
with `mode="definition"` on the caller or `mode="path"` with both handles.
Removing a member invalidates the previous result.

Only direct child modules are supported. Workspace and module
`replace` directives are unsupported. Analysis runs offline on temporary
copies of Go sources and manifests, with a limit of 2,048 inputs and
8 MiB across the root. Keep external dependencies in the local module
cache. Without explicit approval or an updated helper, use structural
navigation.

#### Offline Go helper

With the Go SDK on PATH, install a trusted local executable using its
expected SHA-256 from an approved source. On Windows use the `.exe` file.

```sh
synapse backend install go --helper /absolute/path/to/synapse-go --sha256 "$EXPECTED_SHA256"
synapse backend list go
```

The installer checks the digest before running the helper with `--info`.
It compares the platform and compiler with the local SDK and records its
path. It runs no project build and grants no trust. Restart the client to
use the new selection. Repeating the same install reuses the active slot.
A different build needs a free slot in `managed/go`. Both slots are
preserved when full.

For manual setup, an installation host
can stage an approved `synapse-go` executable for its OS, architecture
and Go version, then write the [SDK record](#optional-go-sdk-path)
on the target machine. The helper's build dependencies are unnecessary
on that machine. The project still needs its own dependencies.

For [calls with explicit type arguments](../research/navigation/NATIVE-0.9-115.md),
update Synapse and the helper together. Restart the MCP server to pick
up the selected helper. An open session keeps its original executable.

For a local build, use `backends/go` from the matching approved Synapse
source distribution outside the project. The [macOS arm64 trial](../research/navigation/NATIVE-0.9-98.md)
used Go 1.26.2 on PATH. Set `MIRROR` to the absolute path of a local
file proxy with the following files from an approved module cache,
relative to `cache/download`.

| Directory | Files |
| --- | --- |
| `golang.org/x/tools/@v/` | `v0.53.0.mod`, `v0.53.0.zip` |
| `golang.org/x/mod/@v/` | `v0.43.0.mod`, `v0.43.0.zip` |
| `golang.org/x/sync/@v/` | `v0.25.0.mod`, `v0.25.0.zip` |

Run from the extracted `backends/go` directory on the target host.
Keep the supplied `go.mod` and `go.sum` intact.

```sh
(
  set -eu
  umask 077
  unset GOROOT
  export GOENV=off GOWORK=off GOTOOLCHAIN=local CGO_ENABLED=0
  export GOPROXY="file://${MIRROR:?}" GOSUMDB=off GONOPROXY=none GOVCS='*:off'
  stage=$(mktemp -d)
  go build -mod=readonly -trimpath -buildvcs=false -ldflags="-s -w" -o "$stage/synapse-go" .
  sdk=$(cd "$(go env GOROOT)" && pwd -P)
  printf %s "$sdk" > "$stage/goroot"
  echo "$stage"
)
```

The command prints a private staging directory. Validate the executable
and SDK before activating an unused [tool directory](#optional-tool-directories).
Leave the current selection intact on failure. Restart the server and
check a call in a trusted fixture. The workspace grant stays separate
from installation.

<span id="offline-roslyn-helper-for-the-development-build"></span>

#### Offline Roslyn helper

The simplest tested setup uses an approved copy of the complete
`RoslynProject` Release directory and a compatible .NET SDK on PATH.
Keep `RoslynProject.dll`, its adjacent files and `BuildHost-netcore/`
together. The prebuilt helper needs no local NuGet feed. Each project
still needs its own explicit restore with the SDK and dependencies it
uses.

Install from the absolute path to the trusted Release directory. The
installer runs `dotnet RoslynProject.dll --info` from a staged copy to
check SDK discovery and protocol compatibility. Use only a build you
trust. Synapse checks the helper and BuildHost runtime files before
switching the active slot.

```sh
synapse backend install csharp --package /absolute/path/to/release
synapse backend list csharp --workspace .
```

Installation leaves the workspace, trust settings and client configuration
unchanged. Restart the client to pick up a new selection. An identical
package reuses the active slot. If both slots are occupied, the installer
stops without deleting either copy. Restore the project separately after
reviewing its build files.

To build locally, start at the root of the matching approved Synapse
source distribution outside the project. Set `FEED` to an absolute
directory containing the [18 tested NuGet archives](../research/navigation/NATIVE-0.9-99.md#offline-package-feed).
The macOS arm64 trial used SDK 11.0.100. Keep the linked
`roslyn/PointFact.cs` and use separate source and output directories.

```sh
(
  set -eu
  umask 077
  test "$(dotnet --version)" = 11.0.100
  work=$(mktemp -d)
  work=$(cd "$work" && pwd -P)
  mkdir -p "$work/src/backends/roslyn" "$work/src/backends/roslyn-project"
  cp backends/roslyn/PointFact.cs "$work/src/backends/roslyn/"
  cp backends/roslyn-project/*.cs backends/roslyn-project/RoslynProject.csproj \
    "$work/src/backends/roslyn-project/"
  export NUGET_PACKAGES="$work/packages" NUGET_HTTP_CACHE_PATH="$work/http"
  export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1
  dotnet build "$work/src/backends/roslyn-project" -c Release \
    --source "${FEED:?}" --artifacts-path "$work/out" -p:UseSharedCompilation=false \
    "-p:PathMap=$work=/_" -warnaserror
  echo "$work/out/bin/RoslynProject/release"
)
```

The last line gives the directory to stage. Check its full inventory
against an approved build and verify a cross-file call in a disposable,
restored fixture before switching the [active directory](#optional-tool-directories).
The version probe can succeed even when the MSBuild host DLL is
missing. Leave the working selection intact on failure. Keep the
grant for the test fixture separate from any project grant.

<span id="offline-rust-tools-for-the-development-build"></span>

<span id="source-only-jvm-projects"></span>

#### Automatic JVM projects

For one self-contained Kotlin project on POSIX, set `JAVA_HOME` to a trusted
full JDK and `KOTLIN_HOME` to the Kotlin distribution. Make them available
to the CLI and your agent. From the project root, after reviewing the code:

```sh
synapse backend install kotlin
synapse trust .
```

For Java, use `synapse backend install java` with the full JDK and the same
trust command. Install once per profile. Run the installer again if upgrading
from a version that did not record the helper digest. Restart connected
servers after installation or a trust change. Use `synapse trust revoke .`
to withdraw approval.

Synapse checks for one language directly in the root or recursively under
`src/`. All matching files there participate, including ignored files.
The set is checked again during analysis. A new file needs no separate
approval. Discovery stops at 20,000 directory entries or 8 MiB of sources.
Linked inputs, mixed languages, recognized build files, test source sets
and external dependencies are outside this mode. This does not evaluate
Gradle or Maven. Use `synapse backend list kotlin --workspace .` or
`synapse backend list java --workspace .` to diagnose the layout.

For a self-contained Java JAR, the same install and trust commands can
select just `src/main/java`. A class under `src/test/java` cannot supply a
production definition. Run `synapse backend install --detect` to preview
the selection. The supported descriptors are deliberately small.

- Gradle accepts `plugins { java }` in `build.gradle.kts` or
  `plugins { id 'java' }` in `build.gradle`. A matching settings file
  may set only `rootProject.name`.
- Maven accepts a standalone 4.0.0 POM with project coordinates and
  `maven.compiler.release` as its only property. The release must match
  the JDK in `JAVA_HOME`. Parent POMs, profiles and custom builds are
  outside this mode.

Automatic selection runs the installed javac helper. It never runs project scripts,
wrappers or build tools. Dependencies, subprojects and Kotlin builds
still require other evidence. If a descriptor introduces such inputs,
automatic verification stops. Structural navigation remains available.

For an explicitly scoped server see [Java](language-support.md#java-cli-setup)
or [Kotlin](../backends/kotlin/README.md#kotlin-definitions). These modes
still require a complete set of inputs for the selected compilation.

<span id="import-a-java-build"></span>

#### Install for a Gradle or Maven project

Use this setup for Java, Kotlin/JVM or mixed main modules with external
dependencies. Set `JAVA_HOME` to a full JDK. For Kotlin, also set
`KOTLIN_HOME` to a matching compiler distribution. Put the installed
Gradle or Maven distribution's `bin` on PATH. The build must work offline
with dependencies and plugins already cached.

After reviewing the project, run these commands from its root on POSIX.
For Kotlin/JVM or mixed Java/Kotlin projects, use `kotlin` once at the build root.
This covers both languages.

```sh
synapse trust .
synapse backend install java --project .
```

The installer builds the helper, captures the project inputs and verifies
a compilation. If both builds exist, choose `--project pom.xml` or
`--project build.gradle` (or `build.gradle.kts`) instead of `--project .`.
Without `--project`, installation only builds the helper.

**The project option executes project code.** Synapse runs Gradle
`compileJava` for Java or `classes` for Kotlin with `--offline --rerun-tasks`, or Maven
`-o compile`. Build scripts and plugins can write files and access the
network even in offline mode. Synapse never invokes project wrappers.
Preview, indexing and navigation never start these builds.

Restart connected servers after setup. Ordinary CLI and MCP navigation
now use the saved source sets and ordered classpaths. Edits to existing
files are picked up after the index refreshes. Repeat the installation
with `--project` after adding or removing files, changing build settings,
dependencies, the JDK or environment. Synapse checks source membership,
common build descriptors and dependency JAR hashes. External inputs to
a build script, parent POM or profile may change undetected.

In a multi-module Kotlin/JVM or mixed build, the running MCP server or
shared CLI watcher keeps one set of compiler outputs in memory. An edit
recompiles the changed module and modules that depend on it. Restarting
the process, changing build inputs or exceeding the cache limit requires
a full replay. No extra command or local build directory is needed.

One saved JVM model is active per workspace. Starting a capture withdraws
the previous model even if the build fails. Structural navigation remains
available. To remove the model without running the build, use
`synapse backend install java --project . --forget` and restart the server.

Tested with JDK 25, Kotlin 2.3.20, Gradle 9.2.1 and Maven 3.9.16.
Use UTF-8 main sources and classpath dependencies. Java supports calls
between modules. With `kotlin`, you can follow direct calls between
top-level Kotlin functions and static Java methods in either direction
across modules. For a mixed module, both compilers must see the same
Java files, ordered dependencies and language level (Java source mode).
A Java call to a Kotlin function uses its compiled facade, such as
`FeesKt.rate(x)`.

Mixed and multi-module Kotlin lookups require a unique source file in the
module and a unique call of that name on the compiler-reported line.
Repeated calls on one line, inlined code and instance dispatch can leave
a gap. Test tasks, Android, JPMS, annotation processors, generated sources,
transformed module JARs and custom compiler plugins are outside this
contract. The source budget is 8 MiB across compilations.

#### Offline Rust tools

Install Node.js, Cargo and rustc on the host. Prepare a trusted local
directory without links using the [tested toolchain](../research/navigation/NATIVE-0.9-101.md).
Include these files and unpacked packages relative to that directory.

- `bin/rust-analyzer` from build `1.92.0 (ded5c06c 2025-12-08)`
- `lib/` with any required sibling libraries, including the matching
  [macOS driver](../research/navigation/NATIVE-0.9-110.md#rust-on-macos)
  `librustc_driver-*.dylib` for the tested arm64 build
- `scip/node_modules/@scip-code/scip/` version 0.10.0
- `scip/node_modules/@bufbuild/protobuf/` version 2.17.0

```console
synapse backend install rust --package /absolute/path/to/rust-tools
synapse backend list rust
```

The installer runs the analyzer, decoder and toolchain checks before
selecting the copy. Existing slots with a top-level analyzer still work.
A timeout on first launch leaves the previous selection intact. Check
the binary and its libraries, then retry. Restart the server and verify
`coverage.provider` is `rust-analyzer` on a known call in a trusted crate.
A structural path alone cannot confirm the analyzer loaded.

Keep the project's Cargo home separate.
In a trusted project, run `cargo metadata --format-version=1 --frozen`
with the server's environment to check the lockfile and cached
dependencies. A missing crate can prevent verification even when
the server advertises support. Restore the dependency outside
Synapse and restart the MCP server. A new server can verify the
unchanged source while an existing session still reports
`unavailable`. Check [standard library dependencies](../research/navigation/NATIVE-0.9-43.md#offline-check)
separately when calls are missing.

<span id="offline-typescript-and-python-tools-for-the-development-build"></span>

#### Offline TypeScript and Python tools

The [offline trial](../research/navigation/NATIVE-0.9-100.md) used one
Node.js 26.13.0 installation on PATH for both tools. Obtain the approved
npm archives separately and verify their digests before extraction.
For TypeScript, use an absolute path to the extracted TypeScript 6.0.3
package containing `package.json` and `lib/`. Keep it outside the project.
The installer **runs the supplied compiler** on a small TSX example.
Only use a trusted package without links.

```console
synapse backend install typescript --package /absolute/path/to/package
synapse backend list typescript
```

The wheel supplies `calls.cjs`. After the compiler check, Synapse reuses
the active [managed slot](#optional-tool-directories) if the package and
helper files are identical. A different build needs a free slot.
The `--package` form works offline. Neither install form runs npm scripts
or grants workspace trust. Restart the server to use a changed selection. If a new build
needs space, stop servers using the inactive slot and move that slot
outside the tool directory before retrying. Keep the active slot intact.

To install the helper and print a client configuration in one step
(0.26.0 or later), use the following command **instead of** the install
command above. Run it from a project with one regular, unlinked root
`tsconfig.json` or `jsconfig.json`. Use a persistent CLI installation.

```sh
synapse backend install typescript --package /absolute/path/to/package --workspace . --mcp-config codex
```

Omit `--package` to use the pinned download with the same configuration preview.

For [checked JavaScript](#checked-javascript), use the same installer.
Keep the managed TypeScript directory under the Synapse data directory
separate from the workspace. Neither directory may contain the other.
The installer checks these paths and the manifest selection before running
the compiler.
Other language families are omitted. On success, stdout contains only the
client configuration. If the helper is already installed, preview the same
entry with `synapse backend list typescript --workspace . --mcp-config codex`
without consuming another slot.

Review the entry before merging it into the client configuration. The
command leaves client settings and trust unchanged. For a trusted project,
[grant the exact root in the host](#verified-paths-in-trusted-projects),
restart the client and [verify a saved call](provider-troubleshooting.md#verify-a-repair-with-a-control).
The installer's TSX example only checks the compiler.

For Python, install Node.js on the host and use a trusted, unpacked Pyright
1.1.414 package. Point to the directory containing `package.json`, both entry
points and the complete `dist/` directory, including bundled stubs.

```console
synapse backend install python --package /absolute/path/to/pyright
synapse backend list python
```

The installer checks the package files and runs `node index.js --version`
before selecting the local copy. It does not install project imports or grant
workspace trust. Restart the server after installation and
[verify a saved call](provider-troubleshooting.md#verify-a-repair-with-a-control)
in an approved project. For external servers such as clangd and SourceKit-LSP,
`synapse backend list` shows the executable found on PATH without starting it.

## Uninstall

Remove global MCP, instruction, and skill artifacts:

```console
synapse uninstall codex --global
```

Use `--keep-config`, `--keep-instructions`, `--keep-skill`, or `--keep-hook` to retain an
artifact, and `--dry-run` to preview the removals without touching any file. The
command removes only the portable managed MCP entry and managed instruction/skill content.
Pinned or unmanaged entries are reported and preserved.

Uninstall does not delete workspace indexes or daemon data. Stop a workspace daemon
separately when it is no longer needed:

```console
synapse watch stop --workspace .
```

## Why the skill does not install MCP

Skills can lazily install ordinary CLI workflows, as Graphify does. MCP tools are discovered
when the agent client starts, so a skill that adds MCP configuration during a request cannot
make those tools appear reliably in the same session. Configure MCP through the CLI or a client plugin before starting the
session. The skill supplies the detailed navigation workflow.

## Advanced commands

- `synapse setup` creates a complete project-scoped integration.
- `synapse mcp install` renders or writes an individual MCP config.
- `synapse index` performs an explicit incremental or forced index operation.
- `synapse grammars install` fills the parser cache.
- `synapse serve` is the client-managed MCP stdio entry point.
- Running `synapse` without arguments shows help and the global install command.
