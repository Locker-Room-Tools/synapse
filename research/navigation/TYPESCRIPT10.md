# Cycle 10 · One inherited TypeScript method

On VS Code `3677fc95`, directory `src/vs/base`, scoped targets rose from
**91 to 96 of 115** explicit `super.method()` calls. All five gains were
previously ambiguous. The other 54,818 TypeScript invocation sites had
identical resolution and target IDs. Both databases passed integrity
checks. These are structural matches. The replay does not test runtime
dispatch or a TypeScript compiler.

## Source checks

I checked each changed call against its class, the intermediate class,
the declaration and the named imports. Paths in the first column are
relative to `browser/ui/`. All five are instance calls.

| Caller | Intermediate base | Method reached |
| --- | --- | --- |
| `dropdown/dropdown.ts:148` | `ActionRunner` in `common/actions.ts:181` | `Disposable.dispose` in `common/lifecycle.ts:542` |
| `inputbox/inputBox.ts:680` | `Widget` in `browser/ui/widget.ts:12` | `Disposable.dispose` at 542 |
| `scrollbar/scrollableElement.ts:333` | `Widget` at 12 | `Disposable.dispose` at 542 |
| `menu/menu.ts:1069` | `BaseMenuActionViewItem` in the same file at 477 | `BaseActionViewItem.dispose` in `browser/ui/actionbar/actionViewItems.ts:277` |
| `tree/objectTree.ts:312` | `ObjectTree` in the same file at 38 | `AbstractTree.updateOptions` in `browser/ui/tree/abstractTree.ts:2974` |

The resolver checks the immediate base first. A slot can be absent, have
a usable body or block further lookup. A field, parameter property,
accessor, private method, bodyless signature or duplicate prevents fallback
in its static or instance slot. A computed key, decorator or static block
can veto the whole class. A second lookup uses only the next base's own
members. Both hops use the [cycle 9 import checks](TYPESCRIPT9.md).
Dynamic writes, alias tracking beyond those checks and compiler-specific
module resolution remain outside this model.

## Invalidation and cost

Both writers store consulted module paths alongside reference updates.
Paths include a missing module or one with a competing sibling. A change
to a sibling maps back to the same `.ts` path. A changed intermediate can
therefore remove, redirect or restore a target even when every declaration
ID stays fixed. The previous name filter missed this case when the
intermediate declared no matching method. Schema 7 already indexes
`dep:path` in the historically named `python_import_facts` table. Keys
include the file extension. Writer 21 and extractor 15 trigger one rebuild.

On the base subset, 35 callers stored 42 path dependencies. For each file
below I alternated appending a comment and reverting it twice. Counts
include distinct files parsed during reconciliation, excluding the initial
parse of the edited file. Times are medians of four synchronous batches.

| Edited file | Files parsed before → after | Wall ms before → after |
| --- | ---: | ---: |
| `browser/ui/widget.ts` | 0 → 8 | 19 → 112 |
| `common/lifecycle.ts` | 197 → 197 | 3,083 → 2,788 |
| `browser/ui/list/listWidget.ts` | 22 → 18 | 1,015 → 727 |
| `common/actions.ts` | 25 → 25 | 371 → 346 |

The Widget cost comes from two newly tracked callers and the other
modules needed to resolve their calls. The writer cannot distinguish a
comment edit from changing the base or adding a blocking member by looking
at the old and new declaration IDs alone. A follow-up could compare a
compact class summary before invalidating those callers. Measure the cost
of computing and storing it against the frequency of intermediate edits.

The [base + editor replay](../engine/burst.py) used 1,447 files. Of these,
1,434 were TypeScript. The new seed held 169 dependencies across 134
callers, covering 35 distinct input paths. Its total size grew by 28 KiB.
In a separate in-memory SQLite replay, replacing all 1,434 dependency sets
took 4 ms of CPU and querying every file plus the missing targets took
8 ms (medians of 21 passes). This isolates the SQL operations, excluding
parsing, disk I/O, foreign key checks and transaction commits.

| Body edit replay | One file before → after | Four files before → after |
| --- | ---: | ---: |
| Wall ms, with digest checks between batches | 162 → 189 | 240 → 214 |
| CPU ms | 156 → 172 | 214 → 175 |
| Peak RSS, decimal MB | 57.0 → 54.8 | 57.1 → 56.2 |
| Wall ms, repeat without checks | 159 → 157 | 232 → 202 |
| CPU ms, repeat without checks | 148 → 150 | 208 → 192 |

Two fresh processes per revision ran in A B B A order. Each applied
one edit and revert, then four edits and revert. All 16 graph and map
digests matched their own seeds. The repeat used B A A B order and two
rounds per process. Timings exclude the checks. The host was shared and
the observations correlated. One forced base build per arm took 6.53 and
7.28 seconds, with peak RSS of 132.9 and 128.5 MB. Neither the cold
sample nor the mixed one-file results establish a speed change.

## Reproduction

Use the [two-index procedure](TYPESCRIPT6.md#reproduction) with
`b81ec61` and `afba1a5`, separate data directories and the same base
snapshot. Use this comparison in place of the older direct-base audit,
which requires the immediate base to declare the implementation. For
each database read the rows below, key them by the first three columns,
check identical keys and compare the final two values. Use the
[cycle 9 counts](TYPESCRIPT9.md) and check the receiver at every changed
location. For watch, create a fresh seed per revision with the
[burst procedure](../engine/CYCLE9.md#reproduce).

```sql
SELECT from_file_path, start_line, start_byte_col, resolution, to_symbol_id
FROM relations
WHERE usage_kind = 'invocation' AND from_file_path LIKE '%.ts'
ORDER BY 1, 2, 3;
```

The [fixtures](../../tests/core/indexing/test_typescript_super.py)
exercise all four local and imported hop combinations, member barriers,
cycles, depth limits, missing and competing paths, pending changes,
override insertion, removal, restoration and a forced rebuild. Nineteen
explicit calls remain ambiguous. Nine are in `browser/ui/tree/abstractTree.ts`
on `List` methods. Inspect the class-wide vetoes on that direct base
before considering a third hop.
