# 0.9 cycle 40 · Bounded TypeScript project membership

A bounded inventory caught the nested tsconfig.json missed by the
[cycle 39 compiler trace](NATIVE-0.9-39.md). On the larger tree a
background worker found the seven required files. With filesystem
events disabled, the existing semantic monitor withdrew stale evidence
and automatically published seven valid generations. The installed
server still uses [whole-tree capture](NATIVE-0.9-38.md).

## Scope and bounds

The [inventory](inputs40.py) enumerates entries with scandir, counting
directories as well as regular files. It stops on the first entry over
2,048, skips .git contents, and rejects links and special files. It
checks root manifest ambiguity, nested tsconfigs, unsupported local
sources and the root package boundary for dependencies. The limit
counts empty directories, so some previously admissible layouts would
exceed it. The comparison used trusted, temporary POSIX roots.

| Layout | Files | Directories | Entries | Cycle 38 capture | Compiler-selected content |
| --- | ---: | ---: | ---: | --- | ---: |
| Imported package | 35 | 7 | 42 | 96,893 B | 7 files, 4,733 B |
| Full tree with links materialized | 178 | 24 | 202 | 24,444,664 B on disk, rejected | 7 files, 4,733 B |

The second tree includes a local TypeScript distribution as data.
The compiler and helper run from outside the root. Even the 142
dependency files ending in .ts, .json, .d.mts or .d.cts together
occupy 8,895,825 bytes in this installation, above 8 MiB. The
experiment retains the compiler's selection and the extra root
manifest when required. These byte figures exclude inventory storage,
standard libraries, helper traffic and repeated validation.

## Discovery and publication

The [driver](native40.py) supplies an input callback to the existing
[SemanticWorkspace](../../src/synapse/core/watch/semantic.py).
The monitor starts one discovery job on a separate worker and leaves
the graph unavailable while it runs. The [fixture host](inputs39.cjs)
performs actual compiler lookups and replays its observations.
The callback checks file and directory presence, failed reads and
direct listings against the initial inventory. A mismatch discards
the result. The ordinary TypeScript adapter computes calls from the
selected bytes under the existing snapshot contract.

Before publication and on reuse the callback compares the entire
inventory and rereads each selected file up to its expected length
plus one byte. An unchanged inventory preserves negative lookups.
A change withdraws the generation immediately. Only the monitor
checks again after withdrawal and can schedule rediscovery. The
driver verifies that discovery and production run off the requesting
thread and that repeated path, site and snapshot reads leave both
invocation counters unchanged. The Python inventory and byte checks
still run under the monitor lock.

## Results without filesystem events

Two runs produced identical logs. In each live run, eleven discovery
jobs led to nine call analyses and seven published generations. One
discovery result was stale and one failed to decode selected content.
Two analyses rejected compiler errors.

Each accepted generation matched the local files from an independent
offline tsc process. Every path joined entry to total at line 2. On
withdrawal the driver checked that no backend hops were returned and
that structural source remained readable while the client existed.

| Change | Result |
| --- | --- |
| Redirect package exports after discovery and before returning it | The old bytes were discarded before call analysis. Generation 1 used alternate.d.cts. |
| Replace that declaration with an incompatible signature, then invalid UTF-8 | TS2345 withdrew the graph. The subsequent discovery failed on decoding. Repair at the same path produced generation 2. |
| Add a nearer package, then remove it | Generations 3 and 4 selected the nearer index.d.ts and then the original package's alternate declaration. |
| Remove the package, then restore its original exports | TS2307 withheld calls. Generation 5 used three .d.cts files. |
| Add a nested tsconfig.json under the dependency | The inventory withdrew the graph. Removing it produced generation 6. |
| Delete the root manifest, then restore it with module type | The missing boundary blocked admission. Generation 7 selected three .d.mts files. |
| Replace unused typescript.js with invalid UTF-8 | Generation 7 stayed current. No additional compiler job ran. |
| Replace the root directory | The monitor withdrew the graph and rejected the new root identity. |

Moving the root during enumeration exposed an intermediate missing
directory error. The test checks withdrawal immediately and allows
the next poll to identify the replaced root. The [unit controls](test_native40.py)
also exercise file and directory limits, a directory replaced by a link,
ambiguous roots, unsupported sources, inconsistent negative lookups
and a late job after observed membership changed and returned to its
original state.

## Decision and limits

Keep the implementation in research. The current probe relies on a
specific caller and repeats compilation for comparison. Discovery
reads live paths from a trusted fixture. Checking entry types before
opening them does not protect against a concurrent link substitution.
The experiment does not establish atomic filesystem snapshots. A
persistent discovery exception can also cause repeated retries.

The list of names cannot establish valid UTF-8, valid compiler options,
the selected module kind, diagnostics or call evidence. The installed
adapter decodes every captured file. Ignoring invalid bytes in an
unselected file changes that contract. A new helper must retain
existence information for unread files and fail closed if it needs
content it cannot obtain. Keep the existing fallback until the
[cycle 41 replay](../NEXT.md#09-cycle-41--typescript-discovery-without-fixture-assumptions)
can verify those boundaries independently of this fixture.

## Controls and reproduction

Use the [cycle 39 offline environment](NATIVE-0.9-39.md#controls-and-reproduction)
with Node 26.13.0, TypeScript 6.0.3, the cycle 38 wheel and the
cycle 36 Roslyn helper. Run from the worktree root.

```sh
umask 077
b="$PWD/.ai/cycle40"
mkdir -p "$b"
export SYNAPSE_DATA_DIR="$b/data" CARGO_TARGET_DIR="$b/target"
py="$PWD/.ai/cycle38/venv/bin/python"
.venv/bin/python -m pytest -q research/navigation/test_native40.py
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native40 "$PWD/.ai"
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native38 "$PWD/.ai"
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native34 \
  "$PWD/.ai" "$py" "$PWD/.ai/cycle36/csharp/out/bin/RoslynProject/release"
```

The installed small-tree control retained eleven published generations.
All 146 cases, three limits and ten batch and site summaries matched
cycle 39 in the [five-language comparison](NATIVE-0.9-36.md#fixed-comparison).
The verified score stayed at 131/136 and the structural score at 75/136.
Ruff and strict mypy passed. The full tests and research/navigation
run passed 3,225 tests with 20 skips and one AnyIO deprecation warning.
