# 0.9 cycle 12 · Rust build membership at the use site

**Result.** On five pinned crates the adapter identified 11 active calls
with the correct owner and static destination and withheld six inactive
uses. These are selected regression controls across seven build cases.
They do not estimate project-wide precision, recall or path quality.
The experiment runs explicitly, outside the two public MCP tools.

## Why the build matters

[Cycle 10](NATIVE-0.9-10.md#fresh-exports) found a destination for
all 12 host positions. In memchr ordinary definition lookup also
succeeded on all four branches. Only line 135 belongs to the host build.
The outgoing call hierarchy returned 135 on Apple arm64 and 80 and 91
on Windows x86-64. An explicit `inactive-code` diagnostic covered the
excluded uses. Missing hierarchy entries alone give no negative evidence.

In bytes, default SCIP and point queries both selected the miri variant
of `ptr_map` at line 1590. The installed rust-analyzer 1.92.0 reported
`cargo.cfgs = ["debug_assertions", "miri"]` in its configuration schema.
The ordinary Cargo development build used here has no miri flag.
Changing only `cargo.cfgs` to `["debug_assertions"]` moved the SCIP
definition to 1601. The aligned point probe selected 1601 for all three
calls. Agreement between two interfaces to one analyzer can reproduce
the same configuration error.

## Evidence contract

- The [producer](native12.py) uses one serialized configuration as the
  build identity, SCIP config file and LSP initialization options.
  Target, default features, extra cfgs, library scope, test mode, build
  scripts and procedural macro settings are explicit. The host rejects
  results for an obsolete generation.
- The [LSP probe](hierarchy12.py) requests UTF-8 positions and prepares
  selected enclosing functions. The [adapter](../../src/synapse/core/semantics/rust_calls.py)
  requires one outgoing call at the use, one SCIP destination and the
  same target selection range. It accepts a qualified path only when
  the SCIP token is its final name in the syntax tree. This accounts
  for the three `simd::` calls in httparse without fuzzy matching.
- Syntax must identify a direct call under the reported function.
  Binding checks the indexed declarations, live bytes and conflicting
  structural evidence. A trait implementation remains a candidate.
  Missing or contradictory signals leave a reference unverified.
  A covered inactive site without a contrary call has no destination.
  The internal inspection returns both handles for a verified call.
  It never writes an edge into the structural graph.

## Fixed controls

The [independent scorer](cargo09.py) captures rustc HIR and THIR with
the published manifest, locked dependencies and matching target and
features after analysis. For a positive, require the exact site, a
non-ambiguous label and both handles matching file, name, kind and
declaration bounds. The [existing prefix check](../engine/rust50.py)
allows leading comments and attributes. Each preselected negative must
lack a compiler call and have an explicit inactive diagnostic. Compiler
labels never enter the producer.

| Crate | Configuration | Active lines | Inactive lines |
| --- | --- | --- | --- |
| matchit 0.8.4 | host | 40 | — |
| bytes 1.12.2 | host | 1002, 1197, 1274 | — |
| memchr 2.8.3 | host | 135 | 80, 91, 115 |
| memchr 2.8.3 | x86_64-pc-windows-gnu | 80, 91 | 115, 135 |
| foldhash 0.2.0 | host | — | 65 |
| foldhash 0.2.0 | host without default features | 65 | — |
| httparse 1.10.1 | host | 913, 1141, 1201 | — |

Host means aarch64-apple-darwin with default features unless specified.
Both switches held a completed host result before publication, changed
the requested build and waited for cancellation. Only the replacement
generation supplied evidence. The [host tests](../../tests/core/watch/test_semantic.py)
also exercise a dependency-only edit and a change during analysis.
[Adapter tests](../../tests/core/semantics/test_rust_scip.py) cover
ambiguity, stale negative results, closures, trait targets, owner
mismatches and unchanged structural path output.

## Edit replay

The [cycle 11 fixture](native11.py) repeats three atomic saves on a
two-file Rust library with shared events. With `--calls` the producer
performs a fresh export and starts a fresh LSP process on every revision.
The first edit deliberately holds the producer until source is visible.
The full test suite was running concurrently.

| Edit | Source without host (ms) | Source with host (ms) | Verified call (ms) |
| --- | ---: | ---: | ---: |
| 1 | 173.3 | 92.1 | 7,472.2 |
| 2 | 94.8 | 94.0 | 4,796.2 |
| 3 | 93.6 | 64.8 | 5,744.5 |

The previous evidence disappeared at the first lookup after each save.
All late results were stale. Both handles stayed stable. Source replies
matched the disabled run byte for byte and final structural checks matched
a clean rebuild. These three observations establish independent refresh
on this fixture only. They do not measure a persistent analyzer or
demonstrate a speedup.

## Reproduction and limits

Use the [cycle 10 prerequisites](NATIVE-0.9-10.md#reproduction) in a
private scratch folder with the five trusted published roots, the same
decoder modules, an offline Cargo home and both Rust targets installed.
These commands can execute project build scripts. The measurements used
macOS arm64, rustc and rust-analyzer 1.92.0, the Rust grammar and the
events extra. The compiler probe uses local unstable diagnostic flags.

```sh
b="$PWD/.ai/cycle12"
cp research/navigation/scip10.mjs "$b/"
export CARGO_NET_OFFLINE=true CARGO_TARGET_DIR="$b/target"
export SYNAPSE_DATA_DIR="$b/data" SYNAPSE_NO_IGNORE_BOOTSTRAP=1
.venv/bin/python -m pytest -q tests/core/semantics tests/core/watch/test_semantic.py
.venv/bin/python -m research.navigation.native12 "$b" "$(command -v rust-analyzer)" \
  matchit.default bytes.default memchr.default memchr.windows \
  foldhash.default foldhash.minimal httparse.default
.venv/bin/python -m research.navigation.native11 "$b" "$(command -v rust-analyzer)" --calls
```

This replay freezes external inputs, names the owner lines and checks
local declarations only. Offline sysroot metadata fell back to
`--no-deps` because `moto-rt` was unavailable. Procedural macros were
disabled. General build discovery, external targets, macro expansion,
dynamic dispatch and arbitrary project configurations remain open.
Next replay bounded Rust paths with explicit gaps and independent
negative controls. Keep the provider opt-in during migration.
