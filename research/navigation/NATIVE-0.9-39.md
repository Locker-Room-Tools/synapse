# 0.9 cycle 39 · Compiler inputs for larger TypeScript projects

TypeScript 6.0.3 read the same seven project files (4,733 bytes) in
both [cycle 38](NATIVE-0.9-38.md) layouts. Its observations reproduced
the compilation, including missing candidates. They missed an existing
Synapse eligibility check. Keep whole-tree capture and structural
fallback in the installed server while testing a bounded alternative.

## Measured inputs

The [driver](native39.py) uses a disposable, trusted NodeNext project
with a CommonJS package boundary, strict checking, an empty types list
and an import from @jridgewell/sourcemap-codec 1.6.0. The installed
compiler inside the larger fixture is data. All compiler invocations
use a separate, pinned installation. No project emit, scripts or
package installation are needed.

| Layout including the three project files | Files on disk | Bytes on disk | Project reads | Bytes read |
| --- | ---: | ---: | ---: | ---: |
| Imported package | 35 | 96,893 | 7 | 4,733 |
| Full dependencies with links materialized | 178 | 24,444,664 | 7 | 4,733 |

Counts exclude standard libraries and compiler tools outside the root.
The disk census is a fixture measurement. The [compiler host](inputs39.cjs)
lists only the root and src, with five names in total. The two traces
match exactly across 23 distinct operation and path pairs.

| Operation | Count | Observations |
| --- | ---: | --- |
| Read | 7 | tsconfig.json, two package.json files, client.ts and three .d.cts declarations |
| File existence | 8 | Five present, src/package.json, scopes.cts and range-mappings.cts absent |
| Directory existence | 6 | Five present, src/node_modules absent |
| Immediate listing | 2 | Project root and src |

A separate copy retained the two .bin links for tsc and tsserver.
Neither path was queried. Replacing the selected package directory
with a link outside the root stopped discovery and revalidation.
This distinction explains the size result. Installed eligibility for
linked trees remains unchanged.

## Independent checks

For each of eleven states the probe ran the compiler against the
fixture and again with only recorded answers and the pinned standard
libraries. A new project lookup during replay fails. Both runs agreed
on local program membership, full error diagnostics and the checker
positions of entry, its call to total and the target. A separate
`tsc --noEmit --listFiles --traceResolution` process checked the selected
local files and success or expected error code against disk.

The [existing adapter](../../src/synapse/core/semantics/typescript.py)
received captured bytes. All six accepted states agreed on the local
call positions and excluded the imported decode call. The other five
states checked the exact rejection from the [helper](../../backends/typescript/calls.cjs).

| State | Result |
| --- | --- |
| Small, materialized and restored | client.ts and three .d.cts declarations, local call verified |
| New src/package.json with module type | Three .d.mts declarations, local call verified after retaining the root manifest |
| New src/extra.ts | TS2322, rejected |
| Added range-mappings.cts alongside the identical .d.cts | Compiler selected the implementation without errors, helper rejected it |
| Nearer package with incompatible declaration, then repair | TS2345, then a verified call with the nearer index.d.ts |
| Redirected exports, then incompatible alternate declaration | Verified call with alternate.d.cts, then TS2345 |
| Package removed | TS2307, helper rejected the unresolved module |

## What a refresh must remember

Four additions left **every previous read unchanged**. The new
src/package.json changed a failed file lookup and the src listing.
The extra source changed only that listing. The higher-priority
range-mappings.cts changed only a failed file lookup inside the
package. The nearer package changed the src listing and a failed
directory check. Conversely, adding an unused alternate declaration
inside the dependency changed no observation until package.json
redirected the export.

Two checks belong to Synapse independently of compiler selection.

- With src/package.json present, TypeScript stopped reading the root
  package.json. Replaying only its reads failed the helper's package
  boundary check. Retaining those extra 19 bytes brought the capture
  to eight files and 4,750 bytes and restored the local call.
- Adding a nested tsconfig.json inside the small dependency changed
  no recorded answer. The current [selector](../../src/synapse/core/watch/project.py)
  rejected the same tree. Rechecking compiler observations alone
  would incorrectly preserve eligibility.

The [semantic monitor](../../src/synapse/core/watch/semantic.py) ran
with events disabled and a fixed trace. The driver created the nearer
manifest after analysis and before publication. Revalidation withheld
the late batch. Removing the manifest allowed a new generation and a
verified entry to total path at line 2. Reintroducing it withdrew
the published path. The probe caps distinct operations and listed
names separately at 2,048 and project reads at 8 MiB. Oversized
source and listing controls failed during discovery and revalidation.

The research callback starts Node to recheck a fixed trace without
loading TypeScript. It cannot discover a replacement trace on its
own. Running it under the monitor lock on ordinary reads would add
process startup to navigation. This trusted fixture also does not
establish race-safe filesystem access or a coherent snapshot during
concurrent edits. The byte counts measure input content only.

## Controls and reproduction

The [installed control](native38.py) retained eleven published
generations. All 146 case rows, three limits and ten batch and site
summaries in the [five-language comparison](NATIVE-0.9-36.md#fixed-comparison)
matched cycle 38. Verified pairs remained at 131/136 and structural
pairs at 75/136.

Use the [cycle 38 offline setup](NATIVE-0.9-38.md#reproduction),
including its wheel environment, Node 26.13.0 and the rebuilt cycle
36 Roslyn helper. Run from the worktree root.

```sh
umask 077
b="$PWD/.ai/cycle39"
mkdir -p "$b"
export SYNAPSE_DATA_DIR="$b/data" CARGO_TARGET_DIR="$b/target"
py="$PWD/.ai/cycle38/venv/bin/python"
node --check research/navigation/inputs39.cjs
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native39 "$PWD/.ai"
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native38 "$PWD/.ai"
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native34 \
  "$PWD/.ai" "$py" "$PWD/.ai/cycle36/csharp/out/bin/RoslynProject/release"
```

Ruff, strict mypy and the Node syntax check passed. The full tests
and research/navigation run passed 3,212 tests with 20 skips and
one AnyIO pytest deprecation warning.

## Decision

[Cycle 40](../NEXT.md#09-cycle-40--bounded-typescript-project-membership)
will test whether a bounded inventory of names and file types can
preserve project eligibility while the compiler selects which bytes
to read. Keep compiler discovery off the query path. Larger trees
continue to use structural navigation.
