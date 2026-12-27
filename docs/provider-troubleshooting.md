---
title: Troubleshooting verified paths
description: Diagnose a structural-only session, missing tools and unavailable or stale paths in your MCP client.
---
# Troubleshooting verified paths

Test a saved direct call in the **running client**. Use `synapse_orient`
to find the caller and target. Pass their distinct handles in that order to
[`synapse_inspect` in path mode](tools.md#following-a-call-path).

- **Verified call.** Require `status="found"` and
  `coverage.scope="verified-backend-calls"`. Check `coverage.provider` and
  the hop's file and line against the intended call. A longer chain can
  reach the target through a different call.
- **Structural path.** Even `found` with `indexed-exact-scoped-calls` can
  include code excluded from the build. [Check selection](#the-path-is-structural).
- **Incomplete result.** [Check the status and reason](#verification-is-selected).
  To keep reading, inspect just the caller with `focus="source"` and no
  `mode`. If you know the use line, pass `line` instead of `focus`.
  Source alone leaves the target unverified. For missing or outdated symbols,
  [check the index](#compare-with-a-fresh-server) and orient again.

## The path is structural

Check which server the client actually runs before changing settings.

- **Direct CLI or default [OpenCode plugin](installation.md#opencode-plugin).**
  Check `synapse --version` on the client's PATH. Compare its data directory
  and environment with your shell.
- **[Codex and Claude Code plugins](installation.md#codex-and-claude-code-plugins).**
  Check registration in the client. The plugins share a managed runtime
  separate from a CLI on PATH. With [Codex](installation.md#codex-project-selection),
  pass the absolute worktree root as `workspace_path` on both tools.
  If the tools are missing, [check plugin startup](installation.md#plugin-updates-and-recovery)
  before diagnosing verification.

For the five manifest-based backends, run `synapse backend list --workspace .`
from the project root using the server's environment. Add a language as in
`synapse backend list go --workspace .` to narrow the report. Filtering
does not select a project. Follow `Next` when shown and repeat the check
after each fix. The inventory checks files and settings only.

1. **Check the root.** Confirm the intended manifest and any required
   `Cargo.lock`. Automatic selection needs one eligible root manifest.
   Keep build files intact if several projects share the root.
2. **Check trust.** Structural navigation works without a grant. Only if
   you trust the project's build logic, set `SYNAPSE_TRUSTED_WORKSPACE` to
   the exact canonical root in the launching host. A parent grant does
   not cover a nested module. See [trusted project setup](installation.md#verified-paths-in-trusted-projects).
3. **Check the tools.** Resolve missing PATH tools and helper files in the
   reported [data directory](installation.md#optional-tool-directories) before launching.
   An absent `active` file selects fixed paths. An invalid one
   [blocks fallback](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/watch/project.py).
   For a managed installation, inspect the file with
   `od -An -tx1 "$slot/active"`, where `slot` is the family's directory
   under `managed`. Expect exactly `76 31` or `76 32` (v1 or v2).
   A trailing `0a` invalidates the selection. Restore a complete approved
   slot outside the project before restarting.
4. **Select the project.** For multiple manifests, a nested C# project or
   `go.work`, review [explicit manifest selection](installation.md#select-projects-by-manifest).
   A configuration preview grants no trust and changes no client settings.
   Keep one connection per client. Restart the server after setup changes
   and repeat the saved call in that client.

### Compare with a fresh server

```sh
synapse doctor --path "$(pwd -P)"
```

Doctor can build or repair the index. It starts a separate server with
the inherited environment and workspace, without your explicit manifest
or source approvals. It does not test the plugin session. Check `index`,
`indexed_files` and `mcp_call` first. For a missing grammar, run
`synapse grammars install` in the CLI environment or
[reconnect the managed plugin](installation.md#plugin-updates-and-recovery).
Then read `server_instructions`.

| Doctor result | Next check |
| --- | --- |
| Structural navigation only, even with `[ok]` | Check the provider row below. Missing tools, missing trust and ambiguous manifests can all produce this result. |
| Verified call paths advertised, `No path tested.` | Restart the existing MCP server after configuration changes. Repeat the direct call in that client. Doctor only exercised orientation. |
| Fresh server advertises verification but the client still returns a structural path | Compare the client's root and environment. If none of the requested symbols belong to the selected provider, the request stays structural. Check [plugin selection and routing](provider-lifecycle.md#when-verification-starts). |

### Check the selected family

Run helper commands only from an approved external installation. Use
the same toolchain as the server. These checks isolate common failures
before a full build.

| Provider | Check and recovery |
| --- | --- |
| Go | Run `./synapse-go --info` in the helper directory. Expect `synapse-go/1`. With a managed SDK record, compare the helper's OS, architecture and compiler with `go env GOHOSTOS GOHOSTARCH GOVERSION` from that SDK. [A bad SDK record](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/watch/test_project.py#L189-L250) disables selection even if PATH has a working Go. |
| C# | Check `test -s obj/project.assets.json` at the project root and `dotnet RoslynProject.dll --info` in the helper directory. Expect `synapse-roslyn/2`. Restore a single target framework using the project's normal workflow. Check for [Directory.Build.props or Directory.Build.targets above the root](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/watch/test_project.py#L502-L519) if selection still fails. |
| Rust | Check `test -f Cargo.lock`, then run `rust-analyzer --version` using the selected binary. Verify the [SCIP decoder and host tools](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/watch/project.py) and [offline prerequisites](installation.md#offline-rust-tools). A working Cargo build alone cannot confirm the decoder is usable. |
| TypeScript, TSX and JavaScript | Check `node --version` and the staged TypeScript package (6.0.3). Keep the matching `calls.cjs`. For [checked .js files](installation.md#checked-javascript), verify both compiler flags and check for `@ts-nocheck`. The updated helper supports one [referenced composite library](installation.md#verified-paths-in-trusted-projects). Other nested project configs and local JSX files prevent selection. |
| Python | Run `node index.js --version` in the Pyright package directory. Expect `pyright 1.1.414`. Match `pythonVersion` in `pyrightconfig.json` to the [server interpreter](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/watch/test_project.py#L695-L742), including the minor version. A shell virtual environment may differ. |

## Verification is selected

Use [the lifecycle guide](provider-lifecycle.md#publication-refresh-and-withdrawal)
to distinguish a refresh from a new selection. Keep source inspection
available while diagnosing a path.

| Symptom | Recovery |
| --- | --- |
| `unavailable`, `coverage.reason = pending` | Read the caller, then retry once. If still pending, report verification as unresolved. A cold request can arrive before [publication](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/mcp/test_backend_path.py). |
| `unavailable` without a reason | Check that one active provider covers both endpoints and any waypoint. An explicitly approved provider may have failed to start. Check server warnings and retry a direct pair. A [mixed request](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/navigation/test_backend_path.py#L199-L211) spanning covered and uncovered languages cannot use one provider. |
| `unavailable` with `coverage.reason` set to `unsupported-inputs` or `analysis-failed` | Check build diagnostics and captured dependencies. For C#, inspect external imports and linked sources. Correct the inputs before retrying. Restart after replacing tools. [Failure reasons](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/watch/test_semantic.py#L115-L150) describe the analysis, not reachability. |
| `stale` | Discard the result. Let edits and indexing settle, then retry with current handles. The [same generation can recover](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/navigation/test_backend_path.py#L321-L334) once the index matches. |
| `outside-build` | Read `coverage.outside_build` for `start`, `via` or `end`. Check the owning module or compiler file list. Repeating the request against the [same build](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/navigation/test_backend_path.py#L143-L168) cannot include an excluded file. |
| `not-found` | Check `coverage.limits_hit` and `coverage.excluded_sites`. Inspect the use directly. A bounded miss cannot rule out a call. |

Go and compatible C# and TypeScript helpers can report file membership.
Rust and Python leave it unknown. An absent `outside-build` result alone
does not establish membership. See the [path reference](tools.md#following-a-call-path).

If you know the call site but lack a target handle, try a
[saved definition](tools.md#opening-a-verified-call-by-position) when advertised.
For `definition_rejected="no-evidence"`, check the saved caller and the
one-based UTF-8 byte column of the invoked name. A rejection leaves the
target unresolved. A declaration alone cannot verify a call path.

### Verify a repair with a control

With [TypeScript tools](installation.md#offline-typescript-and-python-tools)
installed, use a disposable trusted project with a root `tsconfig.json`
containing `{"files":["main.ts"]}`. Put the following in `main.ts`.

```ts
export function leaf() { return 1 }
export function start() { return leaf() }
```

Put `export function excluded() { return 2 }` in an unimported `other.ts`.
Restart the server for this root and orient on `start`, `leaf` and `excluded`.
Pass their handles to two path requests. Once ready, expect
`start → leaf` to return `found`
with `coverage.scope = verified-backend-calls` and `coverage.provider = TypeScript`.
In the same generation, `start → excluded` should return `outside-build` with
`coverage.outside_build = ["end"]` on a membership-aware helper.

### Check explicit JVM setup

For [Java paths](language-support.md#java-cli-setup), check the exact workspace
grant, `--workspace` and either `--java-source-dir` or repeated `--java-source`
arguments. Check `JAVA_HOME` and the installed Java helper, or the overrides
`--java-executable` and `--java-helper` if supplied.
Restart the server after adding or removing files in the selected directory.
Doctor does not inherit these options.

For [Kotlin paths](../backends/kotlin/README.md#cli-setup), check the exact
workspace grant, `JAVA_HOME`, `KOTLIN_HOME` and all three SHA-256 pins.
Rebuilding the plugin changes its pin. Gradle exports require an embedding host.
