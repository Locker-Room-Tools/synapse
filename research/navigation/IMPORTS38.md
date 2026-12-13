# Cycle 38 C · Python package submodules

The [cycle 37 replay](IMPORTS37.md) left four hints each for
`synapse_orient` and `synapse_inspect`. All eight calls through
`from synapse.mcp import tools` now have scoped evidence. The two rows
share some tests. Counts below include candidates and hints beyond the
five displayed for each declaration.

| Changed declaration | Candidates before → after | Direct hints before → after |
| --- | ---: | ---: |
| synapse_orient | 10 → 14 | 4 → 0 |
| synapse_inspect | 2 → 6 | 4 → 0 |
| navigation_repair_reason | 14 → 18 | 0 → 0 |

The depth limit still applied to `navigation_repair_reason`. Other rows
kept their candidate and hint counts. Reproduce with CPython 3.14.4 on a
clean `f01042e` checkout, running the [replay](change_impact.py) from
engine `d5abebe` and then from this branch.

```sh
python -m research.navigation.change_impact /path/to/f01042e --base e6592b5
```

## Structural checks

The resolver follows a direct member call on a submodule imported from
a regular package, including local aliases and relative imports. The
package must leave the child name unbound. Competing indexed paths,
implicit names starting with `__`, package `__getattr__` and recorded
mutations block this step. Both incremental writers track missing and
present paths. [Tests](../../tests/core/indexing/test_python_import_evidence.py)
exercise file creation, deletion, shadowing and restoration.

One unrelated `monkeypatch.setattr("synapse.mcp.workspace._workspace_root", None)`
had blocked all calls in the MCP test file. Literal dotted patches now
veto the final attribute name just like object patches. The veto checks
the import alias, path segments, member and registration factory.
Dynamic patch targets still block the file.

Reindexing the baseline store without force refreshed 316 files and
6,906 symbols under writer 29 and extractor 20. Scoped Python invocations
rose from 5,433 to 5,820. Comparing caller path, line, byte column,
expression and target path, line and name found 387 additions and zero
losses. A clean build returned the same scoped sites and replay output.

| Added scoped calls | Tests | Production | Research |
| --- | ---: | ---: | ---: |
| Submodule members | 218 | 10 | 9 |
| Bare imports in files with dotted patches | 150 | 0 | 0 |

For every addition the AST call at the recorded coordinates matched
a top-level from-import and the target module, declaration name and
line. CPython emitted `LOAD_GLOBAL` or `LOAD_NAME` at each root.
Of 237 submodule calls, 70 used `cli_main` for `main` and three used
`provenance_module` for `provenance`.

This single-repository replay measures structural evidence. Runtime
coverage, arbitrary external patches and unindexed import shadows remain
unknown. Next validate the alias and patch rules on independent reviews.
