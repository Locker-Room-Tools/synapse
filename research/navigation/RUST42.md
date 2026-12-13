# Cycle 42 · Rust fields and conditional imports

## Decision

Reject a field as the sole name match for an untyped Rust external
reference. Keep its site and name as unresolved with low confidence.
Do this after resolution so competing declarations stay ambiguous.
Keep the three build-dependent hints heuristic. No new call is proven.

The [Rust query](../../src/synapse/queries/rust/references.scm) captures
calls including method syntax, macro names and struct names. None of
these ordinary captures denotes a field. In a separate rustc 1.92
control with a function-pointer field and a trait method both named
`act`, HIR showed `MethodCall` for `x.act()`, a `Field` inside `Call`
for `(x.act)()` and `Field` for `let f = x.act`. Only the method spelling
matched the query. The [test](../../tests/core/indexing/test_local_calls.py)
checks those capture boundaries, edits between field and function,
and unchanged macro arguments. Revisit the exclusion if the query
starts capturing ordinary field reads.

## Paired runs

Repeat the [cross-file join](GRAPH39.md#go-and-rust) with fresh indexes at
`f9cabd8` and with the field exclusion. Darwin arm64, Python 3.14.4,
tree-sitter 0.27.0, Rust grammar ABI 14. One deterministic comparison
per source snapshot. Same compiler dumps as [cycle 41](RUST41.md).

| Compiler sample | Sites | Matching hints | Wrong hints | Unresolved | Ambiguous | Missing |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Tokio 1.54.1 | 312 | 77 | 5 → 3 | 47 → 49 | 131 | 52 |
| serde_json 1.0.154 float_roundtrip | 36 | 29 | 0 | 0 | 7 | 0 |

Across the sample, precision among unique-name hints rose from 106/111
to 106/109. The two corrected sites in `runtime/task/id.rs:46,59`
lost the wrong field target at `runtime/context.rs:50`. Their actual
function at line 164 remains inside a macro and has no indexed target.

Compare all reference rows ordered by caller path, line, byte column,
name and usage. Check caller symbol, target symbol, kind, resolution
and confidence. Use each crate's `src` as a separate workspace.
Changes were confined to 177 name hints becoming unresolved. No
invocation changed. The five additional crates have no compiler labels.

| Crate | References | Field hints removed | Invocations |
| --- | ---: | ---: | ---: |
| Tokio 1.54.1 | 17,232 | 56 | 144 |
| serde_json 1.0.154 | 3,488 | 0 | 109 |
| bytes 1.12.2 | 1,325 | 1 | 0 |
| hyper 1.12.0 | 5,492 | 72 | 30 |
| http 1.5.0 | 2,341 | 2 | 34 |
| tracing 0.1.44 | 262 | 2 | 0 |
| axum 0.8.9 | 5,529 | 44 | 29 |

## Why conditional guards stay offline

The [probe](compilers/rust_guards.py) checks for a same-named function
token in a macro and a function hint in the conventional file for a
literal top-level `#[cfg(test)] mod`. It separates sites whose file has
the same imported binding under both `#[cfg(test)]` and
`#[cfg(not(test))]`. It does not evaluate conditions, expand macros,
resolve import chains or verify file aliases.

| Build after field exclusion | Paired imports, hits/wrong | Module alone, hits/wrong | Other hints, hits/wrong |
| --- | ---: | ---: | ---: |
| Tokio | 0/2 | 0/1 | 77/0 |
| serde_json | 0/0 | 0/0 | 29/0 |
| Independent library | 0/1 | 1/0 | 1/0 |
| Same library with `--cfg test` | 1/0 | 1/0 | 2/0 |

On Tokio this would suppress all remaining wrong hints, two in
`fs/file.rs` and one in `io/blocking.rs`, with no observed loss.
The [seven-file control](compilers/test_rust_guards.py) compiles
cleanly under both configurations. Its paired import switches from a
macro-wrapped function to the indexed mock, turning the same hint into
a hit. A second file declared behind `#[cfg(test)]` is also included
by an unconditional `#[path]` alias. Removing its hint loses a correct
target in both builds. Next test explicit module paths and re-export
chains against multiple builds before using guards to reject a hint.

Run after [indexing the matching copies](RUST13.md#reproduction).
The control test requires rustc 1.92 for the HIR format.

```sh
python -m research.navigation.compilers.rust_guards "$tokio_root" "$tokio_dump"
python -m research.navigation.compilers.rust_guards "$serde_root" "$float_dump"
python -m pytest -q research/navigation/compilers/test_rust_guards.py
```
