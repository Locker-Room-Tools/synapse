# Cycle 55 · Rust calls on concrete fields

**319 of 2,502 eligible calls matched both compiler endpoints**, up
from [317](RUST54.md). Two ambiguous sites in memchr became scoped
calls to `Iter::count` at `src/arch/generic/memchr.rs:1064`.
At `src/arch/all/memchr.rs:323`, the field type uses a module alias.
At `src/memchr.rs:328`, it uses a crate-qualified path. Both callers
implement `Iterator`. Both new matches needed the
[declaration prefix check](RUST50.md#independent-evidence) at each end.

| Measure | Cycle 54 | Cycle 55 |
| --- | ---: | ---: |
| Cross-file methods out of 900 | 22 | 24 |
| All cross-file calls out of 1,088 | 94 | 96 |
| Raw span matches | 19 | 19 |
| Wrong joined trusted endpoints after prefix check | 0 | 0 |

All 2,859 external or indirect controls and 239 sites without source
owners stayed untrusted. The same two unmatched rows in inactive
memchr tests remain outside both scores.

## Dispatch and controls

For `self.field.method()`, require a named field on the local struct
and a concrete type path through the existing module resolver. Only
lifetime parameters are allowed on the enclosing struct and impl.
Both methods must take ownership of `self`. The destination must be
a unique public or crate-visible inherent method in another file.
A free function at a similar module path cannot satisfy a field call.

The [rustc fixture](test_rust50.py) confirms that an inherent method
taking ownership wins over a trait method with the same receiver.
When the inherent method takes a reference instead, rustc picks the
by-value trait method and the index stays neutral. A conditional field
switches targets between the two builds and stays neutral in both.
The [watch test](../../tests/core/indexing/test_rust_modules.py)
compares eleven edits with clean builds, including changes to the
receiver, visibility, re-export, field type and field attributes.

## Remaining gaps

Of [53 possible by-value calls](RUST54.md#field-opportunity-estimate),
39 target a trait's `cmpeq`. The third `self.it.count` call at
`src/arch/aarch64/neon/memchr.rs:358` crosses a conditional module
at `src/arch/mod.rs:11`. Keep that guard.

Applying the same text filter to untrusted same-file methods gave
82 field-shaped sites. Just five had by-value targets. Two use tuple
fields, two have conditional callers and one calls a generic iterator
helper. Instead, next test generic wrappers on hashbrown's four
cross-file sites in `src/set.rs` at lines 2441, 2470, 2507 and 2532.
Their `inner` fields explicitly name `map::OccupiedEntry` or
`map::VacantEntry`. Require evidence that the implementation covers
the field's type arguments. Include specialized implementations and
shadowed type parameters as controls.

## Reproduce

Run the [cycle 50 procedure](RUST50.md#reproduce) with `--sites` on
`ce0f0c0` and this revision. Compare each crate's JSONL by the full site
tuple and verify all fields. The 5,602 keys agreed on macOS arm64 with
rustc 1.92.0 and Python 3.14.4. Only the two rows above changed.

```sh
python -m pytest -q tests/core/indexing/test_rust_modules.py \
    research/engine/test_rust50.py research/navigation/compilers/test_rust_guards.py
```
