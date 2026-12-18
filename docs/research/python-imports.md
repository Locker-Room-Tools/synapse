---
title: Python import evidence
---
# Python import evidence

The offline prototype traces direct Python calls through explicit local imports. It reads a Synapse SQLite index in read-only mode and compares existing invocation rows against declarations found by Python's AST and symbol table. It emits JSON with source locations, existing resolution labels, and proposed declaration locations. The source files are parsed without importing or executing them.

## Reproduce the comparison

Run from the repository root with a Python 3.12+ development environment and an already indexed workspace. The experiment checks indexed hashes against the parsed source files so changed source cannot silently enter the comparison.

```sh
workspace="$PWD/.ai/corpus"
index="$(.venv/bin/python -c 'from pathlib import Path; import sys; from synapse.core.workspace import db_path; print(db_path(Path(sys.argv[1]).resolve()))' "$workspace")"
.venv/bin/python research/python_imports.py --workspace "$workspace" --source-root src --index "$index"
.venv/bin/python -m pytest -q research/test_python_imports.py
```

`.ai/corpus` was an indexed snapshot of commit `b6ee279`. Use the path to an indexed checkout of that commit to repeat the measurement.

## Results on Synapse production Python

The fixed snapshot had 79 parsed modules and 4,825 indexed invocation rows under `src`. All 513 AST proposals matched both an invocation location and an indexed declaration.

| Existing resolution | Invocation rows | Proposals | Result |
|---|---:|---:|---|
| Unique name | 2,047 | 485 | Same target with an explicit import path |
| Ambiguous | 76 | 15 | Target supplied |
| Unresolved | 2,456 | 3 | Target supplied through aliased re-exports |
| Scoped | 11 | 10 | Different target backed by the explicit import |
| Exact | 235 | 0 | No candidate matched |
| **Total** | **4,825** | **513** | |

- In `src/synapse/mcp/tools.py:171`, `synapse_orient` invokes the `orient_workspace` name imported from `synapse.core.navigation`. That package re-exports it from `navigation/orient.py:418`. The current edge has `unique-name` resolution and already points to that declaration.
- The three unresolved calls invoke `get_file_scoped_container_types` at `indexing/parser.py:373` and `get_reference_syntax` at lines 782 and 1018. Their aliases resolve to functions in `languages/registry.py`.
- The 10 scoped disagreements are two calls apiece of `upsert_file`, `replace_symbols_for_file`, `add_relations_for_file`, `remove_files`, and `set_meta` in `index/symbol_index.py`. The baseline rows point at the same-named `SymbolIndex` methods. The bare global names in those method bodies instead refer to the explicit imports from `index/writes.py`. For example, the calls at lines 72 and 75 both resolve to `writes.py:58`.

The measurements report agreement and coverage for one codebase. Precision on unseen Python projects remains unmeasured.

## Scope and limits

The prototype accepts one explicit source root with regular packages. It follows absolute or relative named imports, module aliases, and chains of up to 16 simple re-export bindings. Calls can occur in module statements, top-level function bodies, or methods of top-level classes. Module-level calls must follow their import. Python's symbol table screens out lexical shadows within function bodies.

The test fixtures cover parameters, later assignments, deletions, captures, exception targets, function-local and conditional imports, star imports, duplicate module paths, unrelated modules, explicit attribute writes, dynamic lookup forms, decorators, and cyclic re-exports. The prototype abstains on those cases when they affect candidate evidence. Nested bodies, comprehensions, lambdas, namespace packages, implicit submodule imports, import hooks, and general monkey patching remain outside the experiment. The assumption is ordinary import behavior within the declared source root.

## Intermediate guard at `5f75811`

The production change removes the incorrect class-scope fallback for bare calls
in Python method bodies. The same 174 files were force-indexed with the new
writer. Comparing all 12,727 invocation locations across production and tests
found exactly ten changes. The five pairs above became ambiguous and lost
their erroneous recursive targets. No import proposal is promoted automatically.
Explicit receiver calls and function recursion remain covered by regression tests,
along with defaults evaluated in the enclosing class.

## Indexed import evidence

The production resolver now uses explicit local bindings before generic resolution.
It accepts regular packages under the workspace root or `src/`. It skips import
proofs for modules over 1,000,000 bytes, unsupported encodings and syntax the
running Python cannot parse. The ordinary Tree-sitter results remain available.

On the same 174-file snapshot, comparing the intermediate guard with the new
writer preserved all 12,727 invocation locations. The following rows became
`scoped` with medium confidence.

| Area | Previously unique by name | Previously ambiguous | Previously unresolved |
| --- | ---: | ---: | ---: |
| Production | 485 | 25 | 3 |
| Tests | 1,396 | 78 | 5 |

All 1,881 existing targets in these rows stayed the same. The remaining 111
gained targets. No previously selected target was replaced or removed in this
comparison. A separate upgrade from the previous schema verified that all ten
calls in `symbol_index.py` now point to `index/writes.py`. Counts measure
changes in stored evidence. They do not establish precision on other projects.

[Parity tests](../../tests/core/indexing/test_python_import_evidence.py) compare
incremental indexing and watch with a clean rebuild after retargeting a
re-export, changing an alias, introducing a shadow or competing module, adding
or removing a mutation, forming a cycle, moving a declaration and changing ignores.
The dependency records include absent candidates and parent packages. Runtime
patches and imports outside the indexed roots remain limitations.
