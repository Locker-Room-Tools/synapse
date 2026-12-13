# Cycle 51 · Rust file modules and nested callers

**120 of 2,502** eligible calls matched both compiler endpoints after
the [cycle 50 prefix check](RUST50.md), up from 66. Across files the
score rose from zero to **54 of 1,088**. All 54 target free functions,
out of 188 eligible cross-file free function calls. No joined trusted
row chose a different caller or target. None of the 2,859 external or
indirect controls or 239 sites without source owners were trusted.

| Crate | Eligible cross-file additions | Example target |
| --- | ---: | --- |
| base64 | 2 | decode_suffix |
| bytes | 19 | panic_advance |
| matchit | 2 | denormalize_params |
| memchr | 13 | search_slice_with_raw |
| ryu | 18 | pow5bits |

The other seven crates gained no trusted rows. Raw declaration span
matches stayed at **16 of 120**. Of the 54 additions, 52 needed leading
comments or attributes stripped at both endpoints, one at the caller
and one at the target. All ends matched. The two unmatched trusted rows
from inactive tests in memchr remain outside both scores.

## What changed

The index checks explicit file modules from one conventional ancestral
`lib.rs` or `main.rs`. Both caller and target must follow literal
`mod` declarations to a single file at every step. It can follow
`crate`, `super`, `self`, a declared child or a top-level explicit
`use` path including groups and aliases. At base64
`src/engine/general_purpose/decode.rs:112:27` the call
`super::decode_suffix::decode_suffix` reaches the sibling module's
function. These proofs produce scoped invocations.

Block functions now own their references. At base64
`src/engine/mod.rs:120:32` and line 207 the caller is `inner`.
At bytes `src/bytes_mut.rs:1336,1338` it is `put_reuse_allocation`.
All four previously mismatched hints now match both compiler endpoints
and remain neutral. An untyped receiver inside a nested function cannot
select its enclosing method by name alone, as in matchit
`src/params.rs:124:17`.

Of 5,602 JSONL records, 136 changed. Of the new trusted edges, 50 were
matching hints and four were ambiguous. The 66 previously trusted
joined rows and two reverse extras were unchanged. Eight matching
same-file hints in hashbrown became ambiguous with the new nested
declarations. The 311 misleading external hints remain neutral.

## Limits and checks

The proof skips ambiguous roots, ignored alternatives, parse errors,
conditional module edges, local shadows, unsupported imports and paths
through files containing top-level module path overrides. It checks
caller and target attributes and excludes closure and async block
owners. It has no Cargo target selection, general macro expansion,
re-export following, inline module traversal or receiver inference.
Unobserved alternate mounts elsewhere in a project remain outside
the model. It does not evaluate arbitrary build configurations.

The batch reuses parsed modules and verifies unchanged dependency
content hashes against the index. Files over 4 MiB cannot supply this
cross-file proof. Consulted paths, including missing alternatives,
participate in watch invalidation. The [incremental tests](../../tests/core/indexing/test_rust_modules.py)
compare trusted rows with forced rebuilds across eight edits and check
a pending target update. A [compiler fixture](test_rust50.py) builds
twice with different feature flags. The guarded import changes targets,
while the index trusts only the same three unguarded sites in both
builds, including one nested caller.

## Reproduce

Repeat the [cycle 50 procedure](RUST50.md#reproduce) on baseline
`7dd7920` and this revision, using the same cached sources, toolchain
and flags. Use `--sites` and join each crate's JSONL by the full site
tuple. Compare both endpoint checks and count unmatched extras
separately. This run used rustc 1.92.0 on macOS arm64 and Python 3.14.4.
Run the additional controls with the Rust grammar installed.

```sh
python -m pytest -q tests/core/indexing/test_rust_modules.py \
    research/engine/test_rust50.py research/navigation/compilers/test_rust_guards.py
```

Next measure explicit re-exports with competing definitions across
multiple feature builds. Track the cost of revisiting users of large
root modules on body-only edits before widening the graph.
