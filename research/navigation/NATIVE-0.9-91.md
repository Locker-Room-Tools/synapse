# 0.9 cycle 91 · Offline delivery rehearsal

**Keep the base installation structural.** The installed CLI supported
both MCP tools in five small projects without any optional analyzer.
An offline Codex installation required a populated grammar cache.
Each trusted project then verified a real call after its own tools
were staged. The portable Go helper also needed an explicit GOROOT.

## Smallest setup tested

1. Install the Synapse wheel and its runtime dependencies in a host
   Python environment. Put its console script on the client's PATH.
   Supply the matching grammar cache before `synapse install codex --offline`.
   With an empty cache that command exited 2 and reported 67 missing
   grammars. The second run checked that no Codex MCP config existed
   at that point. With the cache, setup created the config, global
   instructions and skill. No events extra was installed.
2. Start `synapse serve` in the project for structural navigation.
   The host can stop here. No project grant or SDK configuration is
   needed for this stage. The SDKs were present on this machine.
3. For verified calls, provision only the relevant
   [tool directory](../../docs/installation.md#optional-tool-directories)
   and its external prerequisites. In an empty private store the test
   copied each tree to `managed/<family>/v1` and wrote the two bytes
   `v1` to its sibling `active`. The host sets
   `SYNAPSE_TRUSTED_WORKSPACE` to the canonical project root only for
   the trusted process. Restart after staging. Keep the two MCP tools
   and the same agent configuration across all five families.

The host still supplies the files, approval, launch environment and
trust decision. The wheel has no offline provisioner for these optional
tools. Use a known host SDK for the portable Go helper and pass its
absolute GOROOT to the server and doctor. Resolve it outside the
project. Do not copy the build machine's SDK path into a release.

## Inputs and host

macOS 27.0.1 arm64, Python 3.14.4, uv 0.11.6. The development wheel
still carries version 0.8.0. Its 409,921 bytes had SHA-256
`5823ad1f772f92ac7e1f36ac8022a8f0d50d72f47a252abaa0f98a0921499787`.
The table counts regular files and logical bytes before installation.

| Input | Files | Bytes | Expected identity and host requirements |
| --- | ---: | ---: | --- |
| Python wheels | 36 | 13,369,146 | Synapse plus 35 dependencies for this interpreter and platform. Excludes uv's one-byte .gitignore. |
| Grammar cache | 67 | 180,148,928 | Language pack 1.28.1 dylibs in its versioned cache. The wheels include tree-sitter-c-sharp 0.24.0. |
| Go | 1 | 4,776,546 | Trimmed synapse-go, go/packages and external Go 1.26.2 |
| Rust | 372 | 40,260,756 | rust-analyzer 1.92.0 (ded5c06c 2025-12-08), @scip-code/scip 0.10.0 and @bufbuild/protobuf 2.17.0. Host Cargo, matching rustc and rust-src, toolchain lib path and Node 26.13.0. |
| C# | 108 | 26,548,585 | Roslyn 5.9.0.0 including BuildHost-netcore. Host .NET SDK 11.0.100 and a restored net11.0 project. |
| TypeScript and TSX | 141 | 24,356,597 | calls.cjs and TypeScript 6.0.3 including declarations. Host Node 26.13.0. |
| Python | 5,423 | 19,457,120 | Pyright 1.1.414 with its language server, host Node 26.13.0 and the server interpreter |

The [builder](pack91.py) used the local checkout for Synapse, Go,
Roslyn and the TS driver. The other tool inputs came from previously
prepared local packages. With no original dependency archives on hand,
it reconstructed 35 test wheels from uv's unpacked cache and checked
file sizes and SHA-256 against each wheel's RECORD. Use original wheels
and independently approved hashes for distribution.

The builder froze relative file names, modes, lengths and SHA-256 in
a separate private host file outside both the input tree and projects.
The consumer checked that inventory before installation. It matched
again after both runs. [Negative controls](test_pack91.py) cover changed
bytes, permissions, missing and additional files, hard links and symlinks.
This checks a private copy against its local reference. It cannot
establish publisher identity or protect against a competing writer.

## Installed results

Two independent runs used fresh home, temp, uv cache, virtual environment,
Synapse data and project directories. The [launcher](host91.sh) located
the host executables and copied the checks out of the checkout. The
macOS sandbox denied outbound IP connections, reads of the checkout
parent (including .ai), build outputs and original package and grammar
caches, and writes under the developer home. A read of AGENTS.md had
to fail with PermissionError. Both installs used only local wheels and
passed `uv pip check`. The [standalone client](native91.py) generated
the projects and used the installed CLI and MCP SDK with no research
imports. The first run passed an explicit workspace. The repeat checked
the generated Codex entry and ran its exact command from each root.

Each run started 21 stdio sessions and ran doctor 21 times. Every
session listed only orient and inspect, recovered the same two handles
for its project and read the caller source. In each of 15 structural
sessions the handshake and doctor advertised structural navigation
only. That includes both grant states before staging and untrusted
launches after staging. No structural path carried a provider or
generation. Results were identical across runs.

| Fixture | Structural path | Trusted with tools and prerequisites |
| --- | --- | --- |
| Go Start → Leaf | found | verified |
| Rust run → choose | found | verified |
| C# Probe.Start → Engine.Leaf via using static | not-found | verified |
| TSX render → blue imported from leaf.ts | not-found | verified |
| Python Start → Leaf | found | verified |

Each verified path matched both handles, the call in source, a backend
hop and a generation. The repeat also asserted each provider version.
Rust used a dependency-free crate and a fresh Cargo home. Larger
projects still need [offline dependencies](NATIVE-0.9-43.md#offline-check).
The client restored C# from a local source before navigation.

**Go control.** With Go on PATH and GOROOT unset, both handshakes
and both doctor runs advertised verified paths. Six samples 200 ms
apart per run returned unavailable without a generation, hops, nodes
or path source. Restarting with the host's `go env GOROOT` restored
the verified path in each run. Doctor checks advertised capability.
A positive project call is still needed to check delivery.

## Limits and next step

These are isolated directories on one provisioned Mac. They do not
establish fresh-machine availability, support on other platforms,
actual Codex client behavior or coverage on larger projects. No
production code, package publication, download policy or automatic
cleanup changed. [Managed Go SDK selection](NATIVE-0.9-92.md) addressed this gap
under the [upgrade constraints](NATIVE-0.9-87.md#upgrade-order).
Keep the [other rollout decisions](NATIVE-0.9-90.md#rollout-decisions-for-090).

## Reproduction

Run from the development worktree with the cached inputs above, the
local Go module and NuGet caches, and the matching host tools. The
preparation paths are private to the build machine. Only the test
launcher needs the worktree to set up the sandbox. Use a fresh label
for another run. The temporary directory is retained for inspection.

```sh
set -eu
umask 077
b=$(mktemp -d /private/tmp/ship91.XXXXXX)
inputs="$b/inputs"
export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1
export DOTNET_NOLOGO=1 MSBUILDDISABLENODEREUSE=1
export GOENV=off GOWORK=off GOPROXY=off GOSUMDB=off GOTOOLCHAIN=local CGO_ENABLED=0
export GOVCS='*:off' GONOPROXY=none RUSTUP_AUTO_INSTALL=0 CARGO_NET_OFFLINE=true
tools="$inputs/tools"
mkdir -p "$inputs/wheels" "$b/offline" "$tools/go" "$tools/rust/scip" "$tools/typescript"
uv build --offline --wheel --out-dir "$inputs/wheels"
uv pip install --offline --link-mode=copy --target "$b/resolved" --python .venv/bin/python "$inputs"/wheels/*.whl
cp -R "$(.venv/bin/python -c 'from tree_sitter_language_pack import cache_dir; print(cache_dir())')" "$inputs/grammars"
(cd backends/go && go build -mod=readonly -trimpath -buildvcs=false -ldflags="-s -w" -o "$tools/go/synapse-go" .)
cp .ai/cycle09/bin/rust-analyzer "$tools/rust/"
modules=$(cd .ai/cycle09/batch/node_modules && pwd -P)
cp -R "$modules" "$tools/rust/scip/"
cp -R .ai/cycle31/tools/node_modules/typescript "$tools/typescript/"
cp backends/typescript/calls.cjs "$tools/typescript/typescript/"
cp -R .ai/cycle32/tools/node_modules/pyright "$tools/python"
dotnet build backends/roslyn-project -c Release --artifacts-path "$b/out" --source "$b/offline" -warnaserror
cp -R "$b/out/bin/RoslynProject/release" "$tools/csharp"
shasum -a 256 "$inputs"/wheels/*.whl
du -sh "$tools"/* "$inputs/grammars"
.venv/bin/python -I research/navigation/pack91.py prepare "$b"
sh research/navigation/host91.sh "$b" trial
.venv/bin/python -I research/navigation/pack91.py check "$b"
```
