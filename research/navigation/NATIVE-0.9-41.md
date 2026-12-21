# 0.9 cycle 41 · TypeScript discovery without fixture assumptions

The [probe](inputs41.cjs) now uses the same compiler host, module
guards and call selection as the [installed helper](../../backends/typescript/calls.cjs).
It knows no caller name, source location or expected call shape.
Synapse supplies project bytes on demand. A second project using
bundler resolution verified a two-hop path across three source files.

## Compiler and filesystem responsibilities

The helper exports project creation and inspection from its standalone
CommonJS file. Its installed CLI still takes the entire source map
and supports `synapse-typescript/2`. The new discovery protocol runs
only in research.

1. The [Python driver](inputs41.py) inventories up to 2,048 entries
   using the [cycle 40 rules](inputs40.py). Directory names, including
   empty directories, and all file names are available for compiler
   lookups. The external compiler reads its own standard libraries.
2. On the first read of a known file, the compiler host asks the parent
   for that relative path. The parent supplies strict UTF-8 content.
   The root package boundary is retained when present. Selected files
   share an 8 MiB limit. Unknown names, repeated transfers and
   incomplete responses abort the job. The discovery subprocess has
   a 30-second timeout.
3. The probe repeats compilation against the same inventory and cached
   bytes. Any new content request fails. It compares membership,
   diagnostic codes and the complete call result or rejection. For
   accepted programs it also checks parity with a tree reconstructed
   from the captured files alone before using the existing adapter.
4. The monitor validates the inventory and rereads the selected files
   before publication and reuse. Discovery runs on a separate worker.
   A failed job stays unavailable until membership or file metadata
   changes. A diagnostic rejection stays unavailable until membership
   or selected inputs change. Reading a path never launches Node.

The POSIX reader opens each component relative to a directory
descriptor with no link following. It checks regular-file type, link
count, device, inode, length and nanosecond modification and change
times. It checks the open descriptor after reading and reopens the
name to detect replacement of an ancestor. [Tests](test_native41.py)
cover an unchanged-length replacement, an ancestor swapped during
the read, file and directory symlinks, hard links, missing inputs,
unknown names, the remaining byte budget and repeated failures.

## Results

The [replay](native41.py) compared local program files and error codes
against a separate offline `tsc --noEmit --listFiles` invocation in
eleven states. All matched. The nine states within the old capture
cap also agreed with the whole-tree helper on the entire call result
or the reason for rejection. The materialized tree exceeded the
installed selector's byte cap in both states.

| State | Reads | Bytes | Outcome |
| --- | ---: | ---: | --- |
| Small imported package | 7 | 4,733 | Verified entry → total |
| Nearer module manifest | 8 | 4,750 | Selected .d.mts declarations and kept the root boundary |
| Added source with a type error | 8 | 4,765 | TS2322 |
| Higher-priority .cts implementation | 7 | 4,733 | Clean tsc, rejected by the package declaration guard |
| Nearer package with incompatible return type | 5 | 346 | TS2345 |
| Repaired nearer package | 5 | 349 | Accepted |
| Missing dependency | 3 | 267 | TS2307 and unresolved module rejection |
| Restored dependency | 7 | 4,733 | Accepted |
| Materialized tree with an unused alternate declaration | 7 | 4,733 | Verified entry → total |
| Redirect to the repaired declaration | 5 | 2,504 | Verified entry → total in a fresh generation |
| Independent bundler project | 5 | 403 | Verified render → sum → twice |

The independent project uses ESNext modules, bundler resolution, an
extended configuration, a path alias, a relative import, an empty
directory and a source file excluded by the files list. Its path runs
from app/report.ts through math/sum.ts to math/scale.ts. Program
selection and diagnostics come from tsc. Path checks use the actual
index handles and semantic workspace with events disabled.

## Admission decision

Allow unused invalid dependency bytes in a future selective capture
only if the name remains visible and the first attempt to read it
fails closed. On the small project an unused invalid .d.cts prevented
whole-tree decoding while the selective result remained identical.
On the large tree replacing an unused declaration with invalid UTF-8
preserved the generation. Redirecting the export to that file withdrew
the graph. Ten path requests over one second returned unavailable
with no additional discovery attempts. Repairing the same file
restored the route. Three discovery jobs covered the initial state,
failure and recovery.

Keep ambiguous roots, links, unsupported sources, package
implementations and over-limit inputs outside the admitted set.
Counting directories and rejecting selected hard links is stricter
than the installed selector. Limit the next rollout experiment to
roots that already fail the whole-tree size check.

## Limits and next step

This is a trusted POSIX experiment. Individual protected reads and
revalidation do not provide an atomic snapshot across files. The
probe compiles repeatedly to check equivalence. Input bytes exclude
compiler libraries, inventory, repeated reads and protocol overhead.
The retry policy also holds a transient worker error until an edit.
The installed server keeps its existing structural fallback.
[Cycle 42](../NEXT.md#09-cycle-42--installed-typescript-discovery-trial)
should exercise the installed lifecycle and separate transient failures
from unchanged invalid inputs.

## Controls and reproduction

Use the [cycle 40 offline setup](NATIVE-0.9-40.md#controls-and-reproduction)
with Node 26.13.0 and TypeScript 6.0.3. The previous wheel supplies
unchanged Python code for the installed controls. Those controls copy
the current standalone JavaScript helper.

```sh
umask 077
b="$PWD/.ai/cycle41"
mkdir -p "$b"
export SYNAPSE_DATA_DIR="$b/data" CARGO_TARGET_DIR="$b/target"
py="$PWD/.ai/cycle38/venv/bin/python"
node --check backends/typescript/calls.cjs
node --check research/navigation/inputs41.cjs
.venv/bin/python -m pytest -q research/navigation/test_native{40,41}.py
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native41 "$PWD/.ai"
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native38 "$PWD/.ai"
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native34 \
  "$PWD/.ai" "$py" "$PWD/.ai/cycle36/csharp/out/bin/RoslynProject/release"
```

The previous and refactored CLI produced byte-identical calls and
startup replies for the cycle 30 and 38 fixtures. The installed small
project retained eleven generations. The [five-language comparison](NATIVE-0.9-36.md#fixed-comparison)
matched all 146 cases, three limits and ten batch and site summaries
from cycle 40. Verified pairs remained at 131/136 and structural pairs
at 75/136.

Two discovery runs produced identical logs. The Node syntax checks,
Ruff and strict mypy passed. The full tests and research/navigation
run passed 3,232 tests with 20 skips and one AnyIO deprecation warning.
