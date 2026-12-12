# Cycle 9 · Imported TypeScript base classes

The pinned VS Code base snapshot has 115 explicit `super.method()` calls.
Scoped targets rose from 32 to 91. All 59 gains were ambiguous calls
through direct imports. They span 31 caller files and reach 23 methods
in eight files. One call was in a test. Across 54,823 TypeScript
invocations, no other target or resolution changed.

The [cycle 8 example](TYPESCRIPT8.md) now resolves. In `browser/touch.ts`,
`Gesture` extends `Disposable` at line 69 through the named import at 10.
Its `super.dispose()` at 149 reaches `common/lifecycle.ts:542`. There
were 25 gains for that implementation alone.

## Evidence and invalidation

An unaliased relative named import ending in `.js` must select an indexed
`.ts` module with a unique, directly exported class. The resolver applies
the [module checks](TYPESCRIPT6.md#binding-rules) and the same method
checks as for local bases. It separates static and instance calls, accepts
protected implementations and rejects private methods, ambiguous members,
re-exports, competing paths and observed mutations of the base.

An export or visibility edit can leave every declaration ID unchanged.
Both writers use indexed import paths to narrow the method callers that
need another look. The [fixtures](../../tests/core/indexing/test_typescript_super.py)
exercise modifier edits, competing siblings without declarations, removal,
restoration and pending target changes. An ignored sibling edit alone can
still require a rebuild. Writer 20 and extractor 14 invalidate old evidence
once, retaining schema 7.

## Replay and scope

Follow the [two-index procedure](TYPESCRIPT6.md#reproduction) with
`db15689` and `f682999`, using the [updated audit](typescript_calls.py)
from this checkout. The baseline reused the existing cycle 8 index. The
new build used a separate index and a forced scan. Both SQLite integrity
checks passed. The corpus was VS Code `3677fc95`, directory `src/vs/base`,
on Apple M4 with Python 3.14.4, tree-sitter 0.27.0 and language pack 1.28.1.

The audit checks the import path and name, direct export, receiver, base
identifier, method name, visibility and static modifier at each new site.
It shares the grammar with the indexer. Dynamic mutations and compiler
module resolution remain outside this structural check. One [fixed replay](../benchmarks/CHAINS.md)
retained 32/32 path and 31/32 batch results, with 22,118 and 79,218 tokens
respectively over 64 requests per arm. Those routes test functions.

Of the 24 remaining ambiguous calls, `browser/ui/scrollbar/scrollableElement.ts:333`
calls `super.dispose()` from `AbstractScrollableElement`. Its direct base
`Widget` inherits from `Disposable` in `browser/ui/widget.ts:12`.
Next, test one more inheritance hop against intermediate overrides,
fields, accessors and edits to any module along the route.
