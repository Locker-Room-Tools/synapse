# 0.9 cycle 62 · Installed family selection

**The wheel now selects Rust and TypeScript installations independently.**
An unmodified stdio startup passed the [cycle 61 replay](NATIVE-0.9-61.md).
A separate run with subprocess logging confirmed the paths used after
activation and rollback. The five-family fixed layout matched all 158
control rows from cycle 57.

## Installed behavior

The [selector](../../src/synapse/core/watch/project.py) checks the exact
host grant and chooses one root manifest at startup. Rust and TypeScript
read only their own active file under the host data directory. Go, C#
and Python keep their existing paths. No MCP parameter, tool description,
workspace configuration or database contract changed.

- An absent pointer retains the fixed layout, including while a first
  installation is being staged. Removing it also re-enables that layout.
- Only a regular file containing exactly `v1` or `v2` can select an
  installation. The selector rejects linked paths, overlap between the
  project and the family directory, missing targets and invalid names.
  An invalid selection or a failed probe keeps navigation structural,
  even with working fixed tools present.
- The managed Rust probe checks rust-analyzer 1.92.0
  (ded5c06c 2025-12-08) and uses the selected SCIP decoder. Temporary
  Cargo output goes under the host data directory outside the selected
  installation. The fixed Rust layout retains its existing version probe.
- The managed TypeScript package metadata must identify TypeScript
  6.0.3. The selected driver and compiler still have to pass the
  existing project or discovery handshake. The compiler version
  comparison stays [separate](../ROADMAP.md#typescript-version-comparison).

The [host layout](../../docs/installation.md#optional-tool-directories-for-rust-and-typescript)
is optional. Staging, installation, activation and cleanup stay with the host.
The host must keep a selected installation and its external dependencies
stable until every server using it has exited. The slot names identify
directories. Both copies used the same approved tool versions. Never
reuse a directory while a server still uses it.

## Installed replay

The Python 3.14.4 wheel used the existing development package version.
All 117 packaged Python files matched the worktree. Relative to the
cycle 57 wheel only the project selector and the wheel RECORD differed.
The tested archive had SHA-256
`29b788e24e0db17dc9587c5d5054e842712c343fe862c057585aca4ece7d16a9`.

The [driver](native61.py) first launched the installed interpreter
with `-I -m synapse serve`. The second pass used an [observer](observe62.py)
that attaches a Python audit hook and invokes the installed CLI.
Neither run replaced the selector. The observer checked subprocess
arguments for the Rust analyzer, TS driver and compiler, plus the
working directory for the SCIP decoder. It did not monitor every
library opened by a child.

| Check | Ordinary startup | With observer |
| --- | --- | --- |
| Initial verified paths across fixed and managed sessions | 12/12 | 12/12 |
| Structural controls with missing tools, no grant or invalid pointer | 6/6 | 6/6 |
| Fresh generations with current source after edits | 10/10 | 10/10 |
| Session startup exposed only orient and inspect | 18/18 | 18/18 |

The first rejected update left TypeScript on its fixed installation
as Rust activated. The incomplete Rust update kept its previous
selection as TypeScript activated. Both families then switched to v2
and rolled back separately. All four live servers continued using
their original paths across the final edit. With a malformed pointer
for one family, a new server for the other still returned a verified
path.

A separate ordinary Rust session used the same two-crate fixture with
the v1 directory set to mode 0500. The driver checked that it lacked
write access there. Both the initial path and a fresh path after
changing the expression to `choose() + 42` succeeded.

## Fixed layout and limits

The [five-family control](native34.py) matched 146 case rows
(50 Go, 48 Rust, 16 C#, 16 TypeScript and 16 Python), two traversal
limit rows and ten batch and labelled-site summaries. The ordered
digest remained
`415947eb201a87a987e8323546dcaf3d9ea5b637917286ebfd8c38290f5e8ddf`.
These counts include expected misses. They measure parity with the
previous fixture. Call coverage remains partial.

The replay used macOS arm64, one offline updater and trusted host
files. Windows, concurrent installers, automatic retirement of old
directories and [in-place replacement](NATIVE-0.9-59.md) remain
outside the result. [Cycle 63](../NEXT.md#09-cycle-63--remaining-tool-families)
will check Go, Roslyn and Pyright before extending the layout.

## Reproduction

Use the [cycle 57 prerequisites](NATIVE-0.9-57.md#reproduction),
the prepared offline Roslyn helper and a fresh cycle 62 output directory.
Run from the worktree root with Python assertions enabled.

```sh
(
  set -eu
  umask 077
  b="$PWD/.ai/cycle62"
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
  export DOTNET_NOLOGO=1 MSBUILDDISABLENODEREUSE=1 GOPROXY=off GOSUMDB=off
  helper="$PWD/.ai/cycle46/csharp/out/bin/RoslynProject/release"
  uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m research.navigation.native34 "$PWD/.ai" "$py" "$helper" > "$b/control34.log" 2>&1 || { tail -32 "$b/control34.log"; exit 1; }
  for log in .ai/cycle57/control34.log "$b/control34.log"; do
    grep -E '^case|^limit| batch | bound labelled sites ' "$log" | shasum -a 256
  done
  for mode in ordinary observed; do
    set -- "$PWD/.ai" "$py"
    if [ "$mode" = observed ]; then set -- "$@" "$PWD/research/navigation/observe62.py"; fi
    uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m research.navigation.native61 "$@" > "$b/$mode.log" 2>&1 || { tail -38 "$b/$mode.log"; exit 1; }
    tail -1 "$b/$mode.log"
  done
)
.venv/bin/python -m pytest -q tests research/navigation
.venv/bin/python -m mypy --strict src tests
```

The full run passed 3,271 tests with 20 skips and one AnyIO pytest
deprecation warning. Ruff formatting, lint and strict mypy passed
for the production code, tests and changed research scripts.
