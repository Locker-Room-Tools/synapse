# 0.9 cycle 34 · Coverage across five languages

Only uuid and matchit selected an analyzer in their original layouts.
After preparing the other three projects, the installed server found
126 of 136 labelled direct calls with verified evidence and 75 with
structural evidence. **56 gains, five losses and five misses in both
arms**. Four losses share one cause in Python. Start there before
retiring any structural rule.

## Which roots selected an analyzer?

The [driver](native34.py) starts an isolated copy of the cycle 33
development wheel over stdio with the two default tools. For selection,
the host grants each disposable root separately and supplies all five
helpers outside the project. The installed handshake distinguishes
selection from ordinary structural service. A selected backend must
also deliver verified paths below.

| Local input | Original layout | Root used for the call comparison |
| --- | --- | --- |
| [google/uuid v1.6.0](NATIVE-0.9-26.md) | Selected, root go.mod | Same module |
| [matchit 0.8.4](NATIVE-0.9-27.md) | Selected, root Cargo.toml and lockfile | Same crate, host defaults |
| [Serilog 4.2.0](NATIVE-0.9-29.md) | Structural, no root .csproj. The library subdirectory alone also lacks restore assets | Copied library and props, reduced to net9.0, offline restore as in cycle 29 |
| [@jridgewell/sourcemap-codec 1.6.0](NATIVE-0.9-31.md) | Structural, npm distribution without root tsconfig.json | src, strict config and host declaration from cycle 31 |
| [idna 3.18](NATIVE-0.9-33.md) | Structural, installed package without pyrightconfig.json | Same package with a Python 3.14 basic configuration |

The last two distributions are package contents. Their upstream
development checkouts were outside this test. All five prepared roots
selected a backend. Adding the real cycle 31 node_modules tree to the
prepared TypeScript root or a .venv directory with pyvenv.cfg to the
prepared Python root restored the ordinary handshake. The Python case
tests the layout guard only. Neither control measures dependency
resolution. The [selector](../../src/synapse/core/watch/project.py)
rejects both layouts before analysis. These six structural handshakes
include the three original misses, the library subdirectory and the two
added layouts. No grant was necessary for the structural arm.

## Frozen calls

The [ordered manifest](coverage34.tsv) fixes the caller and target by
file, declaration line and name. Each positive row gives one or more
physical call sites as one-based line and UTF-8 byte column in the
caller file. Paths are relative to the project except for TypeScript
(src) and Python (idna). A dash excludes a direct edge. Each pair gets
one vote regardless of its number of sites.

- Go uses the [cycle 21 go/types labels](go21.json) for the non-test
  Darwin arm64 build. Remove the recursive Scan pair from 49 local
  pairs. The checker shares Go's type system with the provider and runs
  independently of Synapse.
- Rust uses the [cycle 13 rustc labels](NATIVE-0.9-13.md) for the
  default library. Of 88 local-target sites, six lacked a named caller.
  The input SHA-256 was
  `4a17369ac513b138c987e32483e5c7159bf9fac8f23bc23d6c4ade92d4960419`.
  Both compiler samples include every distinct eligible pair, ordered
  by endpoints within the language.
- C#, TypeScript and Python use 14 source-reviewed pairs each, fixed
  before querying either graph. They cover parsing and overloads,
  codec functions and typed receivers, and module calls from functions
  and methods. These small selections have no independent runtime
  oracle. The pooled count gives Rust and Go more weight.
- Two exclusions per language check external Go package functions with
  the same name, a Rust receiver mismatch, a C# overload mismatch,
  a TypeScript comparator passed as a value and unrelated destinations.
  The reference question is a direct static call, irrespective of
  indirect reachability.

## Paired MCP results

For each prepared root, start an ordinary session followed by a trusted
session on the same bytes and index. Both run the same development
wheel, which still carries the 0.8.0 package version. This isolates
the path source within the development build. The separate historical
release comparison remains in [cycle 21](NATIVE-0.9-21.md).

Ask orient for each distinct name scoped to its known file. Check
returned handles against the indexed declaration, allowing attributes
before the name. Prefer the exact start line for a constructor enclosed
by a same-name class. An initial harness run counted that case as
ambiguous. The corrected run used the original label. Both arms
retrieved all 135 distinct anchors. No index-only handle earned credit.

Ask inspect for a path between each pair. Require the exact endpoints
and a single hop at a labelled file and line. Verified hops also require
backend provenance and the exact byte column. Structural hops omit
columns. An indirect path earns no direct credit. This is a known
endpoint replay. It measures neither free-start retrieval nor agent cost.

| Language | Anchors | Labelled sites | Pairs | Structural | Verified | Gained | Lost | Neither |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Go | 50 | 51 | 48 | 44 | 48 | 4 | 0 | 0 |
| Rust | 36 | 82 | 46 | 4 | 46 | 42 | 0 | 0 |
| C# | 16 | 23 | 14 | 11 | 13 | 3 | 1 | 0 |
| TypeScript | 15 | 46 | 14 | 2 | 9 | 7 | 0 | 5 |
| Python | 18 | 19 | 14 | 14 | 10 | 0 | 4 | 0 |
| Total | 135 | 221 | 136 | 75 | 126 | 56 | 5 | 5 |

