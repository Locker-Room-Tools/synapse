# 0.9 cycle 61 · Independent tool activation

**Activate each family independently.** A rejected TypeScript package
left Rust free to activate. A partial Rust installation left TypeScript
free to activate. All ten checks after edits returned new generations
with the correct source and tool paths. One broken selection left the
other family available to new servers in both directions.

The [launcher](host61.py) overrides the selector in the
[cycle 57 wheel](NATIVE-0.9-57.md#selection-boundary). Production still
uses the fixed layout. There is no new user setting, download, MCP
parameter or change to the workspace grant.

## Selection rule

Two separate projects shared one temporary host data directory. The
[driver](native61.py) split the [cycle 60 inventory](NATIVE-0.9-60.md)
into 372 Rust files (rust-analyzer and SCIP decoder packages) and
141 TypeScript files (compiler package, declarations and calls.cjs).
Each family had its own active file under managed/rust or
managed/typescript. A single offline updater checked file names,
modes and digests before replacing each pointer.

At startup the launcher checked the exact workspace grant and a
single root manifest. It chose the corresponding family once.

| Host state | Observed behavior |
| --- | --- |
| No family pointer | Use the installed fixed selector. Missing tools leave structural navigation available. |
| Approved v1 or v2 directory | Use only that directory with the [cycle 57 probes](host57.py). |
| Invalid active file with working fixed tools present | Keep the affected project structural. A new server for the other project still returns a verified path. |
| No grant with working tools present | Keep structural navigation and the same handles. |

Absence is evaluated at startup. Removing the active file also makes
fixed tools eligible again. Do not delete the pointer between updates.
The [offline tests](test_native61.py) distinguish missing pointers
from malformed names, dangling links, missing targets and failed probes.
They also cover a different workspace grant and mixed manifests.

## Shared host replay

The driver opened 18 stdio sessions. Twelve served backend paths.
Six structural controls covered missing tools, absent grants and
invalid pointers in each family. All exposed exactly orient and inspect.

1. With both fixed installations working, change the staged TypeScript
   package version to 0.0.0. Its inventory check fails. Rust starts
   from managed v1. A fresh TSX server still uses the fixed compiler
   and driver because there has been no TypeScript activation.
2. Repair the TypeScript package. Stage only rust-analyzer for Rust v2,
   leaving out the decoder. Rust stays on v1 and TypeScript activates v1.
3. Complete Rust v2 and prepare TypeScript v2. Activate each separately.
   Keep the two original servers and two new ones running together.
4. Roll back Rust. New servers select Rust v1 and TypeScript v2.
   Roll back TypeScript. A new TSX server selects v1. All four existing
   servers still use the directories they opened with.
5. Give each family an invalid relative pointer in turn. Start both
   projects while the pointer is invalid and restore it between trials.

| Edit to both projects | Rust sessions checked | TSX sessions checked | Fresh paths |
| --- | --- | --- | --- |
| After the two rejected updates | v1 | v1 | 2/2 |
| After both v2 activations | v1, v2 | v1, v2 | 4/4 |
| After both rollbacks | v1, v2 | v1, v2 | 4/4 |

The [shared checks](native60.py) required the same handles, a backend
hop at line 1 for run → choose and line 7 for render → blue, and the
edited expression in both structural source and the path response.
Each edited session had to advance from its own prior generation.
The subprocess audit recorded the analyzer arguments for SCIP and LSP,
the decoder working directory and the TS driver and compiler paths.
All four managed inventories matched their original copies at the end.

## Limits and next step

The two slots held the same approved rust-analyzer 1.92.0 and
TypeScript 6.0.3. The invalid version tested inventory rejection only.
Keep [compiler comparisons](../ROADMAP.md#typescript-version-comparison)
separate. Node, the Rust SDK, shared libraries and offline caches stayed
stable. This replay assumes a trusted host store with one writer and
no changes to active files. It does not resolve the [in-place replacement
risk](NATIVE-0.9-59.md) or test Windows, concurrent installers or cleanup.

[Cycle 62](../NEXT.md#09-cycle-62--installed-family-selection) will
test the read side of the selection rule in a wheel without patching
the selector. Keep staging outside ordinary navigation.

## Reproduction

Use the [cycle 60 prerequisites](NATIVE-0.9-60.md#reproduction) on
macOS arm64 with Python 3.14.4, the installed cycle 57 wheel, trusted
offline caches and Python assertions enabled. Run from the worktree root.

```sh
(
  set -eu
  umask 077
  b="$PWD/.ai/cycle61"
  mkdir -p "$b"
  export SYNAPSE_DATA_DIR="$b/data" SYNAPSE_NO_IGNORE_BOOTSTRAP=1
  export SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
  export RUSTUP_TOOLCHAIN=stable RUSTUP_AUTO_INSTALL=0 CARGO_NET_OFFLINE=true
  export CARGO_HOME="$PWD/.ai/cycle43/complete" CARGO_TARGET_DIR="$b/full-target"
  export CARGO_BUILD_JOBS=4 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
  export DYLD_LIBRARY_PATH="$(rustc --print sysroot)/lib" NODE_COMPILE_CACHE="$b/node-cache"
  uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m research.navigation.native61 "$PWD/.ai"
  uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m research.navigation.native60 "$PWD/.ai"
)
.venv/bin/python -m pytest -q tests/core/watch/test_project.py tests/core/navigation/test_backend_path.py \
  tests/core/watch/test_typescript.py tests/core/semantics tests/core/watch/test_semantic.py \
  research/navigation/test_native34.py research/navigation/test_native40.py \
  research/navigation/test_native41.py research/navigation/test_native57.py research/navigation/test_native60.py research/navigation/test_native61.py
```

The combined cycle 60 replay passed again after sharing the fixtures
and path checks. The focused run passed 200 tests with one AnyIO pytest
deprecation warning. Ruff formatting, lint and strict mypy passed on
all five changed Python files.
