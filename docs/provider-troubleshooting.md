---
title: Troubleshooting verified paths
description: Diagnose a structural-only session, missing tools and unavailable or stale paths in Synapse 0.9.3.
---
# Troubleshooting verified paths

Start with the symptom in your running MCP client. Use two distinct
handles for a known direct call in the same project. Ask
`synapse_inspect` for `mode="path"` with the caller first and the callee
second. Check both `status` and `coverage.scope`. A structural `found`
can include code excluded from the build.

- **`indexed-exact-scoped-calls`** — [check selection](#the-path-is-structural).
- **`verified-backend-calls`** — [diagnose the response](#verification-is-selected).
- **Missing or outdated symbols** — run the index checks below and get
  fresh handles with `synapse_orient` before testing the provider.

## The path is structural

Use the server's executable and launch environment. A desktop client
may have a different PATH, data directory or trust grant from your shell.
From the intended project root, run these POSIX shell checks.

```sh
command -v synapse
synapse --version
pwd -P
printf 'Grant: %s\nData override: %s\n' "${SYNAPSE_TRUSTED_WORKSPACE:-unset}" "${SYNAPSE_DATA_DIR:-unset}"
sh -c 'for file in go.mod Cargo.toml tsconfig.json jsconfig.json pyrightconfig.json ./*.csproj; do
  if [ -f "$file" ]; then ls -ld "$file"; fi
done'
```

1. **Check the grant.** Compare the grant with the physical path exactly.
   If absent or different, keep structural navigation unless you trust
   this project to execute build logic. For an approved project, set the
   grant in the launching host as described in
   [trusted project setup](installation.md#verified-paths-in-trusted-projects).
   A parent grant does not cover a nested module.
2. **Count the manifests.** By default, expect one regular root manifest that is not a symlink.
   With both `go.mod` and `tsconfig.json`, for example, the
   [selector stops before probing tools](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/watch/test_project.py#L299-L306).
   To use both, [approve both manifests](installation.md#go-and-typescript-in-one-server).
   Otherwise, open a narrower, independently buildable root if one exists. Keep a
   genuinely ambiguous root structural. Do not delete build files to
   force selection.
3. **Check the tools.** The wheel does not install analyzers. Compare
   the server's data directory with the [tool layout](installation.md#optional-tool-directories).
   An absent `active` file selects fixed paths. An invalid one
   [blocks fallback](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/watch/project.py).
   For a managed installation, inspect the file with
   `od -An -tx1 "$slot/active"`, where `slot` is the family's directory
   under `managed`. Expect exactly `76 31` or `76 32` (v1 or v2).
   A trailing `0a` invalidates the selection. Restore a complete approved
   slot outside the project before restarting.

### Compare with a fresh server

```sh
synapse doctor --path "$(pwd -P)"
```

Doctor can [repair or build the index](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/cli/doctor.py#L181-L203)
and [launch a fresh server](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/cli/doctor.py#L54-L106) with
the inherited environment. Check `index`, `indexed_files` and `mcp_call`
first. If a grammar is missing, run `synapse grammars install` in the
server environment. Then read [`server_instructions`](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/cli/test_doctor.py#L295-L320).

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
| TypeScript, TSX and JavaScript | Check `node --version` and the staged TypeScript package (6.0.3). Keep the matching `calls.cjs`. For [checked .js files](installation.md#checked-javascript), verify both compiler flags and check for `@ts-nocheck`. Nested configurations and local JSX files prevent selection. |
| Python | Run `node index.js --version` in the Pyright package directory. Expect `pyright 1.1.414`. Match `pythonVersion` in `pyrightconfig.json` to the [server interpreter](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/watch/test_project.py#L695-L742), including the minor version. A shell virtual environment may differ. |

## Verification is selected

Use [the lifecycle guide](provider-lifecycle.md#publication-refresh-and-withdrawal)
to distinguish a refresh from a new selection. Keep source inspection
available while diagnosing a path.

| Symptom | Recovery |
| --- | --- |
| `unavailable`, `coverage.reason = pending` | Read the caller, then retry once. If still pending, report verification as unresolved. A cold request can arrive before [publication](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/mcp/test_backend_path.py). |
| `unavailable` without a reason | Remove the optional waypoint and check each endpoint's language. A [mixed request](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/navigation/test_backend_path.py#L199-L211) spanning covered and uncovered languages cannot use one provider. |
| `unavailable` with `coverage.reason` set to `unsupported-inputs` or `analysis-failed` | Check build diagnostics and captured dependencies. For C#, inspect external imports and linked sources. Correct the inputs before retrying. Restart after replacing tools. [Failure reasons](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/watch/test_semantic.py#L115-L150) describe the analysis, not reachability. |
| `stale` | Discard the result. Let edits and indexing settle, then retry with current handles. The [same generation can recover](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/navigation/test_backend_path.py#L321-L334) once the index matches. |
| `outside-build` | Read `coverage.outside_build` for `start`, `via` or `end`. Check the owning module or compiler file list. Repeating the request against the [same build](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/navigation/test_backend_path.py#L143-L168) cannot include an excluded file. |
| `not-found` | Check `coverage.limits_hit` and `coverage.excluded_sites`. Inspect the use directly. A bounded miss cannot rule out a call. |

Go and compatible C# and TypeScript helpers can report file membership.
Rust and Python leave it unknown. An absent `outside-build` result alone
does not establish membership. See the [path reference](tools.md).

### Verify a repair with a control

In a disposable trusted TypeScript project, use a root `tsconfig.json`
containing `{"files":["main.ts"]}`. Put the following in `main.ts`.

```ts
export function leaf() { return 1 }
export function start() { return leaf() }
```

Put `export function excluded() { return 2 }` in an unimported `other.ts`.
Orient on `start`, `leaf` and `excluded`. Pass their returned handles to
two path requests. Once ready, expect `start → leaf` to return `found`
with `coverage.provider = TypeScript`. In the same generation,
`start → excluded` should return `outside-build` with
`coverage.outside_build = ["end"]` on a membership-aware helper.

The CLI discovers the five families above. For [explicit Java paths](language-support.md#explicit-jvm-monitors),
check the running server's `--workspace`, `--java-executable`, `--java-helper`
and either `--java-source-dir` or repeated `--java-source` arguments.
Restart the server after adding or removing files in the selected directory.
Doctor does not inherit these options.
For [Kotlin paths](../backends/kotlin/README.md#cli-setup), check the exact
workspace grant, `JAVA_HOME`, `KOTLIN_HOME` and all three SHA-256 pins.
Rebuilding the plugin changes its pin. Gradle exports require an embedding host.