Both arms returned no paths on all ten exclusions. No returned path
was indirect or at a wrong site. Two verified negative searches hit
the depth limit, Rust normalize_params to denormalize_params and C#
RenderMessage at line 124 to Render at line 129. These bounded misses
cannot rule out longer routes. No positive search hit a limit.
During startup the client retried unavailable replies without nodes,
hops or source. No stale reply occurred. Each trusted session used one
published generation. The edit and failure controls remain in the
individual installed trials above.

## From provider to path

A separate run of the same workspace producer against each unchanged
root checked every single-target call candidate with the shared
[binder](../../src/synapse/core/semantics/evidence.py) and a read-only
session on the server index. All 116 Python sources in the installed
package matched the worktree. This diagnostic has its own generation.
The first two columns count sites across the captured batch, including
any files outside the labelled selection. Providers differ in which
sites they report. The last three columns count only labelled positive
pairs with at least one matching site.

| Language | Batch candidates | Bound sites | Candidate pairs | Bound pairs | Verified paths |
| --- | ---: | ---: | ---: | ---: | ---: |
| Go | 52 | 52 | 48 | 48 | 48 |
| Rust | 149 | 149 | 46 | 46 | 46 |
| C# | 503 | 490 | 13 | 13 | 13 |
| TypeScript | 115 | 115 | 9 | 9 | 9 |
| Python | 52 | 52 | 10 | 10 | 10 |

No labelled positive disappeared during binding or traversal. No batch
reported a binding conflict or stale binding. All 13 invalid bindings
were outside the manifest, in Serilog's MessageTemplateProcessor.cs
(two) and PropertyBinder.cs (eleven). Their enclosing signatures vary
under FEATURE_SPAN above a shared body. Isolate that layout before
changing declaration matching.

- The Go gains include platform selection and method calls. Rust
  accounts for 42 of the 56 gains on this sample.
- C# gained three Render overload pairs. The [Roslyn helper](../../backends/roslyn-project/CallFact.cs)
  collects ordinary invocations. It omitted ParsePropertyToken to the
  TextToken constructor at all ten labelled sites.
- TypeScript gained seven cross-file pairs. The [compiler helper](../../backends/typescript/calls.cjs)
  omitted the five member pairs involving write, flush, next and peek.
  Neither graph supplied those calls.
- Python lost Codec.encode, Codec.decode, IncrementalEncoder._buffer_encode
  and IncrementalDecoder._buffer_decode calling imported functions.
  The [Pyright adapter](../../src/synapse/core/semantics/pyright.py)
  only collects top-level owners. These four sites call bare names.
  They require no inference about the runtime type of a receiver.

## Reproduction

Use the trusted, offline local corpus and host tools from the five
linked trials, installed grammars and matching Python 3.14 environments.
The driver takes the private artifact directory. It expects cycle05
roots/serilog-4.2.0, cycle09 crates/matchit-0.8.4, bin/rust-analyzer,
cargo and batch/node_modules, cycle21 roots/uuid, cycle31 tools/node_modules
and cycle32 tools/node_modules/pyright. Under cycle33 it reuses the
installed venv, go/go-evidence, csharp/out/bin/RoslynProject/release
and real/{idna,pyrightconfig.json}. Only trust reviewed local inputs.
The harness runs tools including MSBuild on temporary project copies.
The public manifest and scorer tests require no private corpus.

```sh
umask 077
export SYNAPSE_NO_IGNORE_BOOTSTRAP=1 SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
export CARGO_HOME="$PWD/.ai/cycle09/cargo" CARGO_NET_OFFLINE=true RUSTUP_TOOLCHAIN=stable
export CARGO_TARGET_DIR="$PWD/.ai/cycle34/target" CARGO_BUILD_JOBS=4
export CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0 GOPROXY=off GOSUMDB=off
export DYLD_LIBRARY_PATH="$(rustc --print sysroot)/lib"
export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1
export DOTNET_NOLOGO=1 MSBUILDDISABLENODEREUSE=1
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native34 "$PWD/.ai"
.venv/bin/python -m pytest -q research/navigation/test_native34.py
```

Two corrected runs produced identical case rows, traversal limit
reports and batch summaries. Filtering stdout with
`grep -E '^case|^limit| batch '` gave 153 lines with SHA-256
`a018dfe6d8fd1e388e8497331891820bdced56824265aba91f135ff1007befd2`.
Startup poll counts varied. Ruff and strict mypy passed. The full
tests and research/navigation run passed 3,203 tests with 20 skips
and one AnyIO pytest deprecation warning.

## Decision

[Cycle 35](../NEXT.md#09-cycle-35--python-method-callers) will test
ordinary Python method callers while keeping target admission narrow.
Preserve the two tools, trusted selection and structural fallback.
Keep C# constructors, conditional signatures, TypeScript receiver
calls and realistic dependency layouts as separate follow-ups.
