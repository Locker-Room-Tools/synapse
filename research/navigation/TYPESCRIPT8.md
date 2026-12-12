# Cycle 8 · Explicit TypeScript base calls

In the pinned VS Code base snapshot, 32 of 115 direct `super.method()`
calls now have scoped evidence. All 32 were ambiguous. They point to 23
methods across 11 files, all outside `test/`. The remaining 83 calls
stay ambiguous. Across 54,823 TypeScript invocations no other resolution
or target changed.

The [cycle 7 label](TYPESCRIPT7.md#method-labels-for-the-next-experiment)
at `browser/ui/grid/grid.ts:859` now reaches `Grid.layout` at line 338.
In `common/event.ts`, calls at 1571 and 1578 target `Emitter.fire` at
1411, while the call at 1613 reaches `PauseableEmitter.fire` at 1584.
They have the same spelling and different direct bases.

## Binding and invalidation

Both classes must be top-level TypeScript declarations in the same file.
The derived class must name a single earlier base by identifier. A
competing value binding or observed assignment to the base blocks the
proof. A method body can call through an arrow. A nested object method
has its own receiver. Instance and static calls use separate member sets.
Overload signatures cannot supply the target. The resolver requires one
indexed implementation and rejects accessors, fields and private methods.
Computed or quoted base members veto the entire base conservatively.

The rule skips imported bases, mixins, transitive lookup and class
expressions. It cannot account for runtime prototype changes through
aliases or other dynamic code. Calls on `this` retain their existing
behavior. Writer 19 and extractor 13 invalidate old evidence without a
schema change. The [tests](../../tests/core/indexing/test_typescript_super.py)
include watch updates that change only the base name, the static modifier
or a computed shadow, followed by restoration of the original method.

## Reproduction and limits

Use the [two-index procedure](TYPESCRIPT6.md#reproduction) with `53ce918`
and `5027684`, running the [audit](typescript_calls.py) from the checkout
containing this report. For each newly scoped base call, the audit checks
the file, explicit receiver, extends identifier, method name and static
modifier against the target. The audit shares the parser grammar. It
measures structural evidence and cannot verify runtime dispatch.

The [fixed replay](../benchmarks/CHAINS.md) retained 32/32 path and 31/32
batch results at 22,118 and 79,218 tokens respectively, with 64 requests
per arm. Those function routes do not directly exercise base methods.

Next, test direct named imports against re-exports, competing module files
and watch changes. In `browser/touch.ts`, `Gesture` extends `Disposable`
at line 69 via the import at 10. Its `super.dispose()` at 149 remains
ambiguous. The exported class and method are in `common/lifecycle.ts`
at 526 and 542.
