# 0.9 cycle 10 · Backend contract and Rust import

The [initial contract](../../docs/architecture.md#initial-backend-contract)
now runs in [core](../../src/synapse/core/semantics/__init__.py). The
first integration opens local destinations from rust-analyzer SCIP.
The Roslyn point control exercises the same binding and inspection code.
Keep optimizing the new architecture for a later phase. During migration
protect structural freshness and the correctness of evidence.

## What runs

- An explicit [research producer](native10.py) snapshots a frozen Rust
  project, runs a local export, checks inputs again and records a manifest.
  [Generated SCIP bindings](scip10.mjs) convert binary protobuf to its JSON
  representation outside the package. Node and Cargo are research tools.
  Ordinary inspection starts neither.
- The [Rust adapter](../../src/synapse/core/semantics/rust_scip.py) checks
  the decoded artifact digest, tool metadata, root, input hashes and UTF-8
  ranges. It scopes local symbols to their documents and preserves multiple
  uses or destinations. Missing local definitions remain unavailable.
- The [shared check](../../src/synapse/core/semantics/evidence.py) validates
  live bytes, indexed hashes, declaration names and syntax ranges. It rejects
  contradictory exact or scoped structural references. A location match
  says nothing about dispatch or active configuration.
- [Bounded inspection](../../src/synapse/core/navigation/inspection.py) takes
  a group of facts at one use and a current-snapshot callback. A unique
  destination can be opened through the existing handle. All raw SCIP
  references carry `unverified-site`. No semantic edges are persisted.
  The two public tools and their descriptions are unchanged.

## Fresh exports

macOS arm64, rust-analyzer 1.92.0, published manifests and private
offline Cargo cache from [cycle 9](NATIVE-0.9-09.md). Two captures
reproduced the selected destinations. Counts are distinct use positions
in the decoded artifacts. The probes check the named sites only.

| Package | Positions | Selected use and result |
| --- | ---: | --- |
| matchit 0.8.4 | 1,866 | Router::insert at router.rs:40 opened Node::insert at tree.rs:54. |
| memchr 2.8.3 | 8,851 | Lines 80, 91, 115 and 135 opened the same declaration. Only 135 applies on the host. |
| foldhash 0.2.0 | 898 | seed.rs:65 opened folded_multiply even though the branch requires std disabled. |
| bytes 1.12.2 | 7,176 | Lines 1002, 1197 and 1274 led to the miri variant at 1590. The host uses 1601. |
| httparse 1.10.1 | 2,770 | Lines 913, 1141 and 1201 opened the NEON declarations at 37, 5 and 21. |

All 12 selected positions opened bounded replies with the expected
handle and explicit uncertainty. None granted a trusted edge. The bytes
counterexample still matters even with an exact location and fresh
artifact. Keep the coverage gap visible to every consumer. Public
projection of provider evidence remains pending.

The [Roslyn control](points10.py) opened five facts, including the
interface declaration and separate implementation candidate. Changing
only the factory return type invalidated all five old facts. Four current
facts opened, with Service.Run(int) selected and Service.Run(string)
unchanged. The control checks original UTF-16 offsets alongside normalized
UTF-8 offsets after a non-BMP character.

## Edit behavior

The [contract tests](../../tests/core/semantics/test_rust_scip.py) cover
ambiguity, stale generations, dependency-only changes, build switches,
late replies, conflicting targets, local identities, offsets, recursive
uses, path parity and a real shared watcher. A separate local smoke
check atomically replaced a single Rust file three times with shared
events enabled, keeping the old provider result. The old result was
rejected each time. Polling source inspection every 25 ms exposed the
new body after 94.1, 58.6 and 63.1 ms. A simulated fresh result rebound
to the same handle. These are structural checks on one small project.
They cannot predict native analyzer latency or establish parity with
the [cycle 6 mixed workload](../engine/PROFILE-0.9-06.md#shared-watcher).

The host still supplies the generation. The Rust producer assumes frozen
external dependencies and checks local Rust, TOML and lock files. It
does not track arbitrary build inputs or provide a live refresh service.
The manifest associates trusted local inputs and artifact bytes. It
cannot authenticate a producer or prove build membership. Next connect
generation invalidation to workspace changes, then test delayed and
out-of-order publication. Defer performance tuning until the lifecycle works.

## Reproduction

Run the contract tests with the Rust grammar installed. The watcher test
requires macOS or Linux and the events extra. The point control uses the
.NET 11 SDK.

```sh
.venv/bin/python -m pytest -q tests/core/semantics
b="$PWD/.ai/cycle10"
export SYNAPSE_DATA_DIR="$b/data" SYNAPSE_NO_IGNORE_BOOTSTRAP=1
export SYNAPSE_SHARED_WATCH=0 SYNAPSE_WATCH_EVENTS=0
mkdir -p "$b/roslyn"
cp research/navigation/compilers/Audit.csproj "$b/roslyn/"
cp research/navigation/roslyn09.cs "$b/roslyn/Program.cs"
dotnet build "$b/roslyn" -c Release
.venv/bin/python -m research.navigation.points10 "$b/roslyn/bin/Release/net11.0/Audit.dll"
```

For the Rust replay use disposable trusted projects. Place the five
published roots under `$b/crates/<name>-<version>` with locked dependencies
available offline. Provide the cycle 9 Node modules next to the decoder
(`@scip-code/scip` 0.10.0 and `@bufbuild/protobuf`). The fixed host controls
require aarch64-apple-darwin. Set CARGO_HOME to the prepared cache.

```sh
export CARGO_NET_OFFLINE=true CARGO_TARGET_DIR="$b/target"
cp research/navigation/scip10.mjs "$b/"
.venv/bin/python -m research.navigation.native10 "$b" "$(command -v rust-analyzer)"
```

Keep all local exports, dependency caches and generated helper builds
under ignored scratch storage.
