# Cycle 54 · Rust calls on imported structs

**317 of 2,502 eligible calls matched both compiler endpoints**, up
from [295](RUST53.md). All 22 additions crossed files. These are the
first cross-file method matches in the 12-crate replay.

| Measure | Cycle 53 | Cycle 54 |
| --- | ---: | ---: |
| Cross-file methods out of 900 | 0 | 22 |
| All cross-file calls out of 1,088 | 72 | 94 |
| Raw span matches | 19 | 19 |
| Matches after checking declaration prefixes | 295 | 317 |
| Wrong joined trusted endpoints after prefix check | 0 | 0 |

Bytes gained four calls, matchit one and memchr 17. The other nine crates
were unchanged. Of the 22 promotions, 18 were ambiguous and four were
matching hints. The [prefix check](RUST50.md#independent-evidence) was
needed at both declarations for 18 calls and at the target alone for four.
All 2,859 external or indirect controls and 239 sites without source owners
stayed untrusted. The same two unmatched rows in inactive memchr tests
remain outside both scores.

## What resolves

A path can end in a struct and a public or crate-visible inherent method.
The existing module, import, alias and export checks apply. The struct
and implementation must share a file. The method must have a unique
name across the checked inherent blocks. Conditional duplicates block
a match, including competitors with different lifetime arguments.

The first replay accepted structs without parameters. It gained 12 sites,
including `BytesMut::from_vec` at bytes `src/bytes.rs:1142`. Allowing one
unbounded lifetime repeated literally in the implementation header added
ten more, all in memchr. Six select `Iter::new`, including
`src/arch/all/memchr.rs:277`. Four select `CowBytes::new`. Type parameters,
const parameters and specialized implementations remain outside this rule.

## Guard checks and next step

The [compiler fixture](test_rust50.py) runs with and without the `alt`
feature. Three calls match both raw spans, including a public alias and a
single-lifetime struct. A conditional method switches declarations.
An inaccessible inherent method loses to a trait method. For the typed
field `self.item.inspect()`, rustc selects the by-value trait method ahead
of the inherent method taking `&self`. All three controls stay neutral.
The [watch test](../../tests/core/indexing/test_rust_modules.py) compares
ten edits to the target or re-export with forced rebuilds while the caller
stays unchanged.

At base64 `src/engine/general_purpose/decode_suffix.rs:154`,
`DecodeMetadata::new` remains neutral. The caller contains statement
macros including `debug_assert!` at line 20. The index cannot rule out a
macro that injects a local binding. Keep this guard. For typed fields,
next test exact by-value receivers on concrete fields before considering
autoref or dereference. Include the competing trait case above and edits
to field types, aliases and receiver forms.

## Field opportunity estimate

For each of the 900 cross-file method sites, take the bytes before
the one-based identifier column on the same line. A literal suffix
matching `\bself\.\w+\.$` occurs 273 times, including tuple fields.
Searching the compiler target span before its first opening brace
for `\(\s*(?:mut )?self\b` leaves 53 possible by-value calls. Of
these, 39 refer to memchr's `cmpeq` trait method. Only 12 target
headers begin with `pub`, including three `count` and two
`into_owned` calls in memchr. These text filters estimate the size of
a follow-up investigation. They do not prove any receiver binding.

## Reproduce

Repeat the [cycle 50 procedure](RUST50.md#reproduce) with `--sites` on
`60550da` and this revision. Compare each crate's JSONL by the full site
tuple, checking every field. All 5,602 keys agreed on macOS arm64 with
rustc 1.92.0 and Python 3.14.4.

```sh
python -m pytest -q tests/core/indexing/test_rust_modules.py \
    research/engine/test_rust50.py research/navigation/compilers/test_rust_guards.py
```
