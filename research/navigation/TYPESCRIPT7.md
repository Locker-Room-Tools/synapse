# Cycle 7 · TypeScript lexical helpers

The [cycle 6 audit](TYPESCRIPT6.md) identified a missed constructor-local
helper. In VS Code base, `browser/dom.ts:2943` calls `getChildren` from an
arrow function in an `if` block. The declaration at line 2922 and both
recursive sites at lines 2924 and 2927 now have scoped call evidence.

## Frozen comparison

Run the [same two-index procedure](TYPESCRIPT6.md#reproduction) with
`105fa8b` as the previous engine and `a9d3a01` for the new index. Run the
[audit](typescript_calls.py) from the checkout containing this report.
The 54,823 TypeScript invocation sites include 16,236 bare calls.
Scoped bare calls rose from 6,674 to 8,685. All previous scoped sites
retained their targets. No member invocation gained scoped resolution.

| Newly scoped target | Calls in test/ | Other calls | Total |
| --- | ---: | ---: | ---: |
| Function in a containing statement block | 1,760 | 149 | 1,909 |
| Same-file direct export | 0 | 4 | 4 |
| Relative named import | 80 | 18 | 98 |

Of these 2,011 sites, 1,746 had a unique-name candidate and 265 were
ambiguous. The audit checks each newly scoped local declaration's syntax
parent and rejects block targets whose block excludes the call. It shares
the extraction grammar and cannot validate runtime binding. Most gains
come from tests. The [32 existing routes](../benchmarks/CHAINS.md) still
score 32/32 for path and 31/32 for batch across 64 requests each. Costs
were 22,118 and 79,218 tokens respectively. These routes do not directly
measure the newly covered helpers.

## What qualifies

A bare invocation uses the closest containing statement block with a
direct function declaration for that name. Calls before the declaration,
closures and recursion qualify. Multiple implementations or a competing
direct `let` or `const` block an outer target too. Parameters veto calls
within their owning scope. Other observed bindings and writes still
conservatively veto the name file-wide. Direct namespace members do not
supply nested targets. The proof assumes lexical TypeScript semantics
and does not model legacy script hoisting or generated code.

The first pilot lost `common/async.ts:696` because `const next` at line
1066 in an unrelated method blocked `sequence.next` at line 687.
Restricting direct lexical declarations to their blocks recovered this
call and enabled previously blocked module targets. The TypeScript and
TSX query now keeps bare calls out of class-member narrowing and prevents
`this.run()` from resolving to a nested function. The new positive binding
rule covers TypeScript only. The [regressions](../../tests/core/indexing/test_typescript_nested.py)
include these name collisions, block boundaries, shadowing, mutation and
watch updates. Writer 18 and extractor 12 invalidate the previous index.
Schema 7 stays unchanged.

## Method labels for the next experiment

The following cases were checked against declarations in the same pinned
VS Code tree. Labels describe source evidence, with no runtime traces.

| Case | Site under src/vs/base | Observed resolution and witness |
| --- | --- | --- |
| Direct private method | `browser/ui/countBadge/countBadge.ts:51` | Scoped to `CountBadge.render` at 73 |
| Inherited method | `browser/broadcast.ts:15` | Unique-name candidate `Disposable._register` at `common/lifecycle.ts:551`. The named import and extends clause are at 9 and 11. |
| Overridable method | `browser/ui/tree/asyncDataTree.ts:1093` | Scoped to `AsyncDataTree.render` at 1376. The subclass at 1584 overrides it at 1665. |
| Callable field | `browser/dom.ts:431` | Unique-name candidate `_runner` at 411. The constructor assigns the supplied callback at 416. |
| Explicit base call | `browser/ui/grid/grid.ts:859` | Ambiguous. `SerializableGrid` extends `Grid` at 783 and calls `super.layout` inside the override at 858. The base method is at 338. |

Start with explicit `super` and a single local class declaration. Check
for shadowed base names, computed members, mixins, accessors and static
versus instance methods before promoting a target. A `this` call can
reach an override even when the base declaration is known.

## Integration follow-up

A parameter also hid a helper declared in a deeper block of its body.
The final resolver compares the nearest block with the parameter's own
body. A deeper declaration wins only within that block. The same-body
collision remains ambiguous. The test also exercises a closure and an
inner function whose own parameter hides the helper. The frozen audit
retained the same 2,011 newly scoped sites and all previous scoped targets.
