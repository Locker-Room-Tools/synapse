# 0.9 cycle 31 · Trusted TypeScript projects

The installed stdio server found a two-hop call across files in
`@jridgewell/sourcemap-codec` 1.6.0 with an empty index. On the
[cycle 30 fixture](NATIVE-0.9-30.md) it tracked 12 generations,
including a newly preferred file. No tool parameter or client setting
selects a language backend.

## Scope

The [selector](../../src/synapse/core/watch/project.py) requires an
exact host grant, one root tsconfig.json, an external Node executable
and a host-owned copy of the [helper](../../backends/typescript/calls.cjs)
with TypeScript 6.0.3. See [installation](../../docs/installation.md#trusted-projects-in-the-09-development-build).
Tools must remain stable throughout the session.

The monitor captures local .ts and .json candidates, including .d.ts,
base configurations and package manifests. It skips .git. This trial
limits a capture to 2,048 files and 8 MiB total because each request
rechecks inputs and the worker sends the whole capture. These initial
limits have no performance calibration. Linked inputs, node_modules,
nested tsconfigs, jsconfig, JS, TSX, MTS and CTS are outside this scope.

The two-second startup probe parses configuration and checks module
resolution inside the captured tree. It returns a protocol identifier
only on success. The worker repeats those checks before collecting
calls. TypeScript reads its own standard libraries from the external
installation. Other compiler inputs come from memory. The helper uses
the pinned compiler's internal directory matching, config file specs
and resolved-module iteration. Recheck those APIs on upgrades.
There is no emit, plugin execution, project script or package fetch.

The installed replay kept the ordinary handshake with a missing helper,
parent grant, external base config, outside include, ambient types, JS
or external triple-slash references. An initial probe missed both
reference directives because module resolution alone did not expose
them. The helper now checks the compiler's type and path reference
lists. Separate checks rejected out-of-root paths, missing packages,
external imports, absolute files outside the capture, type roots and
project references. During an active session a failed load withdraws
verified paths until the project recovers.

## Evidence

The [replay](native31.py) copies the five unmodified TypeScript source
files from the published codec package. It supplies a strict local
Preserve configuration and a declaration for the host Buffer fallback.
A separate `tsc --noEmit` run checks that compilation. This is a source
project reconstructed from the package, without its upstream build or
dependency tree.

The verified path follows `encodeOriginalScopes` to
`_encodeOriginalScopes` at src/scopes.ts line 92 and then to
`encodeInteger` at line 111. The target is in src/vlq.ts at line 35.
The client obtains the three handles through orient and requests just
the endpoints through inspect with source. Both hops carry backend
provenance and the response identifies the generation.

On the synthetic project each generation had to reach the selected
implementation through `bridge` and reject the other implementation,
both ambiguous methods and the nested callback target. The two
sessions exposed identical schemas for the two tools. The trusted
handshake added the existing 26-token coverage note with o200k_base.

| Change | Generations | Expected target |
| --- | ---: | --- |
| Initial and caller edit | 1–2 | blue, blue |
| Re-export and inherited condition | 3–4 | green, blue |
| Package import redirect and revert | 5–6 | green, blue |
| Broken config repaired and unsupported TSX removed | 7–8 | green, green |
| Re-export reset and module suffix preference enabled | 9–10 | blue, blue |
| Preferred barrel added and deleted | 11–12 | green, blue |

Two observations from the final replay code measured the same edit
from save to the first visible source and to the first verified path.

| Run | Source ms | Verified path ms |
| --- | ---: | ---: |
| Alongside other checks | 135.6 | 1,560.1 |
| Separate replay | 159.5 | 2,307.9 |

These are single observations with polling. Both source reads fell
within the 100–300 ms structural target. Semantic refresh still took
seconds. Neither run establishes a latency distribution.

A test wrapper let the real startup probe run and stalled the worker.
Editing the barrel cancelled the first process group. Closing stdio
cancelled the second. An independent structural client returned its
original path response throughout. A fresh trusted client selected
green. The explicit compiler replay still matched emitted JavaScript
and discarded a late result.

## Reproduction

Use a POSIX host, the worktree development environment with events and
the TypeScript grammar, Node (tested with 26.13.0), and a separate
wheel installation with watchfiles. Set MODULES to an external
node_modules directory containing TypeScript 6.0.3 and
@jridgewell/sourcemap-codec 1.6.0. The installed server runs with
isolated Python and temporary data. The harness uses tiktoken 0.14.0.

```sh
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native31 \
  "$WHEEL_PYTHON" "$(command -v node)" "$MODULES"
.venv/bin/python -m pytest -q tests/core/watch/test_project.py tests/core/semantics/test_typescript.py
```

The same wheel passed the installed [Go](NATIVE-0.9-26.md),
[Rust](NATIVE-0.9-27.md) and [C#](NATIVE-0.9-29.md) controls. Ruff and
strict mypy passed. The full tests and research/navigation run passed
3,174 tests with 20 skips and one AnyIO pytest deprecation warning.

## Decision

Keep the bounded experiment. Real-world package trees, monorepos,
case-insensitive resolution, TSX and instance dispatch need separate
validation. Start [Python call checks](../NEXT.md#09-cycle-32--python-call-evidence)
with Pyright before adding another language to automatic selection.
