---
title: Semantic provider lifecycle
description: Diagnose project selection, background verification, stale paths and shutdown in Synapse 0.9.3.
---
# Semantic provider lifecycle

A working `synapse_orient` confirms neither project selection nor readiness
of a verified path. In Synapse 0.9.3, check `coverage.scope` on
`synapse_inspect(mode="path", symbols=[start, end])` using two handles
from the project. An optional middle handle also affects provider selection.

## When verification starts

The host grants permission to run local project tools by setting
`SYNAPSE_TRUSTED_WORKSPACE` to one canonical absolute project root.
The grant does not authorize another workspace root, including a subdirectory or sibling worktree.
Keep it outside the checkout. See [trusted project setup](installation.md#verified-paths-in-trusted-projects)
for the required tools and supported configurations.

By default, the [selector](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/watch/project.py)
requires exactly one recognized file at the root, with no symlink for that
file. It accepts `go.mod`, `Cargo.toml`, one `.csproj`, `tsconfig.json`, `jsconfig.json` or
`pyrightconfig.json`. A grant alone cannot activate a project with two of
these files. The [host checks](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/watch/project.py)
also require an eligible project and compatible external tools. A broken
managed tool selection [blocks fallback to fixed tools](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/watch/test_project.py#L313-L352).

For C#, a host can explicitly select one entry project inside the granted
root with `--workspace DIR --approve-manifest Api/Api.csproj`. This keeps
the same workspace root and activates only the C# provider. A missing
entry leaves verified C# paths unavailable.

Alternatively, hosts can [approve TypeScript with Go or Rust](installation.md#typescript-with-go-or-rust-in-one-server).
Each monitor starts independently. A failed provider leaves its own
paths unavailable, even when the other provider is ready.

| Server launch | When selection happens |
| --- | --- |
| [Configured or auto-detected workspace](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/mcp/server.py) | Once at startup. The selected monitor starts before the stdio loop. A path request for another root cannot switch it. |
| [Plugin launched without a workspace](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/mcp/workspace.py) | The server captures the grant at startup. The first indexed [orientation](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/mcp/tools.py) or [path request](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/mcp/tools.py) for that root tries selection once. An early cold preview or ordinary source read skips it. |

If selection fails, paths stay structural for that session. Restart the
server after fixing the grant, manifest or tool installation. The
[plugin lifetime tests](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/mcp/test_backend_path.py)
cover both entry points, concurrent requests and a failed first selection.

## What a path request sees

The [request router](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/navigation/call_path.py)
checks the languages of all resolved endpoints, including `via`.

- **None covered** or no provider for this root gives
  `indexed-exact-scoped-calls`. A structural hit can cross a file excluded
  from the build.
- **Some covered** gives `unavailable` without a reason. For example, a
  TypeScript provider cannot combine a TypeScript start and a Python
  waypoint into one verified search. Retrying the same mixed request
  will not help. [Routing tests](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/navigation/test_backend_path.py#L171-L211)
  cover the middle handle as well as both ends.
- **All covered** selects `verified-backend-calls`. This scope also appears
  while verification is pending. A search using a published batch reports
  `provider`, `version`, `generation` and `excluded_sites` inside
  `coverage`. No structural hop fills a gap in that batch.

| Verified response | What to do |
| --- | --- |
| `unavailable` with `coverage.reason = pending` | Read source while the monitor works, then retry. The request does not wait for the analyzer. |
| `unavailable` with `unsupported-inputs` or `analysis-failed` | Check the selected configuration, captured inputs and tools. Repeated reads do not resubmit a failed analysis. |
| `stale` | Discard the result. Retry after inputs settle and the structural index catches up. |
| `outside-build` | Check `coverage.outside_build` for the excluded roles. Change the build or select the owning project. Only providers reporting file membership can establish this status. |
| `found` | Read the ordered hops from this generation. A verified hop carries `res="backend"`. |
| `not-found` | Check `coverage.limits_hit` and `coverage.excluded_sites`. A bounded miss leaves reachability open. |

See the [MCP lifetime test](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/mcp/test_backend_path.py)
and [membership and traversal tests](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/navigation/test_backend_path.py#L109-L169).
For selector errors and source options, see the [tool reference](tools.md).

## Publication, refresh and withdrawal

The [monitor](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/watch/semantic.py)
runs one analysis at a time. It captures the root identity, build and file
contents, then schedules work in the background. Before publishing, it
rechecks the inputs and verifies that the job still owns the requested
generation. It publishes the facts, call candidates and optional build
membership together. A completed batch can contain zero usable calls.

The monitor rechecks inputs even [without file events](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/watch/test_semantic.py#L52-L76).
Reads also [validate the published generation](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/watch/semantic.py).
A changed build or dependency withdraws the old batch and signals
cancellation. A late job cannot restore it, even after an
[edit and revert](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/watch/test_semantic.py#L78-L114).

For example, edit a dependency after a successful path request.

1. If the next read detects the edit before acquiring a batch, it can
   return `unavailable` until a new generation publishes.
2. If the generation changes during traversal, the [final check](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/navigation/call_path.py)
   returns `stale` and [drops nodes, hops and source](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/mcp/test_backend_path.py).
3. If publication beats structural refresh, the [same generation](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/navigation/test_backend_path.py#L321-L334)
   can first return `stale` and later `found` once the indexed bytes match.

A failed input capture withdraws the generation and the monitor keeps
checking. A [producer failure](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/watch/test_semantic.py#L115-L150)
leaves the failed generation requested until inputs change or the monitor
is invalidated. Restart if you replace the project directory or need a
fresh selection. Ordinary source inspection remains structural throughout.

## Shutdown and release boundary

On normal server exit the [watch context](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/watch/semantic.py)
signals stop, withdraws the generation and joins the monitor. Cancellation
is [cooperative](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/watch/test_semantic.py#L191-L206),
so a running producer can delay shutdown. To revoke trust, remove the
host grant and restart the server.

The [language matrix](language-support.md) lists the five CLI provider
families. See [provider onboarding](provider-onboarding.md) for admission checks.
