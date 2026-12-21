# 0.9 cycle 38 · TypeScript dependency layouts

The installed server verified a local call with a small unused
node_modules tree and with an actual import from the same package.
The [driver](native38.py) checked eleven published generations,
including changes confined to package metadata and declarations.
The full local tree containing TypeScript 6.0.3 exceeds the existing
8 MiB limit and stays structural.

## Scope of the change

The [selector](../../src/synapse/core/watch/project.py) still requires
an exact host grant and one supported root tsconfig.json. It captures
project .ts and .json files plus all regular files below node_modules,
including unused or nested packages. It skips .git. Linked inputs,
nested tsconfigs, invalid UTF-8 and captures above 2,048 files or
8 MiB remain unsupported. Counting even unused files is deliberate.
Omitting a package candidate can change what TypeScript resolves.

The [helper](../../backends/typescript/calls.cjs) requires a root
package.json when the capture includes installed package files.
An initial NodeNext trace without that file probed ancestor manifests
above the root. The helper keeps the compiler inside the captured tree
and pinned standard libraries. It checks both resolved modules and
program membership. Only declarations from node_modules can enter
the program. The [adapter](../../src/synapse/core/semantics/typescript.py)
also rejects package positions in a call, owner or target. A declaration
can affect type checking without adding an edge into a dependency.

Install the matching external helper with the development wheel.
The startup probe requires `synapse-typescript/2`. Version 1 lacks
the package checks and leaves the server structural. The two public
tools, trust grant, structural index and capture limits are unchanged.
No compiler invocation fetches a package or runs project scripts.

## Independent compiler control

Use the local npm distribution of @jridgewell/sourcemap-codec 1.6.0,
a CommonJS package boundary, NodeNext resolution, strict checking
and an empty types list. The local call is entry to total. With the
import present, entry passes the result of decode to total. An
incompatible declaration changes the diagnostics without changing
the caller. Each layout starts a new installed stdio session.

| Layout | Captured files | Bytes | Local program files listed by tsc | Verified local path |
| --- | ---: | ---: | ---: | --- |
| Clean | 3 | 203 | 1 | Yes |
| Package installed, unused | 35 | 96,829 | 1 | Yes |
| Package imported | 35 | 96,893 | 4 | Yes |

The independent `tsc --noEmit --listFiles --traceResolution` process
reads the temporary project from disk. Counts exclude compiler libraries.
The import selected client.ts plus sourcemap-codec.d.cts, scopes.d.cts
and range-mappings.d.cts. The trace consulted package.json, looked for
a nearer src/node_modules and probed scopes.cts before scopes.d.cts.
Changing the root package type to module selected the three .d.mts
counterparts. The installed helper receives the complete capture in
memory. The replay compares diagnostics and path availability against
these compiler observations. The MCP response exposes no file manifest.

An installed @types/probe package stayed out with an empty types list.
Opting into it added its index.d.ts to the disk compiler's program and
kept the installed server structural. Separate startup controls covered
a missing root package boundary, an external link, a missing dependency
and exports pointing at TypeScript or JavaScript implementations.

## Invalidation and recovery

The [semantic workspace](../../src/synapse/core/watch/semantic.py)
rechecks captured bytes and membership before returning a generation.
This includes new files under node_modules even when the structural
index ignores that directory. The caller bytes stayed fixed throughout
the following sequence.

| Published generation | Change and outcome |
| --- | --- |
| 1–3 | Initial CommonJS declarations, ESM declarations, then CommonJS again |
| 4–5 | Redirect only the package export to alternate.d.cts. A number return type produced TS2345. Repairing it restored the path |
| 6–7 | A nearer src/node_modules package caused TS2345. Repair selected its index.d.ts. Removal restored the outer export |
| 8 | Removing the dependency caused TS2307. Restoring it recovered the local path |
| 9 | An external directory link withdrew evidence. Removing it recovered the path |
| 10–11 | Restore the original export. Deleting its transitive scopes.d.cts produced TS2307. Restoring the file recovered the path |

At each of the five invalid states, twelve consecutive checks returned
unavailable with no nodes, hops or excerpts. An independent structural
peer still found entry to total. Each recovery used a fresh generation.
The independent compiler was never run against the linked tree.

The [explicit](NATIVE-0.9-30.md) and [installed](NATIVE-0.9-31.md)
controls passed. The [receiver replay](NATIVE-0.9-37.md) retained its
three generations and five exclusions. All 146 case rows, three limit
records and ten batch and labelled-site summaries in the
[five-language replay](NATIVE-0.9-36.md#fixed-comparison) matched
cycle 37. Verified pairs stayed at 131/136 and structural pairs at
75/136. This cycle extends the set of eligible projects.

## Reproduction

Use the trusted local inputs, host tools and offline environment from
[cycle 34](NATIVE-0.9-34.md#reproduction), the [Roslyn helper](NATIVE-0.9-36.md#reproduction),
Python 3.14.4, Node 26.13.0 and TypeScript 6.0.3. The dependency trial
copies a previously installed package and invokes the compiler with
emit disabled. The separate historical compiler and dispatch controls
execute their own trusted fixtures.

```sh
umask 077
b="$PWD/.ai/cycle38"
export CARGO_TARGET_DIR="$b/target"
m="$PWD/.ai/cycle31/tools/node_modules"
uv build --offline --wheel --out-dir "$b/dist"
uv venv --offline --python .venv/bin/python "$b/venv"
py="$b/venv/bin/python"
uv pip install --offline --python "$py" "$b"/dist/*.whl watchfiles
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native38 "$PWD/.ai"
.venv/bin/python -m research.navigation.native30 "$(command -v node)" \
  "$PWD/backends/typescript/calls.cjs" "$m/typescript/lib/typescript.js"
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native31 \
  "$py" "$(command -v node)" "$m"
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native37 "$PWD/.ai" "$py"
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native34 \
  "$PWD/.ai" "$py" "$PWD/.ai/cycle36/csharp/out/bin/RoslynProject/release"
```

Two runs reproduced the same layout counts and eleven generations.
Node syntax checks, Ruff and strict mypy passed. The full tests and
research/navigation run passed 3,212 tests with 20 skips and one
AnyIO pytest deprecation warning.

## Decision

A separate copy of the complete module tree with links materialized
contained 175 files and 24,444,397 bytes before project inputs. It
failed the byte limit even with a root package.json. The original
tree also contains linked binaries. [Cycle 39](../NEXT.md#09-cycle-39--compiler-inputs-for-larger-typescript-projects)
will investigate bounded compiler input discovery, including failed
lookups and directory membership. Keep larger projects structural
until that approach can reproduce both selection and invalidation.
