# 0.9 cycle 97 · Five families before release

**The current wheel reproduced all 146 ordered outcomes from
[cycle 74](NATIVE-0.9-74.md).** Verification retained all 75 structural
hits and added 56. The next release risk is getting the optional
tools onto a clean host. An offline build of the Go helper from
the source archive failed when the Go module cache was empty.

## Fixed and managed tools

| Prepared project | Structural pairs | Verified pairs | Bound sites | Extra pairs |
| --- | ---: | ---: | ---: | ---: |
| Go · uuid | 44/48 | 48/48 | 51/51 | 4 |
| Rust · matchit | 4/46 | 46/46 | 82/82 | 42 |
| C# · Serilog | 11/14 | 14/14 | 23/23 | 3 |
| TypeScript · sourcemap-codec | 2/14 | 9/14 | 40/46 | 7 |
| Python · idna | 14/14 | 14/14 | 19/19 | 0 |
| **Total** | **75/136** | **131/136** | **215/221** | **56** |

The [fixed driver](native34.py) checked direct paths against the
[ordered labels](coverage34.tsv), including the caller file and line.
Verified hits also required the labelled byte column. The separate
site check matched both endpoint IDs against the adapter batch.
The five TypeScript misses cover six member sites. The [runtime
counterexample](NATIVE-0.9-37.md) still warrants withholding them.

Neither mode returned a path on the ten negative controls. Two
verified searches reached the depth limit, Rust
`normalize_params → denormalize_params` and C# `RenderMessage → Render`.
Both are inconclusive. The sample uses known endpoints and heavily
weights Go and Rust. It does not measure free-start retrieval.

Both fixed runs matched the earlier 158 rows byte for byte, including
146 case rows, two depth reports and ten batch and site summaries.
SHA-256 was `415947eb201a87a987e8323546dcaf3d9ea5b637917286ebfd8c38290f5e8ddf`.
The [managed driver](native63.py) compared each verified score and
case identity using the cycle 64 control, which matched the same
158 rows. Both the installed and observed runs matched all five
families with the other four active pointers invalidated. Site counts
come from the fixed runs. Retry counts varied and were excluded.

## Fallback and recovery

