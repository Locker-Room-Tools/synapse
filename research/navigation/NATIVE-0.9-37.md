# 0.9 cycle 37 · TypeScript member calls

**Keep the five member pairs outside verified paths.** TypeScript
6.0.3 selected the same declaration and listed one implementation at
each of six calls in two valid versions of sourcemap-codec. Node ran
different method bodies at all six sites. This includes three calls
on a writer constructed inside the caller.

## Fixed sites

The [cycle 36 replay](NATIVE-0.9-36.md) left five pairs uncovered in
@jridgewell/sourcemap-codec 1.6.0. The [driver](native37.py) reads the
six positions from the [frozen manifest](coverage34.tsv). The independent
[compiler probe](members37.cjs) checks the selected signature and the
language service's implementation list. It records the enclosing function,
receiver declaration kind and physical positions. The sampled prefixes
are ASCII, so one-based UTF-16 and UTF-8 columns agree.

| Caller | Receiver | Site | Selected declaration in strings.ts |
| --- | --- | --- | --- |
| encode | local const writer | sourcemap-codec.ts 100:23 and 107:25 | write 29:3 |
| encode | local const writer | sourcemap-codec.ts 126:17 | flush 38:3 |
| decodeInteger | reader parameter | vlq.ts 22:22 | next 52:3 |
| encodeInteger | builder parameter | vlq.ts 40:13 | write 29:3 |
| hasMoreVlq | reader parameter | vlq.ts 50:17 | peek 56:3 |

In the original project, encode creates a StringWriter, then passes
it to encodeInteger. A local const fixes the binding. The called
function can still change properties on the same object.

## Execution counterexample

Compare two versions of the [cycle 31 source project](NATIVE-0.9-31.md)
in a disposable directory.
Keep the caller in sourcemap-codec.ts and the class definitions unchanged.
In the edited version, add Object.assign at the start of two functions
in vlq.ts. The encoder replaces write and flush on its argument.
The decoder replaces next and peek on its argument. Both edits stay
on the declaration lines to preserve every sampled coordinate.
These are deliberate test mutations. The original package does not
perform these replacements.

| Input | Original | Edited |
| --- | --- | --- |
| encode on `[[[0],[1]],[[2]]]` | `A,C;E` | `patched` |
| decode on `AAAA` | `[[[0,0,0,0]]]` | `[[[1,1,1,1]]]` |
| Sites executing the original method | 6/6 | 0/6 |
| Sites with the same single compiler implementation | 6/6 | 6/6 |

For each version, check the project in its original Preserve module
mode and in NodeNext mode used for execution. Both pass diagnostics.
The enclosing function positions, member names, receiver categories,
`getResolvedSignature` declarations and `getImplementationAtPosition`
results agree across all four checks.

Compile and execute each version once without instrumentation, then
again with inline body markers and Node source maps. Match the mapped
caller line and column to the manifest and the marker to the original
declaration line or replacement body. The sets count distinct sites,
so a loop cannot inflate coverage. The traced and ordinary executions
produce the same application results. Only the research driver runs
the trusted copies. Synapse never executes the project for these calls.

## Independent dispatch controls

A second fixture uses a Reader whose read method returns 1. With the
same Reader-typed parameter and selected declaration, a Reader returns
1, a subclass override returns 2 and a structurally compatible object
returns 5. A locally created Reader returns 1 before replacement and
a separate fixture with a reassigned method returns 4. The interface
case selects the interface signature and executes the override. The
union case selects Reader.read, lists three implementations and returns
3 from Other. Taking a method as a value supplies no call site.

The evidence rules out promotion based solely on a selected declaration,
a single implementation result or a local const allocation. It leaves
open stronger compiler evidence for a narrower subset. No custom
receiver or mutation analysis was added.

## Installed server and regression checks

The [installed replay](native37.py) adds one namespace import control
to a separate copy. The cycle 36 wheel and current TypeScript helper
verified encode to encodeInteger and signed to vlq.encodeSign in
three distinct generations. The original, replacement and restored
versions all excluded the five pairs. Passing a string to write produced
TS2345 in a separate compiler run. During the broken edit, fifteen
consecutive probes withheld verified paths while a structural peer
read the edited function. Restoring vlq.ts recovered both verified calls.

The [explicit](NATIVE-0.9-30.md) and [installed](NATIVE-0.9-31.md)
TypeScript controls passed, including overload failures, import redirects,
twelve installed generations, cancellation and restart. In the
[five-language replay](native34.py), all 146 case rows, three traversal
limit records and ten batch and labelled-site summaries matched cycle 36.

| Scope | Structural pairs | Verified pairs | Bound labelled sites |
| --- | ---: | ---: | ---: |
| TypeScript | 2/14 | 9/14 | 40/46 |
| All five prepared projects | 75/136 | 131/136 | 209/221 |

All ten exclusions stayed out. Six additional Rust sites still lack an
exact bound match despite another site covering each pair. The fixed
sample measures known endpoints on prepared projects. It cannot
establish coverage for ordinary installed dependency trees.

## Reproduction

Use the trusted offline environment from [cycle 34](NATIVE-0.9-34.md#reproduction)
and the [cycle 36 wheel and helper](NATIVE-0.9-36.md#reproduction).
The run used Node 26.13.0, TypeScript 6.0.3 and CPython 3.14.4.
The compiler probe uses the local filesystem on the disposable
fixtures. It is separate from the captured production compiler host.

```sh
umask 077
b="$PWD/.ai/cycle36"
m="$PWD/.ai/cycle31/tools/node_modules"
export CARGO_TARGET_DIR="$PWD/.ai/cycle37/target"
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native37 "$PWD/.ai"
.venv/bin/python -m research.navigation.native30 "$(command -v node)" \
  "$PWD/backends/typescript/calls.cjs" "$m/typescript/lib/typescript.js"
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native31 \
  "$b/venv/bin/python" "$(command -v node)" "$m"
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native34 \
  "$PWD/.ai" "$b/venv/bin/python" "$b/csharp/out/bin/RoslynProject/release"
```

Node syntax checking, Ruff and strict mypy passed for the new scripts.
All 139 focused tests for semantics, project selection, backend paths
and scoring passed with one AnyIO pytest deprecation warning.

## Next

[Cycle 38](../NEXT.md#09-cycle-38--typescript-dependency-layouts)
will investigate installed dependency trees, compiler input capture
and invalidation independently of method dispatch.
