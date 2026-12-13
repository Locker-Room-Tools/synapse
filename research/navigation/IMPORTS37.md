# Cycle 37 A · Python imports in review evidence

Replayed [cycle 36 C](../engine/CYCLE36.md) with CPython 3.14.4 on a
clean checkout of `f01042e` using the engine at `b7c100c`, then with this
change. The [same replay](change_impact.py) counted distinct test candidates
and direct unverified hints, including those omitted from the display.

| Changed declaration | Candidates before → after | Hints before → after |
| --- | ---: | ---: |
| synapse_orient | 0 → 10 | 14 → 4 |
| synapse_inspect | 0 → 2 | 6 → 4 |
| navigation_repair_reason | 0 → 14 | 6 → 0 |

The other three production rows matched cycle 36. The depth limit still
applied to `navigation_repair_reason`. Thirteen direct `synapse_orient`
calls in ten tests now resolve as scoped. The four remaining test hints
use `from synapse.mcp import tools` and call through that submodule.

Two checks had blocked the direct imports. The target uses a registration
decorator and the callers patch unrelated attributes. An imported factory
must define and return one undecorated synchronous inner function whose
single parameter is returned unchanged after optional call statements.
The index follows the factory import and records its dependencies. In files
with literal attribute patches only bare direct imports can qualify.
A patch matching the local alias, imported name, package path or factory
blocks that evidence. Dynamic names still block the file.

Reindexing the baseline store without force refreshed all 316 files
(6,906 symbols) under writer 28 and extractor 19. Comparing invocation
sites by file, line, byte column and target added 384 scoped sites
(382 tests, two research) and lost none. All 384 matched a CPython
`LOAD_GLOBAL` or `LOAD_NAME` at the recorded coordinates, an explicit
top-level import and a target declaration at the recorded path and line.
None used a renamed import. The [fixtures](../../tests/core/indexing/test_python_import_evidence.py)
cover aliases, shadowing, replacement decorators and both incremental writers.

These are structural checks. They cannot establish runtime coverage,
arbitrary cross-file patch effects or precision on independent reviews.
Next validate renamed imports and package submodules on held-out changes.

```sh
python -m research.navigation.change_impact /path/to/f01042e --base e6592b5
```
