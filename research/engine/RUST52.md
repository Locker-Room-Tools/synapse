# Cycle 52 · Rust inherent calls and public exports

**263 of 2,502** eligible calls matched both compiler endpoints after the
[cycle 50 prefix check](RUST50.md), up from [120](RUST51.md). This adds
125 same-file methods and 18 cross-file free functions. Three of the
18 follow explicit public exports. All 143 changes were promotions,
100 from matching hints and 43 from ambiguous references.

| Crate | New same-file methods | New cross-file functions | Via public exports |
| --- | ---: | ---: | ---: |
| base64 | 1 | 1 | 0 |
| bytes | 14 | 6 | 0 |
| hashbrown | 49 | 2 | 0 |
| httparse | 5 | 0 | 0 |
| memchr | 15 | 9 | 3 |
| slab | 4 | 0 | 0 |
| smallvec | 37 | 0 | 0 |
| Total | 125 | 18 | 3 |

The other five crates were unchanged. Same-file method coverage reached
125/1,164. Cross-file coverage reached 72/1,088, all among 188 free
functions. No joined trusted row chose a different caller or target.
The 2,859 external or indirect controls and 239 sites without source
owners stayed untrusted. The two unmatched trusted rows in inactive
memchr tests remain outside both scores.

Raw spans matched at **19 of 263** trusted sites. Of the 143 additions,
three matched both raw spans, 129 needed a checked prefix at both
declarations, six at the caller and five at the target. All ends matched.

## What changed

The index can link a call within one top-level inherent implementation
of a local struct or enum. At bytes `src/bytes.rs:374:53`, `slice` calls
`self.len()`. At base64 `src/alphabet.rs:124:18`, `new` calls
`Self::from_str_unchecked`. The replay added 116 calls through `self`
and nine through `Self`. A dotted call needs the same receiver form on
both sides, by value, shared reference or mutable reference. The check
skips trait implementations, aliases, split implementations, typed
receivers and competing or conditional method declarations.

A caller can follow up to eight explicit `pub use` or `pub(crate) use`
steps to a free function in another file. Each hop uses the existing
file module and dependency checks. Bare export paths require a declared
child at the crate root. Grouped imports such as `core::mem::{self, size_of}`
now reserve the module name without blocking the whole file. A module
may expose a value of its own name. In memchr, `mod memchr` coexists
with the re-export of `memchr::memchr`. Calls in
`src/arch/all/packedpair/mod.rs:77:18` and `src/memmem/searcher.rs:308:12`
reach that function. Line 504 of the latter file reaches `memrchr`.

These checks still require one conventional crate root and a verified
path to the caller. They do not model general macro expansion, Cargo
configuration, trait selection, visibility checking or arbitrary receiver
types. The three public export gains come from one crate. Next test
separate implementation blocks and module aliases on a wider sample,
keeping trait competitors and multiple feature builds as controls.

## Verification

The [compiler fixture](test_rust50.py) builds with and without the
`alt` feature. A conditional export changes files and a conditional
method changes declarations. A shared receiver selects a trait method
ahead of a mutable inherent method. All three sites stay neutral, as do
a callback shadow and a type alias. Both builds trust only the explicit
alias and two unconditional inherent calls.

The [watch tests](../../tests/core/indexing/test_rust_modules.py)
compare 11 edits to a two-hop export chain and five edits to a method
against forced rebuilds. They include missing and removed destinations,
a cycle, competing aliases, visibility and receiver changes. The export
test checks unresolved rows as well as successful calls.

Repeat the [cycle 50 procedure](RUST50.md#reproduce) with `--sites` on
cycle 51 (`96f82e6`) and this revision. Join each crate's JSONL by the
full site tuple and compare all fields. The 5,602 keys were identical.
This run used rustc 1.92.0 on macOS arm64 and Python 3.14.4.

```sh
python -m pytest -q tests/core/indexing/test_rust_modules.py \
    research/engine/test_rust50.py research/navigation/compilers/test_rust_guards.py
```