The [Rust and TSX](native61.py) and [Go, C# and Python](native63.py)
session checks matched cycle 74 after removing generation IDs and
sorting concurrent session reports. In each pass 21 verified sessions
started with the expected path, 15 structural controls retained source
and 22 post-edit checks returned fresh generations. Tests included activation,
rollback and missing grants. All six [unsupported layouts](NATIVE-0.9-55.md#installed-setup)
started structural.

The [blocked worker replay](native74.py) paused one background launch
per family after a save. All ten path reads during the pauses returned
`unavailable`. Edited source remained visible, handles stayed stable
and all five paths recovered with new generations. These are ordering
checks. Concurrent jobs and polling make elapsed times unsuitable for
a latency comparison.

Two controls stayed outside the 146 cases.

- The [Go SDK replay](NATIVE-0.9-92.md) passed 12 launch pairs.
  Nine trusted launches verified edits, two invalid records stayed
  structural and the old server without GOROOT reproduced the gap.
  All 12 untrusted sessions stayed structural.
- The [linked C# replay](NATIVE-0.9-95.md) again built both layouts.
  The external document blocked verification of a local call. Switching
  to the sibling in a live session withdrew previous answers. Restoring
  local inclusion verified both calls and classified the excluded caller
  as outside-build. The grant remained scoped to the project.

## Clean installation

The release-style source distribution contained all ten backend source
and project files. Its wheel matched the direct wheel build. The wheel
alone supplies no optional analyzer. The [isolated host](host91.sh)
used the packaged wheel, local dependency wheels and a fresh home with
checkout reads and outbound IP blocked. Go and Roslyn were built from
the extracted source distribution. The TypeScript driver also came
from that archive. The builder still used prepared SDKs, module and
NuGet caches and the [cycle 91 tool inputs](NATIVE-0.9-91.md#inputs-and-host).

The first packaging trial placed the extracted sources under the
MSBuild artifacts path. The evaluated Compile list contained only
the linked PointFact.cs. Compilation failed with CS5001 and the
empty output left the trusted C# server structural. Using sibling
source and output directories restored CallFact.cs and Program.cs.
A fresh build and the complete 21-session replay then passed.

- With an empty grammar cache, offline setup exited 2 before creating
  the Codex config. With the full cache it registered the ordinary server.
- Ten launches without helpers and five with helpers but no grant
  returned structural evidence. All 21 sessions exposed the two tools.
- With tools and trust, all five families verified the fixture call
  given their host prerequisites. The trimmed Go binary also reproduced
  six unavailable samples without a record or GOROOT. Supplying the
  host SDK restored the path. Doctor reported the capability in both cases.

## Release decision

Keep structural setup as the default. Keep verified paths experimental
on explicitly trusted, prepared hosts. The following limits matter
when deciding what the release can promise.

| Family | Remaining risk |
| --- | --- |
| Go | Building the helper offline requires modules in addition to the SDK. A portable binary needs the [host SDK selection](NATIVE-0.9-92.md). |
| Rust | Match rust-analyzer, rust-src, the offline registry and decoder. [SCIP can omit compiled files](NATIVE-0.9-70.md), so absence cannot establish exclusion. |
| C# | One restored target and a complete MSBuild host are required. [Parent settings](NATIVE-0.9-75.md) and external documents can prevent verification. Evaluation can write under obj. |
| TS/TSX | Keep the tested compiler pin and [project limits](NATIVE-0.9-55.md#installed-setup). Member dispatch and linked package layouts limit coverage. |
| Python | Keep the server environment stable. [Import checks](NATIVE-0.9-49.md) and [reassignment checks](NATIVE-0.9-73.md) withhold uncertain paths. Host package changes still require a restart. |

With empty module and build caches and GOPROXY disabled, the same
Go build stopped at the two [x/tools imports](../../backends/go/main.go)
from [v0.53.0](../../backends/go/go.mod). No helper was produced.
[Cycle 98](NATIVE-0.9-98.md)
tested the smallest host-supplied input set for that installation.
The other languages retain their existing scope. This run establishes
neither cross-platform delivery nor the provenance of external binaries.

## Reproduction

macOS 27.0.1 arm64, Python 3.14.4, uv 0.11.6, Go 1.26.2, Rust,
Cargo and rust-analyzer 1.92.0, SCIP 0.10.0, protobuf 2.17.0, .NET
SDK 11.0.100, Roslyn 5.9.0, Node 26.13.0, TypeScript 6.0.3 and
Pyright 1.1.414. All 117 installed Python modules matched the wheel
and worktree. Development version 0.8.0, wheel SHA-256
`26597f4ec9682e7943e67d9ae34b38172c54d6962a68c81c8737d950e97a4613`.
The full `tests` and `research/navigation` suite passed 3,366 tests
with 20 skips and one AnyIO pytest deprecation warning.

Use the [cycle 74 caches](NATIVE-0.9-74.md#reproduction), its retained
logs and fixed.rows, and the trusted local fixtures. These commands
run project code. They leave temporary directories for inspection.
Independent drivers can run separately with distinct Cargo targets.

```sh
(
set -eu
umask 077
b=$(mktemp -d "$PWD/.ai/cycle97.XXXXXX")
echo "$b"
py="$b/venv/bin/python"
export SYNAPSE_DATA_DIR="$b/data" SYNAPSE_NO_IGNORE_BOOTSTRAP=1
export SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
export NODE_COMPILE_CACHE="$b/node-cache"
export RUSTUP_TOOLCHAIN=stable RUSTUP_AUTO_INSTALL=0 CARGO_NET_OFFLINE=true
export CARGO_HOME="$PWD/.ai/cycle43/complete" CARGO_TARGET_DIR="$b/full-target"
export CARGO_BUILD_JOBS=4 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
export DYLD_LIBRARY_PATH="$(rustc --print sysroot)/lib"
export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1
export DOTNET_NOLOGO=1 MSBUILDDISABLENODEREUSE=1 GOTOOLCHAIN=local GOWORK=off GOPROXY=off GOSUMDB=off
helper="$b/csharp/out/bin/RoslynProject/release"
replay_cycle() {
  module="research.navigation.native$1"
  shift
  uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m "$module" "$@"
}
cache="$b/cache"

uv build --offline --wheel --out-dir "$b/dist"
uv venv --offline --python .venv/bin/python "$b/venv"
uv pip install --offline --python "$py" "$b"/dist/*.whl watchfiles > "$b/install.log" 2>&1
mkdir -p "$b/csharp/offline"
dotnet build backends/roslyn-project -c Release --artifacts-path "$b/csharp/out" --source "$b/csharp/offline" -warnaserror
mkdir -p "$cache/cycle33/go"
for n in 05 09 21 31 32; do ln -s "$PWD/.ai/cycle$n" "$cache/cycle$n"; done
ln -s "$PWD/.ai/cycle33/real" "$cache/cycle33/real"
ln -s "$b/venv" "$cache/cycle33/venv"
ln -s "$PWD/.ai/cycle64" "$cache/cycle62"
(cd backends/go && go build -mod=readonly -o "$cache/cycle33/go/go-evidence" .)
uv build --offline --out-dir "$b/package"
cmp "$b"/dist/*.whl "$b"/package/*.whl
shasum -a 256 "$b"/dist/*.whl research/navigation/coverage34.tsv
uv pip check --offline --python "$py"
for pass in fixed repeat; do
  export CARGO_TARGET_DIR="$b/$pass-target"
  replay_cycle 34 "$cache" "$py" "$helper" > "$b/$pass.log" 2>&1
done
export CARGO_TARGET_DIR="$b/managed-target"
replay_cycle 63 "$cache" "$py" "$helper" --installed > "$b/managed.log" 2>&1
export CARGO_TARGET_DIR="$b/live-target"
replay_cycle 61 "$cache" "$py" > "$b/live.log" 2>&1
export CARGO_TARGET_DIR="$b/observed-target"
replay_cycle 61 "$cache" "$py" "$PWD/research/navigation/observe62.py" > "$b/observed.log" 2>&1
export CARGO_TARGET_DIR="$b/traced-target"
REPLAY_OBSERVE_ONLY=1 replay_cycle 63 "$cache" "$py" "$helper" > "$b/traced.log" 2>&1
export CARGO_TARGET_DIR="$b/gate-target"
replay_cycle 74 "$b" > "$b/gate.log" 2>&1
for pass in fixed repeat; do
  grep -E '^case|^limit| batch | bound labelled sites ' "$b/$pass.log" > "$b/$pass.rows"
  cmp .ai/cycle74/fixed.rows "$b/$pass.rows"
  test "$(grep -c '^structural ' "$b/$pass.log")" = 6
done
grep -E '^case|^limit| batch | bound labelled sites ' "$cache/cycle62/control34.log" > "$b/control.rows"
cmp "$b/control.rows" "$b/fixed.rows"
shasum -a 256 "$b/fixed.rows"
for pass in managed traced; do
  grep ' parity ' "$b/$pass.log" > "$b/$pass.parity"
  grep '^limit ' "$b/$pass.log" | sort > "$b/$pass.limits"
  grep '^limit ' "$b/fixed.rows" | sort | cmp - "$b/$pass.limits"
  grep ' parity ' .ai/cycle74/managed.log | cmp - "$b/$pass.parity"
done
test "$(grep -c '^withheld unavailable$' "$b/gate.log")" = 10
test "$(grep -c 'fresh path restored' "$b/gate.log")" = 5
for pass in live managed observed traced; do
  for root in .ai/cycle74 "$b"; do
    grep -E '^(go|csharp|python|rust-analyzer|TypeScript) .* (structural |[0-9a-f]{32} |[0-9a-f]{32}$)' "$root/$pass.log" |
      sed -E 's/[0-9a-f]{32}/GEN/g;s/ +$//' | LC_ALL=C sort
  done > "$b/$pass.sessions"
  count=28
  if test "$pass" = managed || test "$pass" = traced; then count=30; fi
  test "$(wc -l < "$b/$pass.sessions")" -eq "$((2*count))"
  head -n "$count" "$b/$pass.sessions" > "$b/$pass.old"
  tail -n "$count" "$b/$pass.sessions" | cmp - "$b/$pass.old"
done
)
```

Set RUN to the directory printed above. Use the
[cycle 91 inputs](NATIVE-0.9-91.md#reproduction) for the clean host.
This block also checks the failure with an empty Go module cache.

```sh
(
set -eu
umask 077
b=$(mktemp -d /private/tmp/ship97.XXXXXX)
echo "$b"
package="$RUN/package"
inputs="$b/inputs"
export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1
export DOTNET_NOLOGO=1 MSBUILDDISABLENODEREUSE=1
export GOENV=off GOWORK=off GOPROXY=off GOSUMDB=off GOTOOLCHAIN=local CGO_ENABLED=0
export GOVCS='*:off' GONOPROXY=none RUSTUP_AUTO_INSTALL=0 CARGO_NET_OFFLINE=true
tools="$inputs/tools"
mkdir -p "$inputs/wheels" "$b/offline" "$tools/go" "$tools/rust/scip" "$tools/typescript"
cp "$package"/*.whl "$inputs/wheels/"
mkdir -p "$b/out/src"
tar -xf "$package"/*.tar.gz --strip-components 1 -C "$b/out/src"
source_root="$b/out/src/backends"
diff -q "$source_root/typescript/calls.cjs" backends/typescript/calls.cjs
uv pip install --offline --link-mode=copy --target "$b/resolved" --python .venv/bin/python "$inputs"/wheels/*.whl
cp -R "$(.venv/bin/python -c 'from tree_sitter_language_pack import cache_dir; print(cache_dir())')" "$inputs/grammars"
(cd "$source_root/go" && go build -mod=readonly -trimpath -buildvcs=false -ldflags="-s -w" -o "$tools/go/synapse-go" .)
cp .ai/cycle09/bin/rust-analyzer "$tools/rust/"
modules=$(cd .ai/cycle09/batch/node_modules && pwd -P)
cp -R "$modules" "$tools/rust/scip/"
cp -R .ai/cycle31/tools/node_modules/typescript "$tools/typescript/"
cp "$source_root/typescript/calls.cjs" "$tools/typescript/typescript/"
cp -R .ai/cycle32/tools/node_modules/pyright "$tools/python"
dotnet build "$source_root/roslyn-project" -c Release --artifacts-path "$b/out/build" --source "$b/offline" -warnaserror
cp -R "$b/out/build/bin/RoslynProject/release" "$tools/csharp"
shasum -a 256 "$inputs"/wheels/*.whl
du -sh "$tools"/* "$inputs/grammars"
.venv/bin/python -I research/navigation/pack91.py prepare "$b"
sh research/navigation/host91.sh "$b" trial > "$b/trial.log" 2>&1
grep '^verified-backend-calls' "$b/trial.log"
.venv/bin/python -I research/navigation/pack91.py check "$b"
(
  set -eu
  cd "$source_root/go"
  export GOENV=off GOTOOLCHAIN=local GOWORK=off GOPROXY=off GOSUMDB=off CGO_ENABLED=0
  export GOVCS='*:off' GONOPROXY=none
  export GOMODCACHE="$b/modules" GOCACHE="$b/go-build"
  if go build -mod=readonly -trimpath -buildvcs=false -o "$b/clean-go" . > "$b/clean.log" 2>&1; then
    echo "Unexpected success with empty caches"
    exit 1
  fi
  grep 'module lookup disabled by GOPROXY=off' "$b/clean.log"
  test ! -f "$b/clean-go"
)
)
```

Run the [cycle 92 commands](NATIVE-0.9-92.md#reproduction) with the
archived cycle 91 wheel and the [cycle 95 commands](NATIVE-0.9-95.md#reproduction)
in separate temporary directories. Use the wheel from RUN/dist for the
current build in both. The archived and current packages share a version
string, so check their digests.
