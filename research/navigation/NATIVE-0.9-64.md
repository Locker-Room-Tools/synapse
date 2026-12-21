# 0.9 cycle 64 · Installed selection for all five families

The installed server now selects Go, Rust, C#, TypeScript and Python
tools independently. With all fixed helpers removed from the test
layout and the four other pointers invalid, each family reproduced
its previous case outcomes. The two default MCP tools, explicit grant
and single-project boundary remain unchanged.

## Selection and failure behavior

The [selector](../../src/synapse/core/watch/project.py) derives the
family from one manifest decision at startup, then reads that family's
active file. Ordinary installations without a pointer still use the
fixed paths. A missing target, linked entry or failed probe keeps
navigation structural. Active servers retain their selected paths.

The [cycle 63 experiment](NATIVE-0.9-63.md) exposed a missing dependency
that Roslyn's `--info` accepted. For managed installations the server
now checks that the .NET MSBuild host DLL exists as a regular file at
its canonical location before invoking Roslyn. Existing project restore
and SDK checks still apply. The [layout](../../docs/installation.md#optional-tool-directories)
uses a native executable for Go and complete output or package
directories for C# and Python. The host still stages and validates
the whole installation. This check covers the observed omission.

## Wheel replay

The offline build used macOS arm64, Python 3.14.4 and the unchanged
development package version. All 117 installed Python modules matched
the worktree. Compared with the cycle 62 archive only the project
selector and wheel RECORD differed. The tested wheel SHA-256 was
`4f11fdcb136cfc7f70272bfd0afe24889439c861b118596e3a1d2d34434db3a5`.

The [Rust and TSX driver](native61.py) and [three-family driver](native63.py)
launched the installed interpreter with `-I -m synapse serve`.
A second pass logged subprocess arguments and working directories
using the [original observer](observe62.py) and the [cycle 63 launcher](host63.py)
in observation-only mode. Both passes used the installed selector.
The same project and edit order yielded matching outcomes in both
passes. Counts below are per pass.

| Live checks | Rust and TSX | Go, C# and Python |
| --- | ---: | ---: |
| Semantic session starts with the expected path | 12/12 | 9/9 |
| Structural starts with current source | 6/6 | 9/9 |
| Fresh generations with current source after edits | 10/10 | 12/12 |

For each new family, one control omitted a required file, one linked
it to a working copy and one withheld the grant. The missing or linked
files were the Go executable, the MSBuild host DLL and Pyright's
`dist/pyright-langserver.js`. Fixed tools remained available. The
observer recorded no corresponding helper launch in those controls.
The Rust and TSX replay covered missing tools, invalid pointers and
untrusted sessions.

Two sessions per new family stayed open across the first edit and
the edit after rollback. A new server per family verified the rollback
selection. Each live server kept its own paths in read-only directories.
Both source inspection and the path response had to show the change.
All sessions exposed just orient and inspect.

## Independent case comparison

The [ordinary fixed layout](native34.py) matched all 158 ordered rows
from cycle 62, including 146 labelled cases, two traversal limits and
ten summaries. Its digest was
`415947eb201a87a987e8323546dcaf3d9ea5b637917286ebfd8c38290f5e8ddf`.

For the isolated comparison, the driver removed the fixed locations
from the disposable host directory after the live checks. It selected
one managed directory and wrote invalid names to the other four active
files before each fresh server. Each comparison checked the ordered
case identity and the path score.

| Family | Outcomes matching cycle 62 | Hits | Misses |
| --- | ---: | ---: | ---: |
| Go | 50/50 | 48 | 2 |
| C# | 16/16 | 14 | 2 |
| Python | 16/16 | 14 | 2 |
| Rust | 48/48 | 46 | 2 |
| TypeScript | 16/16 | 9 | 7 |
| Total | 146/146 | 131 | 15 |

The matching misses remain coverage gaps or negative cases. These
fixtures test installation selection, with no change to call resolution.
They used the same compiler versions in both slots and stable external
SDKs. Windows, concurrent installers, automatic cleanup and changing
an active directory in place remain outside the experiment.

[Cycle 65](NATIVE-0.9-65.md) measured parent and project roots with
multiple manifests under the same selection and trust rules.

## Reproduction

Use the [cycle 63 prerequisites](NATIVE-0.9-63.md#reproduction),
including the cycle 62 control log, and a fresh cycle 64 directory.
Keep Python assertions enabled. Both ordinary replays use the installed
CLI. The traced three-family pass retains the older Rust and TypeScript
fixed-path controls.

```sh
(
  set -eu
  umask 077
  b="$PWD/.ai/cycle64"
  mkdir -p "$b"
  uv build --offline --wheel --out-dir "$b/dist"
  uv venv --offline --python .venv/bin/python "$b/venv"
  py="$b/venv/bin/python"
  uv pip install --offline --python "$py" "$b"/dist/*.whl watchfiles
  export SYNAPSE_DATA_DIR="$b/data" SYNAPSE_NO_IGNORE_BOOTSTRAP=1
  export SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
  export RUSTUP_TOOLCHAIN=stable RUSTUP_AUTO_INSTALL=0 CARGO_NET_OFFLINE=true
  export CARGO_HOME="$PWD/.ai/cycle43/complete" CARGO_TARGET_DIR="$b/full-target"
  export CARGO_BUILD_JOBS=4 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
  export DYLD_LIBRARY_PATH="$(rustc --print sysroot)/lib" NODE_COMPILE_CACHE="$b/node-cache"
  export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1
  export GOTOOLCHAIN=local GOWORK=off
  export DOTNET_NOLOGO=1 MSBUILDDISABLENODEREUSE=1 GOPROXY=off GOSUMDB=off
  helper="$PWD/.ai/cycle46/csharp/out/bin/RoslynProject/release"
  uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m research.navigation.native34 "$PWD/.ai" "$py" "$helper" > "$b/control34.log" 2>&1 || { tail -32 "$b/control34.log"; exit 1; }
  for log in .ai/cycle62/control34.log "$b/control34.log"; do
    grep -E '^case|^limit| batch | bound labelled sites ' "$log" | shasum -a 256
  done
  export CARGO_TARGET_DIR="$b/replay-target"
  for mode in ordinary observed; do
    set -- "$PWD/.ai" "$py"
    if [ "$mode" = observed ]; then set -- "$@" "$PWD/research/navigation/observe62.py"; fi
    uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m research.navigation.native61 "$@" > "$b/$mode.log" 2>&1 || { tail -38 "$b/$mode.log"; exit 1; }
    tail -1 "$b/$mode.log"
  done
  uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m research.navigation.native63 "$PWD/.ai" "$py" "$helper" --installed > "$b/isolated.log" 2>&1 || { tail -32 "$b/isolated.log"; exit 1; }; grep ' parity ' "$b/isolated.log"
  REPLAY_OBSERVE_ONLY=1 uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m research.navigation.native63 "$PWD/.ai" "$py" "$helper" > "$b/traced.log" 2>&1
)
.venv/bin/python -m pytest -q tests research/navigation
.venv/bin/python -m mypy --strict src tests
```

The full run passed 3,278 tests with 20 skips and one AnyIO pytest
deprecation warning. Ruff formatting, lint and strict mypy passed
for production, tests and the two changed research scripts.
