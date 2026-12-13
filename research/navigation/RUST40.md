# Cycle 40 · Rust references in macro arguments

The [cycle 39 compiler audit](GRAPH39.md#go-and-rust) had 116 sites
without an indexed reference at the byte column of the leaf name.
Every leaf was an identifier inside a Rust macro token tree. At those
locations tree-sitter has no ordinary call expression to match.

| Enclosing macro at the missing site | Sites | New neutral references |
| --- | ---: | ---: |
| `ready!` and `std::task::ready!` | 59 | 59 |
| `tri!` | 5 | 5 |
| `cfg_*` wrappers containing declarations or blocks | 50 | 0 |
| Debug assertions with multiple arguments or chained expressions | 2 | 0 |

## Change

The [query](../../src/synapse/queries/rust/references.scm) recognizes an
identifier or simple path followed by a parenthesized group directly in
a parenthesized macro input. Named-node anchors can skip punctuation.
The prefix check rejects operators, nested macro calls and field receivers.
Exclude `cfg!`, `stringify!`, `quote!` and `concat!`. The query is
deliberately narrow and skips some valid syntax, including generics.

The new usage kind is `macro-argument`. A macro can discard or rewrite
tokens. The reference gives an agent a source site even when there is
no unique candidate. It cannot provide a call or a trusted path hop.
The [regression tests](../../tests/core/indexing/test_local_calls.py)
cover byte columns after Unicode, incremental edits in both directions
and paths to a same-named local function. Writer 31 invalidates older
indexes. No changes to parser logic, schema or compiler dependencies.

## Results

Repeat the [cycle 39 commands](GRAPH39.md) at `87df9f0` and with writer
31. Use the same Tokio and serde_json float_roundtrip compiler inputs.
For a missing site, parse the file and use the zero-based HIR join point
(line minus one, UTF-8 byte column minus one) with
`descendant_for_point_range`. Follow parents to the first
`macro_invocation` and read the `macro` child.

| Compiler sites | Matching unique name | Wrong unique name | Ambiguous | Unresolved | Missing |
| --- | ---: | ---: | ---: | ---: | ---: |
| Tokio, 312 | 73 → 77 | 5 → 5 | 99 → 131 | 24 → 47 | 111 → 52 |
| serde_json, 36 | 24 → 29 | 0 → 0 | 7 → 7 | 0 → 0 | 5 → 0 |

Across both crates 232 → 296 compiler sites have a reference. Nine
new heuristic targets agree with the compiler. No new call was proven.
Across all indexed files the change added 67 and 31 neutral rows
respectively and preserved every old relation, including 253 scoped
invocations. The updated and forced indexes had identical ordered
relation rows. Additional source probes on Axum 0.8.9, bytes 1.12.2,
http 1.5.0, hyper 1.12.0 and tracing 0.1.44 produced 4, 1, 0, 7 and 0
captures respectively, all inside assertions. No compiler checks were
performed on those five crates.

## Remaining wrong targets

Both production definitions sit inside configuration macros. Tokio
`runtime/context.rs:164` is inside `cfg_rt!` and the field at line 50
survives by name. The function at `runtime/blocking/pool.rs:257` is in
`cfg_io_blocking!`. The mock in `fs/mocks.rs:147` is visible in the
index even though `fs/mod.rs:291` guards that module with `#[cfg(test)]`.
The two import paths at `fs/file.rs:24–29` select different targets
in different builds. All five wrong name matches remain heuristic.
Next compare normal and test builds before treating either path as
evidence. Inferring declarations from arbitrary macro input would also
index code that the compiler never emits.
