# 0.9 cycle 52 · TypeScript Language Service

**Keep the installed compiler worker for now.** A persistent Language
Service returned stale results for three of thirteen mixed TS/TSX states
when given only project and script versions. Invalidating module
resolutions on changes to the file list or captured JSON restored parity
in all 51 comparisons across two projects. Warm median analysis fell by
34–39%. The service retained about 122–128 MiB of additional JS heap
per worker in this short replay.

## Experiment

The [driver](native52.py) sent the same ordered snapshots to three
[Node workers](service52.cjs). All used TypeScript 6.0.3 and the
[existing helper](../../backends/typescript/calls.cjs) for capture
lookups, config parsing, project checks, diagnostics and call selection.
Only the research harness supplied a different program factory.

1. **Fresh** created a new `ts.Program` for every snapshot in one Node
   process per trial.
2. **Versions** reused one Language Service, advanced the project version
   every time and updated script versions on content changes.
3. **Invalidate** added `hasInvalidatedResolutions` for all files when
   a path appeared or disappeared, or any captured JSON content changed.
   TypeScript still selected all modules and declarations.

Each arm ran three times in fixed order with a new process per trial.
The reference was the first fresh run. The comparison checked the
selected file list, ordered call rows with all physical UTF-16 ranges
and spellings, sites without targets, rejection reason and diagnostic
file, range, category, code and message. Expected targets and failures
were also checked independently in the driver. Compiler libraries came
from the same external installation. A conflicting choice.ts on disk
remained outside the capture. The real project's edited bytes existed
only in memory.

## Where versions failed

The [cycle 51 TSX fixture](native51.py) gained a client that always
imports pick from `./choice`. Its bytes never changed. Each accepted
generation had four bound sites and four exclusions, including a call
through a function parameter. The JSX tag and callback value contributed
no call. The table shows the target of invoke unless otherwise specified.

| Fixed sequence | Fresh and invalidate | Versions |
| --- | --- | --- |
| 1. Initial directory export | blue | blue |
| 2. JSX call changes to green | blue, render calls green | Same |
| 3. Unknown JSX expression name | TS2304, no batch | Same |
| 4. Repair JSX | blue | blue |
| 5. Re-export green from choice/index.ts | green | green |
| 6. Add higher-priority choice.ts | blue | **green** |
| 7. Remove choice.ts | green | green |
| 8. Remove choice/index.ts | TS2307, no batch | Same |
| 9. Restore choice/index.ts | blue | **TS2307, no batch** |
| 10. Configure preferred module suffix | green | green |
| 11. Restore tsconfig.json | blue | blue |
| 12. Redirect choice/package.json types | green | **blue** |
| 13. Restore package metadata | blue | blue |

The same three mismatches recurred in all trials. Steps 6 and 12 used
old targets without reporting errors. Step 9 retained a failed lookup.
Starting a new process directly on each affected snapshot restored
the complete reference result in all three restart controls.

The [cycle 31 codec setup](NATIVE-0.9-31.md#evidence) supplied the five
published TypeScript sources of `@jridgewell/sourcemap-codec` 1.6.0
and the host declaration. The sequence used the original sources,
a leading comment with a non-BMP character in vlq.ts, a type error
in that file and the original sources again. All arms matched 115
bound sites and 44 exclusions in each valid state. TS2322 withheld
the entire batch. The shifted declaration checked that unchanged
callers still pointed to the correct physical range.

## Measurements

| Project | Arm | Equal | First ms | Warm p50 ms | Warm p95 ms | Heap growth MiB | Final RSS MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| TS/TSX | Fresh | 39/39 | 388.5 | 284.3 | 360.2 | 6.9 | 649.5 |
| TS/TSX | Versions | 30/39 | 377.3 | 170.2 | 219.5 | 127.7 | 520.0 |
| TS/TSX | Invalidate | 39/39 | 380.8 | 174.4 | 212.9 | 128.7 | 749.3 |
| Codec | Fresh | 12/12 | 434.0 | 329.3 | 366.2 | 9.4 | 576.9 |
| Codec | Versions | 12/12 | 424.3 | 208.5 | 266.6 | 137.5 | 496.3 |
| Codec | Invalidate | 12/12 | 448.0 | 218.8 | 245.8 | 137.6 | 491.2 |

First is the median first analysis across three processes after loading
the compiler and input. Warm samples pool all later states, including
errors, giving 36 mixed and nine codec samples per arm. The nearest-rank
codec p95 is the maximum. Timing includes parsing the config, updating
the program, checking diagnostics and collecting evidence. It excludes
Node startup, transport, filesystem capture, watcher and MCP time.
The installed worker exits after a batch. The fresh benchmark keeps
Node resident to isolate program reuse.

Memory is the median of three process observations. Heap growth is
the change in V8 heap used from before the first analysis to after
the last, with forced GC at both ends. RSS is the final resident size
including allocator and runtime overhead. Both include the harness.
The higher retained heap does not establish a leak or predict total
memory across concurrent projects.

## Controls and decision

The [installed cycle 51 replay](NATIVE-0.9-51.md#installed-replay)
passed again in both capture modes, including withdrawal during
invalid edits and structural source refresh. The service comparison
used complete captures offline. It did not integrate the persistent
worker into stdio, large-project discovery or cancellation. The
focused suites passed 87 tests with one AnyIO pytest warning. Ruff,
strict mypy and Node syntax checking passed for the new scripts.

Keep the versions-only arm as a negative control. [Cycle 53](../NEXT.md#09-cycle-53--typescript-worker-lifetime)
should test whether a bounded worker can retain the warm benefit
without publishing late results or keeping idle workspaces resident.

## Reproduction

Use the [cycle 51 environment and wheel](NATIVE-0.9-51.md#reproduction),
including the offline cycle 31 packages. Run from the repository root.
This run used macOS arm64, Node 26.13.0 and Python 3.14.4. Only the
installed control executes the generated JavaScript fixture.

```sh
umask 077
b="$PWD/.ai/cycle52"
mkdir -p "$b"
export NODE_COMPILE_CACHE="$b/node-cache" SYNAPSE_DATA_DIR="$b/data"
(
  export SYNAPSE_NO_IGNORE_BOOTSTRAP=1 SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
  uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native51 "$PWD/.ai"
)
uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m research.navigation.native52 "$PWD/.ai"
.venv/bin/python -m pytest -q tests/core/watch/test_project.py tests/core/watch/test_typescript.py \
  tests/core/semantics/test_typescript.py tests/core/navigation/test_backend_path.py \
  research/navigation/test_native40.py research/navigation/test_native41.py
```
