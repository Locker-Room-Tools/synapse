# 0.9 cycle 32 · Python call evidence

The [Pyright adapter](../../src/synapse/core/semantics/pyright.py)
followed a two-hop call through a package re-export. Changing that export
or changing only the search path redirected the same caller to a different
implementation. An independent CPython process confirmed all three
selections. This is an explicit workspace experiment. Installed server
selection for Python is [next](../NEXT.md#09-cycle-33--trusted-python-projects).

## What the backend establishes

The [earlier receiver study](SEMANTIC-BACKENDS.md) found that 145 of 166
selected member uses led outside the checkout. A protocol declaration
could also describe several runtime implementations. This replay starts
with direct name calls between ordinary top-level functions. It makes no
claim about receiver coverage.

A preliminary probe with two overloads found three locations for
`textDocument/definition` and one implementation for the outgoing call.
Pyright also returned an edge for a decorated function whose decorator
replaces its behavior. The [fixture](native32.py) checks both cases.
CPython returns 5 from the replacement even though the original body
returns 7.

1. Tree-sitter identifies declaration names and call expressions. It
   supplies byte ranges for ordinary functions and their direct name
   calls. The adapter computes UTF-16 line positions for the same tokens.
2. Pyright checks diagnostics for every captured document. The adapter
   prepares the call hierarchy at each eligible owner with candidate
   sites. The returned URI and selection range must match that owner.
3. Group outgoing targets by the exact use range before filtering.
   A single target must select the name of a local function body in the
   capture. An extra external candidate also disqualifies a site.
   A use may have a different spelling from the selected function.
4. The shared binder checks the active snapshot, indexed owner, physical
   reference and target handle. Neither navigation nor MCP interprets
   Python imports. Rust and Python share [LSP framing](../../src/synapse/core/semantics/lsp.py)
   and [process cancellation](../../src/synapse/core/semantics/process.py).

The fixture has six eligible syntactic sites. With the stub present, three
supply direct edges, namely `entry → bridge`, `bridge → work` through
`launch`, and `typed → convert` at the implementation. Neither overload
declaration is reachable. The wrapped function, a stubbed library
function and built-in len supply no edge. The method reference, union
receiver, protocol call and nested lambda are outside the candidate set.
The replay verifies the path exclusions, a UTF-8 BOM, CRLF and an emoji
before the call. The same bytes back the indexed and compiler evidence.

## Interpreter and inputs

The caller supplies trusted external Node and Pyright 1.1.414 paths.
The snapshot records the running interpreter path as its build identity.
The adapter supplies that path through LSP configuration, clears inherited
PYTHONPATH, PYTHONHOME and VIRTUAL_ENV, and disables the user site and
unsafe Python path insertion for the worker. Use a trusted, stable host
environment. The interpreter, its packages and Pyright's bundled typeshed
are external inputs. Restart after changing them.

The worker writes only the supplied .py, .pyi and pyrightconfig.json
bytes to a new temporary directory. The configuration is JSON with
a required pythonVersion matching the host major and minor, optional
basic checking, and optional extraPaths and stubPath directories in
that capture. No project virtual environment, config inheritance,
alternate execution environments or package installation are supported.
The adapter requests full diagnostics before inspecting calls. Errors
withhold the generation. The trial assumes a complete caller inventory.

Only the independent control runs generated fixture code. It uses
CPython with `-I -S -B` and the fixed search order on a separate copy.
The live fixture's sitecustomize marker stayed absent. An additional
direct check using the installed wheel's core adapter put a stub under
a configured stubPath and the module under extraPaths. Removing the
stub exposed the source function. The module's top-level file-writing
marker stayed absent in both runs.

## Live replay

| Generation | Change | Selected module | Elapsed ms | Source reads while waiting |
| ---: | --- | --- | ---: | ---: |
| 1 | Initial import | left/delivery/blue.py | 743.4 | 13 |
| 2 | Re-export only | left/delivery/green.py | 401.1 | 7 |
| 3 | extraPaths only | right/delivery/red.py | 365.4 | 6 |
| 4 | Remove library.pyi | right/delivery/red.py | 357.0 | 6 |
| 5 | Restore library.pyi | right/delivery/red.py | 348.9 | 6 |
| 6 | Repair missing import | right/delivery/red.py | 404.8 | 7 |
| 7 | Late answer and replacement | left/delivery/green.py | 859.5 | 6 |

Removing the stub admitted a fourth edge to library.py. Restoring it
withdrew that edge. An import of a missing module then left even the
unchanged first hop unavailable. The final job computed red before an
edit changed the search path back to left. Only green was published.
A fresh query matched the final six sites and a clean structural rebuild
matched the watched index.

These are individual wall times through the path assertions, including
polling. The final row spans two analyses and counts source reads during
replacement. Source reads target an unchanged caller. This does not
measure time to updated source after editing that caller.

## Reproduction

Use the worktree development environment with events and the Python
grammar. The run used CPython 3.14.4 and Node 26.13.0. Set PYRIGHT to a
separately provisioned Pyright 1.1.414 npm package directory.

```sh
.venv/bin/python -m research.navigation.native32 "$(command -v node)" \
  "$PYRIGHT/langserver.index.js"
.venv/bin/python -m pytest -q tests/core/semantics
```

The same installed wheel passed [Go](NATIVE-0.9-26.md),
[Rust](NATIVE-0.9-27.md), [C#](NATIVE-0.9-29.md) and
[TypeScript](NATIVE-0.9-31.md) over stdio. The Rust control also
exercised the shared LSP code during cancellation and restart.
Ruff and strict mypy passed. The full tests and research/navigation
run passed 3,190 tests with 20 skips and one AnyIO pytest deprecation
warning.

## Decision

Proceed to the installed Python trial within this scope. Keep methods,
dynamic dispatch, decorators, asynchronous and generator functions,
external packages and broader build environments outside direct path
admission until separately verified. A static edge does not establish
runtime execution under arbitrary rebinding or monkey patching.
