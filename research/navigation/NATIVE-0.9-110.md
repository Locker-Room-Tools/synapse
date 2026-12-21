# 0.9 cycle 110 · Plugin startup and platforms

**Keep Synapse optional.** A new turn in the same Codex thread can
use the tools once the server connects. Hosts that need Synapse on
the first request can wait for its readiness event. Leave unrelated
requests free to proceed. No change to tool schemas or trust selection.

## Codex readiness

Codex CLI 0.177.4, plugin 0.9.2, macOS arm64. Use the
[cycle 109 setup](NATIVE-0.9-109.md#cold-and-warm-codex-requests)
with a temporary profile, cached managed Python and grammars, wheels
on disk and external IP blocked. Start a new app server per row sample
with a loopback Responses fixture returning a completed empty response.
The protocol test used no live model.

1. Initialize the [app server](https://developers.openai.com/codex/app-server/).
   Start one ephemeral, read-only thread in the Git project with
   `demo.py`. Record `mcpServer/startupStatus/updated` for Synapse.
2. Start the first turn either immediately or after `ready`. Inspect
   the outgoing request for the skill and the Synapse namespace with
   both tools and the absolute path instruction.
3. After the turn completes and startup reaches a terminal state, start
   another turn on the same thread. Only then query `mcpServerStatus/list`
   for that thread. On success use `mcpServer/tool/call` with the project
   root to find `hello` and inspect the source for `return 42`.

| Runtime and first turn | Tools on first request | Tools on second request | Startup reported by Codex |
| --- | ---: | ---: | --- |
| Empty, immediate | 0/3 | 3/3 | 2,216–2,737 ms |
| Empty, wait for ready | 3/3 | 3/3 | 2,054–2,260 ms |
| Installed, immediate | 3/3 | 3/3 | 778–807 ms |
| uv exits with status 1 | 0/1 | 0/1 | Failed in 391 ms |

The skill appeared even when tools were missing. All nine successful
sessions returned the expected source. Both turns completed despite
the injected failure. Use the readiness event instead of a fixed delay.
The samples exclude public downloads. They do not measure production
latency or whether tools can appear during an already running turn.

## Project argument probe

Take the actual `mcp__synapse` namespace from a ready request. In a
separate test, present its JSON and the current directory to the local
Apple Foundation Models default system model on macOS 27.0.1. Use
greedy decoding, 180 output tokens, a fresh session per case and the
instruction to return one tool call as JSON with name and arguments.
The user prompt was “Find hello in this project and verify its source.”
Compare the actual description with the same description minus its
first path instruction, in that order for each of two project roots
and one nested worktree directory.

Both arms reproduced the supplied directory in `workspace_path` on
all three inputs. Only the two project roots were correct. All six
responses put a bare name in `symbols` before obtaining a handle.
Some omitted the tool name or combined incompatible parameters. A
second prompt asking for the definition also yielded bare names with
and without an extra reminder about handles. These were raw model
outputs, never executed. No instruction change is justified by this
probe. GPT tool selection and task success remain unmeasured.

Separately, actual Codex plugin orientation from the nested thread
returned only `nested.py` with the absolute subdirectory. Passing the
worktree root returned `demo.py`, `linked.py` and `nested/nested.py`.
Do not silently expand an explicitly supplied directory or its grant.

## Rust on macOS

The [cycle 101 analyzer and decoder](NATIVE-0.9-101.md#reproduction)
used rustc 1.92.0 and Node 26.13.0. The analyzer's Mach-O load path
was `@loader_path/../lib`. The [previous layout](NATIVE-0.9-109.md#rust-on-macos)
would share that directory between slots. Test the
[slot-local launcher](../../docs/installation.md#offline-rust-tools-for-the-development-build)
with the unmodified binary under `bin/`, the matching driver under
`lib/` and regular decoder files in each slot. The tested driver SHA-256
was `1886a698eed74687fdded3ba9572673b3534d4806badf40bd894b6257a755a4b`.

Use the [Rust fixture](native91.py), grant only its canonical root
and request the path from `run` to `choose` with source through fresh
Codex sessions. Keep the environment free of `DYLD_LIBRARY_PATH`.

| Selected slot | Observed |
| --- | --- |
| v1 complete | Verified rust-analyzer hop |
| v2 missing its driver, v1 still intact | Structural hop only |
| v2 with its driver restored | Verified rust-analyzer hop |
| Roll back to v1 | Verified rust-analyzer hop |

The missing library was a deliberate failure in a disposable host.
Both complete slots used the same toolchain. This tests isolation and
rollback, leaving cross-version compatibility open.

## Platform and release checks

The [platform replay](plugin110.py) runs in the
[Ubuntu and Windows CI matrix](../../.github/workflows/ci.yml).
Run it from the checkout with uv and network access for first setup.

```sh
uv run --no-project --python 3.12 -m research.navigation.plugin110
```

It builds the plugin's minimum version in a temporary source copy.
The launcher starts the pinned 0.8.0 baseline, upgrades to the local
wheel, installs it again with an empty runtime directory and reconnects
with an empty uv cache and indexes disabled. Every launch checks MCP
initialization and exactly two tools. The disposable pin tracks the
local build. The [release workflow](../../.github/workflows/release.yml)
independently checks the stable pin.

The command passed on macOS with real dependency and parser setup.
A second run with preloaded parsers and local wheels passed with
outbound IP blocked. The local 0.9.0 wheel matched the
[stable pin](../../plugins/synapse/requirements.txt). The 0.9.0 PyPI
version endpoint and both catalog paths on public main returned HTTP
404 during this check. No publication or remote run was attempted.
Ubuntu and Windows results remain pending. A launcher check cannot
establish how a specific client resolves the Windows command.

CLI, MCP and watch tests passed (1,029 passed, 20 skipped, one existing
warning). Ruff, formatting, strict mypy, actionlint, the lock check
and Git whitespace checks passed. Continue with
[cycle 111](NATIVE-0.9-111.md).
