# Cycle 53 · Rust split implementations and module aliases

**295 of 2,502 eligible calls matched both compiler endpoints**, up
from [263](RUST52.md). All 32 additions were same-file calls naming a
concrete struct. Nine came from bytes, six from hashbrown and 17 from
memchr. The other nine crates were unchanged. Split implementations
and module aliases alone left all 5,602 JSONL records unchanged.
The two-build fixture below exercises those cases directly.

| Measure | Cycle 52 | Cycle 53 |
| --- | ---: | ---: |
| Raw span matches | 19 | 19 |
| Matches after checking declaration prefixes | 263 | 295 |
| Same-file method matches out of 1,164 | 125 | 157 |
| Cross-file matches out of 1,088 | 72 | 72 |
| Wrong joined trusted endpoints after prefix check | 0 | 0 |

All 32 promotions needed the [prefix check](RUST50.md#independent-evidence)
at one or both declarations. Of these, 24 needed it at both, four at the
caller and four at the target. Previously 23 were ambiguous and nine
were matching hints. The 2,859 external or indirect controls and 239
sites without source owners stayed untrusted. The same two unmatched
rows in inactive memchr tests remain outside both scores.

## Evidence and limits

A local unshadowed non-generic struct can now qualify an inherent call.
At bytes `src/bytes_mut.rs:186:19`, `BytesMut::with_capacity(0)` resolves
to the local method. At memchr `src/arch/all/packedpair/mod.rs:46`,
`Finder::with_pair` and `Pair::new` select different local owners.
Generic struct names, enum variants and type aliases remain outside
this rule.

Top-level inherent blocks in one file share methods when their type,
generic parameters and constraints match textually. A duplicate name
in that group blocks a match, including conditional competitors. Dotted
calls still require matching receiver forms. Grouped `self` imports
can qualify paths, and file-module paths may pass through a public
alias before the final function. Each alias consumes a step in the same
eight-export limit. Bare imports require a declared root child in the
crate root. The index does not evaluate Cargo features, expand macros
or select trait implementations.

The [rustc fixture](test_rust50.py) builds with and without `alt`.
In both builds, two split calls, one explicit struct call and one
grouped import through a public alias match exactly. The compiler
switches both the conditional method and the module target. Neither
call becomes trusted. A trait method on a shared receiver beats the
mutable inherent method, and a local import shadows the struct name.
Both controls stay neutral. The [watch tests](../../tests/core/indexing/test_rust_modules.py)
compare seven implementation edits and eight alias edits against forced
rebuilds, including duplicate declarations, a cycle and missing targets.

## Reproduce and next step

Repeat the [cycle 50 procedure](RUST50.md#reproduce) with `--sites` on
`5f50f92` and this revision. Join each crate's JSONL on the full site
tuple and compare every field. The site sets were identical on macOS
arm64 with rustc 1.92.0 and Python 3.14.4.

```sh
python -m pytest -q tests/core/indexing/test_rust_modules.py \
    research/engine/test_rust50.py research/navigation/compilers/test_rust_guards.py
```

Next measure explicit imported struct paths such as `api::Type::new`
against cross-file method sites. Keep generic specializations, shadowed
imports and conditional exports as controls, and check that target edits
invalidate the unmodified caller.
