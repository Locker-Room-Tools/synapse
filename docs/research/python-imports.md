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

## Runtime guard

The production change removes the incorrect class-scope fallback for bare calls
in Python method bodies. The same 174 files were force-indexed with the new
writer. Comparing all 12,727 invocation locations across production and tests
found exactly ten changes. The five pairs above became ambiguous and lost
their erroneous recursive targets. No import proposal is promoted automatically.
Explicit receiver calls and function recursion remain covered by regression tests,
along with defaults evaluated in the enclosing class.

## Runtime follow-up

A production implementation needs import identity and package re-export evidence as part of reference resolution. Explicit import evidence should run before generic scoped name matching for a bare Python call when the binding and destination are established. Otherwise, existing resolution and receiver rules still apply. The experiment does not change relation labels or navigation coverage claims.

The current watch path discovers dependent files by changed symbol names and stored reference names. An edit that leaves a re-export alias intact while changing its target can change the caller edge without touching the caller or any symbol with the caller's spelling. Invalidation needs a dependency on each consulted module and export, including absent or conflicting paths that could become valid. Verify parity between full indexing and watch batches for add, retarget, shadow, move, delete, cycles, and same-named alternatives before promoting the resulting edges. Independently audit proposals on fixtures and additional repositories before treating this evidence as trusted by centrality.
