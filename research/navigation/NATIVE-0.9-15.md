# 0.9 cycle 15 · Explicit Rust producer

[Cycle 14](NATIVE-0.9-14.md) used a research driver to choose source
files and launch the analyzer. The new [Rust producer](../../src/synapse/core/semantics/rust.py)
runs inside an explicitly activated semantic workspace. It uses no
benchmark offsets, crate names, compiler labels or imports from research.
All eight normalized route files reproduced the previous results.

## Activation

This is an internal API. The caller selects a trusted local Cargo project
with a current structural index and supplies local tools and a complete
input inventory. The following example assumes a previously observed
rust-analyzer version, a frozen external environment and a caller-defined
`read_inputs` callback.

```python
from synapse.core.semantics import RustProducer
from synapse.core.watch import SemanticWorkspace

host = SemanticWorkspace(
    root,
    provider="rust-analyzer",
    version=version,
    inputs=read_inputs,
    produce=RustProducer(analyzer, node, decoder_root),
)
```

All three tool paths are absolute. The decoder runs Node in
`decoder_root` with the preinstalled generated bindings
`@scip-code/scip` and `@bufbuild/protobuf`. No JavaScript file from the
research directory is required. The callback returns a stable JSON
string of rust-analyzer settings and a mapping of relative paths to
bytes, including the root `Cargo.toml`, Rust sources and build inputs.
Specify `cargo.target` and `cargo.cfgs` explicitly. The [fixture settings](native12.py)
also pin features, test mode, target scope, build scripts and procedural
macros. Change the build identity or invalidate when external inputs change.

Only the explicit `host.watch()` context schedules work. The producer
sets `CARGO_NET_OFFLINE=true` and `RUSTUP_AUTO_INSTALL=0` for its
children. It does not install dependencies. Project build scripts can
execute code, so these environment settings are no sandbox. Ordinary
inspection and the public MCP surface stay independent.

## Selection and publication

1. Check the manifest against the declared bytes. Export SCIP in a
   private temporary directory. Decode with the generated bindings
   and check the artifact, provider version, project and input hashes.
2. In one structural read, select references owned by indexed Rust
   functions or methods in the declared input set. Check the indexed
   content hashes and derive the exact declaration name position from
   syntax. UTF-8 byte columns distinguish functions on the same line.
3. For owners with matching uses, ask a single [LSP session](../../src/synapse/core/semantics/rust_lsp.py)
   for inactive ranges and outgoing calls. Both analyzer invocations
   receive the same settings. Reuse the [cycle 12 evidence checks](NATIVE-0.9-12.md#evidence-contract).
   Keep missing uses empty and trait implementation candidates separate.
4. The workspace validates the generation before publication. Timeout,
   process failure and malformed output prevent publication. Superseded
   work receives a cancellation signal. On POSIX the producer terminates
   the active process group and waits for the child. Elsewhere it can
   terminate only the direct child. The 180-second timeout bounds the
   asynchronous operation. Synchronous decoding and syntax work can delay
   observation of cancellation.

## Results

The [replay](paths14.py) used rustc and rust-analyzer 1.92.0 on macOS
arm64 with the same published manifests, questions and transitions as
[cycle 13](NATIVE-0.9-13.md). The structural input set now covers 33
files containing selected references in memchr and 10 in matchit.
Cycle 14 selected two and five respectively.

| Case | Indexed sites | Calls | Candidates | Inactive | References | No SCIP use |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| memchr 2.8.3 host | 2812 | 358 | 53 | 126 | 969 | 1306 |
| memchr edited | 2812 | 357 | 53 | 126 | 970 | 1306 |
| memchr edited, Windows x86-64 | 2812 | 453 | 60 | 123 | 1015 | 1161 |
| matchit 0.8.4 host | 805 | 149 | 0 | 2 | 171 | 483 |

The first table counts producer roles before navigation binds a call
to indexed handles. Indexed positions include non-calls. They cannot
provide a recall denominator. Only the returned route hops below were
independently scored against matching Cargo HIR and THIR labels.

| Case | Verified pairs | Verified hop occurrences | Unsupported routes | Changed routes vs cycle 14 |
| --- | ---: | ---: | ---: | ---: |
| memchr host | 32/32 | 77 | 0 | 0 |
| memchr edited | 28/32 | 67 | 0 | 0 |
| memchr edited, Windows x86-64 | 28/32 | 67 | 0 | 0 |
| matchit host | 56/56 | 128 | 0 | 0 |

All 88 original positive pairs kept their routes. The two transition
rows reuse the memchr questions. Removing the call at line 135 withdrew
four paths. Switching the edited source to Windows restored those paths
through line 80 and withdrew four ARM-specific routes. The structural
controls matched after shutdown. The same replay using an offline-built
wheel reproduced the four provider and four structural route files.

## Failure checks

The [producer tests](../../tests/core/semantics/test_rust_producer.py)
exercise missing tools, stale source and manifest bytes, invalid decoder
and LSP output, same-line owners, a multibyte character, cancellation
during SCIP and LSP, and shutdown. A shared event watcher exposed an
edited source while the analyzer was missing. A separate local wheel
smoke test on a two-file Cargo library superseded a running export,
observed a verified call from the replacement generation and closed
the workspace during the next refresh.

## Reproduction

Prepare the [cycle 13 reference files and trusted roots](NATIVE-0.9-13.md#reproduction),
the frozen cycle 9 question list, an offline Cargo cache, both target
libraries, the Rust grammar and local Node modules. The recorded runs
used Node 26.13.0 and `@scip-code/scip` 0.10.0. Use the actual analyzer
binary and a decoder directory with its own `node_modules`.

```sh
b="$PWD/.ai/cycle15"
d="$PWD/.ai/cycle09"
mkdir -p "$b"
export CARGO_HOME="$d/cargo" CARGO_NET_OFFLINE=true CARGO_TARGET_DIR="$b/target"
export SYNAPSE_DATA_DIR="$b/data" SYNAPSE_NO_IGNORE_BOOTSTRAP=1
export SYNAPSE_SHARED_WATCH=0 SYNAPSE_WATCH_EVENTS=0
.venv/bin/python -m pytest -q tests/core/semantics tests/core/navigation/test_backend_path.py
.venv/bin/python -m research.navigation.paths14 "$b" "$d/bin/rust-analyzer" \
  "$d/routes.jsonl" "$PWD/.ai/cycle13" --producer "$(command -v node)" "$d/batch"
```

## Remaining gaps

The caller still declares inputs. The replay captures Rust, TOML and
lock files and explicitly reindexes after editing. Arbitrary build-script
inputs, generated files, environment variables, external dependencies
and toolchain changes are outside that inventory. An index that lags a
save can reject the generation. The host currently needs another input
change or explicit invalidation to retry after an error. Verify automatic
recovery from this ordering before broadening activation. The Windows
case is cross-compilation on macOS. Native Windows process cleanup
remains untested.
