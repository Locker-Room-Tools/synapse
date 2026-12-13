# Cycle 41 · Rust names hidden by conditional macros

## Decision

Keep the five [known mismatches](RUST40.md#remaining-wrong-targets)
heuristic. Do not remove every unique-name hint competing with a function
token in a macro. That rule removes two correct compiler matches as well
as all five mismatches, and the same call site can change targets by build.

## Experiment

The [offline probe](compilers/rust_wrappers.py) looks for an identifier
following a direct `fn` token in a macro input. It never writes a symbol
or expands the macro. Use the same [source and HIR pairs](GRAPH39.md)
and an index built from each matching source tree.

```sh
python -m research.navigation.compilers.rust_wrappers "$tokio_root" "$tokio_dump"
python -m research.navigation.compilers.rust_wrappers "$serde_root" "$float_dump"
```

| Build | Possible hidden names | All unique-name sites affected | Compiler hits retained | Hits suppressed | Mismatches suppressed |
| --- | ---: | ---: | ---: | ---: | ---: |
| Tokio 1.54.1 | 136 | 42 | 75 | 2 | 5 |
| serde_json 1.0.154 float_roundtrip | 0 | 0 | 29 | 0 | 0 |

Only seven of the 42 affected Tokio hints joined this compiler sample.
No accuracy claim covers the other 35. The broader name veto would
also suppress unrelated names from other modules.

## Build controls

Tokio's `fs/file.rs:24–29` imports the mock under `cfg(test)` and the
runtime implementation otherwise. The `io/mod.rs:305` re-export points
to the runtime implementation. Rustc's normal HIR joins all three calls
to `runtime/blocking/pool.rs:257`. With `--cfg test`, the partial HIR
for the two fs calls at lines 830 and 910 points to `fs/mocks.rs:147`.
The io call still points to the pool. The two task ID calls still
point to `runtime/context.rs:164` inside `cfg_rt!`. The dependency-only
test build failed on missing dev dependencies including mockall.
Exclude its partial dump from accuracy counts.

A separate four-file control compiled cleanly with rustc both ways.
A forwarding item macro wraps the production function. A second module
exports a same-named mock. In the caller file, two mutually exclusive
imports select one of these names. Compiling as a library with and
without `--cfg test` preserved the call site at dispatch.rs:3:26 and
changed the resolved declaration from prod.rs:1 to mocks.rs:1.
Next test a veto restricted to incompatible target kinds and explicit
module or import guards. Keep configuration-dependent targets neutral.
