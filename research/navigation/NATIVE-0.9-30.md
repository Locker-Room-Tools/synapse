# 0.9 cycle 30 · TypeScript call evidence

The compiler selected the correct implementation in seven generations
of one synthetic project. Changing only a re-export, inherited option
or package import redirected a two-hop path with identical caller bytes.
This trial uses an explicit workspace. Installed TypeScript selection
belongs to [cycle 31](../NEXT.md#09-cycle-31--trusted-typescript-projects).

## What counts as a call

The [earlier comparison](SEMANTIC-BACKENDS.md) found multiple targets
at a union site. The [DI control](../context/di_checker.cts) follows
aliases and notes that a symbol's first declaration may be an overload.
The [new helper](../../backends/typescript/calls.cjs) asks TypeScript for
the signature selected at the call. Its declaration must belong to the
resolved symbol, which must have exactly one top-level function body.
The target span covers the name on that implementation.

The caller must also be a named top-level function. The helper accepts
identifier calls and namespace imports. The [adapter](../../src/synapse/core/semantics/typescript.py)
checks each spelling separately so the use of `launch` can bind to
`work`. It shares Roslyn's UTF-16 conversion. The binder verifies the
indexed site and both declaration handles. The replay checks every hop's
physical file, line and byte column with a BOM, CRLF and an emoji.

Of seven call expressions in the fixture, two supply edges. Five stay
unavailable. They cover a call inside a nested arrow, an ambient DI
registrar, a union receiver, an interface receiver and a library function.
A method used as a value supplies no call site. The replay checks that
neither class method nor the nested target is reachable from the enclosing
function. An invalid overload withholds the whole batch. A separate
`tsc --noEmit` run on the same mutation produced TS2769.

## Fixed controls

The [replay](native30.py) captures all fixture .ts and .json files per
generation. The compiler parses tsconfig and its base, expands the include
pattern and resolves NodeNext imports over those captured bytes. Only
compiler libraries are read from the external TypeScript installation.
An invalid file outside the program tests membership. No project code
executes in the helper.

An independent copy uses `tsc --listFiles` and runs the emitted fixture
with Node. The only local source files in each program were client.ts
and the two files below. The third run also passes `--conditions=alternate`
to Node to match the inherited compiler setting.

| Change | Selected barrel | Implementation | Node output |
| --- | --- | --- | --- |
| Initial | barrel.ts | blue.ts | blue |
| Re-export only | barrel.ts | green.ts | green |
| Inherited customConditions only | other.ts | blue.ts | blue |

The live checks require `entry → bridge → work` and reject the other
implementation in each generation. The monitor withdraws even the
unchanged first hop while refreshing. A broken base file left the path
unavailable until correction. In the late case the producer changed the
base file after computing blue and before returning. Only green became
available. The final index matched a clean rebuild and a fresh compiler
query reproduced all seven sites.

| State | Target | Elapsed ms | Successful source reads while waiting |
| --- | --- | ---: | ---: |
| Initial | blue | 1070.5 | 19 |
| Re-export | green | 836.9 | 15 |
| Inherited config | blue | 899.0 | 16 |
| package.json imports | green | 790.9 | 14 |
| Package restored | blue | 681.3 | 12 |
| Config repaired | blue | 725.3 | 13 |
| Late result and replacement | green | 1524.5 | 13 |

Single observations include polling and assertions. The last row includes
two compilations and counts reads only during the replacement. The source
reads use the unchanged caller. This does not measure source edit latency
or imply a production performance bound.

## Reproduction and limits

Use the worktree environment with the events extra, installed TypeScript
grammar, Node (tested with 26.13.0) and an external copy of TypeScript
6.0.3. Point TS_LIB at its lib directory containing typescript.js and
tsc.js. The replay creates its own temporary projects and index.

```sh
.venv/bin/python -m research.navigation.native30 "$(command -v node)" \
  "$PWD/backends/typescript/calls.cjs" "$TS_LIB/typescript.js"
.venv/bin/python -m pytest -q tests/core/semantics/test_typescript.py tests/core/semantics/test_roslyn.py
```

The trial assumes trusted tools and a complete, case-sensitive local
capture. It uses the pinned compiler's internal `matchFiles` for the
virtual directory tree. Recheck that entry point on compiler upgrades.
Project references, allowJs and noCheck are rejected. The fixture does
not establish equivalence for external dependencies, absolute paths,
symlinks, monorepos, TSX, JS or arbitrary ambient declarations.
Instance methods remain outside the admitted subset. The compiler's
static choice cannot prove arbitrary runtime behavior.

The same wheel passed the installed [Go](NATIVE-0.9-26.md),
[Rust](NATIVE-0.9-27.md) and [C#](NATIVE-0.9-29.md) controls, including
google/uuid, matchit and Serilog. Their cancellation and recovery checks
still passed. The two public tools and structural index remain unchanged.

The full run across tests and research/navigation passed 3,163 tests
with 20 skips and one AnyIO pytest deprecation warning. Ruff and strict
mypy passed. A standalone helper check also verified a namespace import
and rejection of an absent base configuration, project references,
allowJs and noCheck.
