# Cycle 6 · TypeScript function calls

On the frozen VS Code base snapshot, cycle 6 recovered both labeled call
sites in every one of the 32 [TypeScript routes](../benchmarks/ts.paths).
The [replay](../benchmarks/CHAINS.md) uses orientation followed by one
inspection for each question. It checks the intermediate function, file
paths, lines, call kind and resolution. Each arm made 64 requests.

| Engine | Path verified | Batch verified | Path tokens | Batch tokens |
| --- | ---: | ---: | ---: | ---: |
| Cycle 5, `83a67ea` | 0/32 | 0/32 | 16,208 | 77,700 |
| Initial proof, `8af3ac8` | 31/32 | 30/32 | 21,950 | 79,197 |
| Parameter scopes, `706d415` | 32/32 | 31/32 | 22,114 | 79,214 |

The initial file-wide shadow check rejected the exported `timeout` in
`common/async.ts:581` because other functions declared parameters with the
same spelling. Restricting parameter shadows to their owning functions
recovered the call from `node/pfs.ts:565`. Ordinary batch inspection still
missed the route from `renderMarkdown` through `renderLabelWithIcons` to
`renderIcon`. Counts include compact arguments and responses under
o200k_base, including failed attempts. These known positive cases informed
development. The results measure evidence availability and leave precision
on unseen code and autonomous task cost open.

## Binding rules

The resolver joins a bare identifier invocation to a unique top-level
function implementation in the same file or a direct named export reached
by an unaliased relative `.js` import. It uses declaration byte offsets,
keeps overload signatures separate from implementations and records
`scoped` at medium confidence. A parameter blocks its region, including
nested closures. Other observed bindings and writes veto the name
throughout the file, even in unrelated scopes. A syntax error, a direct
`eval` call or a `with` statement also prevents promotion.

Only indexed `.ts` targets are eligible for the relative path substitution.
A competing `.js`, `.jsx`, `.tsx` or `.d.ts` sibling blocks it. Integration
checks both the index and the filesystem when evaluating an import, so a
pending create event can already veto the proof. A change to an ignored
sibling alone may need a rebuild to update previously stored edges. File
symlinks cannot supply the new evidence. The rule does not model compiler
options, host-specific path resolution, aliases, re-export chains, type-only
imports or dynamic mutation. Other resolver strategies still apply independently.
The [tests](../../tests/core/indexing/test_typescript_calls.py) exercise
unsupported bindings, export and sibling changes under both writers,
and watch batches with unindexed caller or target edits. Writer 17 and
extractor 11 invalidate the previous fingerprint. Schema 7 stays unchanged.

## Remaining method cases

The [audit](typescript_calls.py) joins the old and new invocation rows on
file, line and byte column and reads the syntax node at each location.
All 6,620 newly scoped calls were bare identifiers targeting functions.
Of these, 2,594 targeted the same file and 4,026 crossed files.
Previous evidence was heuristic for 5,570 sites and ambiguous for 1,050.
These shape checks share the parser grammar and cannot validate runtime
dispatch or every binding.

| Expression | Scoped | Unique name | Ambiguous | Unresolved |
| --- | ---: | ---: | ---: | ---: |
| Bare identifier | 6,674 | 2,609 | 4,921 | 2,032 |
| Member on `this` | 753 | 2,016 | 83 | 66 |
| Other member | 0 | 5,935 | 19,149 | 10,585 |

Of the remaining old scoped bare calls, 13 changed targets. For example,
`browser/ui/dialog/dialog.ts:600` calls the imported `show` declared in
`browser/dom.ts:1638`. The previous target was `Dialog.show`. Preventing
bare method-body calls from using class scope also moved 34 previously
scoped calls to ambiguous. This loses some real nested helpers, including
`browser/dom.ts:2943` calling the constructor-local `getChildren` defined
at line 2922. Another 41 existing scoped bare calls retained their targets.

A next experiment could separate direct nested lexical bindings from
class members. For methods, first label inherited, overridden and
field-backed calls separately. For example, `this._register` in
`browser/broadcast.ts:15` has only a unique-name candidate. Neither that
spelling nor the enclosing class alone proves which implementation runs.

## Reproduction

Use the [chain replay procedure](../benchmarks/CHAINS.md#reproduce) for
the TypeScript snapshot and local grammars. Substitute `83a67ea` for the
previous engine revision. Keep a separate index for each run, then compare
the two databases using the same workspace path.

```sh
export SYNAPSE_NO_IGNORE_BOOTSTRAP=1
root="$d/ts/src/vs/base"
export SYNAPSE_DATA_DIR="$d/old-index"
PYTHONPATH="$d/previous/src:." python -m synapse index "$root" --force
old=$(python -c 'from pathlib import Path; from synapse.core.workspace import db_path; import sys; print(db_path(Path(sys.argv[1])))' "$root")
export SYNAPSE_DATA_DIR="$d/new-index"
python -m synapse index "$root" --force
python -m research.navigation.typescript_calls "$root" "$old"
uv run --offline --frozen --extra dev --with tiktoken==0.14.0 python -m research.benchmarks.chains ts "$root"
```
