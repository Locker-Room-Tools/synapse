# 0.9 cycle 54 · TypeScript compiler-selected inputs

**Keep fresh discovery above the whole-tree capture limit.** A
persistent TypeScript Language Service produced the correct call rows
after a package redirect but still requested three obsolete declarations.
An inactive file could then block the entire generation. Keep the
[cycle 53 reuse experiment](NATIVE-0.9-53.md) limited to complete
captures. Production behavior and the MCP contract are unchanged.

## Comparison

The [driver](native54.py) extended the [cycle 42 fixture](NATIVE-0.9-42.md)
with a local import, an indirect call and a nearer module candidate.
The initial inventory held 207 entries and 24,444,972 bytes of files,
including the cycle 31 dependency tree. Both callers stayed byte-identical.
The external compiler was TypeScript 6.0.3. The declaration package was
`@jridgewell/sourcemap-codec` 1.6.0.

The [worker](service54.cjs) took inventory names and file stamps. It
requested content one file at a time through the [existing capture
code](../../src/synapse/core/watch/typescript.py). That code checks
membership, identity and content under the root, rejects links and
duplicates, and limits selected bytes to 8 MiB. The root package
boundary was always read. The [transport](worker53.py) checks the
generation, bounds the reply and stops a failed worker.

Each arm had its own Node process. The fixed order was fresh, reset,
stamps, renew. All four shared the compiler host, checks and call
selection. All service arms invalidated module resolutions on every
generation.

- **Fresh** built a new program. The production discovery subprocess
  separately confirmed selected bytes and call rows for all valid
  states and rejected the type error.
- **Reset** called `cleanupSemanticCache()` before reusing the service.
- **Stamps** retained the program with project script versions derived
  from the inventory's file identity, size and timestamps.
- **Renew** retained the program but assigned a new version to every
  project script on every request.

The driver checked local program membership against an independent
`tsc --noEmit --listFiles` run. It compared each returned program's file
list, ordered calls with physical spans, excluded sites and diagnostic
details with fresh analysis. The separate input check compared the
actual requested files and their bytes. The two checks answer different
questions.

## Fixed sequence

Counts below include metadata. Byte totals measure file content delivered
to the compiler host. They exclude inventory and protocol overhead,
compiler libraries and later publication checks.

| State | Fresh and reset files / bytes | Stamps and renew files / bytes | Evidence |
| --- | ---: | ---: | --- |
| Initial | 10 / 4,983 | 10 / 4,983 | invoke → blue |
| Repeat unchanged | 10 / 4,983 | 10 / 4,983 | Same |
| Redirect package types | 8 / 2,754 | 11 / 5,035 | Same |
| Add src/choice.ts | 9 / 2,792 | 9 / 2,792 | invoke → green |
| Remove src/choice.ts | 8 / 2,754 | 8 / 2,754 | invoke → blue |
| Break selected declaration | 8 / 2,751 | 8 / 2,751 | TS2345, batch withheld |
| Repair declaration | 8 / 2,754 | 8 / 2,754 | invoke → blue |
| Restore original, inactive declaration has invalid UTF-8 | 10 / 4,983 | Stopped after 85 bytes | Only fresh and reset succeeded |
| Repair and reselect alternate | 8 / 2,754 | 8 / 2,754 | Failed workers restarted |
| Restore original, inactive declaration is 8 MiB | 10 / 4,983 | Stopped after 85 bytes | Only fresh and reset succeeded |

The retained programs requested the former roots of the package's
declaration graph, `sourcemap-codec.d.cts`, `scopes.d.cts` and
`range-mappings.d.cts`. The extra 2,281 bytes did not change the
returned program. Every successful analysis kept entry → total and
excluded decode and the callback parameter work.

Both retained arms matched the fresh evidence on all eight completed
states. Only seven of ten states also matched the capture. In the two
failures, the rejected request named the old alternate declaration.
The byte cap rejected the oversized file before reading its contents.
Selecting that file deliberately in a separate control caused all four
arms to reject it. Skipping verification or raising the cap would hide
the boundary problem.

## Cost

| Arm | Warm analysis median, ms | Selected bytes, first seven states | JS heap, MiB | RSS, MiB |
| --- | ---: | ---: | ---: | ---: |
| Fresh | 375.4 | 23,771 | 17.5 | 262.5 |
| Reset | 328.0 | 23,771 | 188.9 | 403.2 |
| Stamps | 232.4 | 26,052 | 143.2 | 379.6 |
| Renew | 218.6 | 26,052 | 143.3 | 351.9 |

These are single-sequence observations. The medians use the six common
warm states from repeat through repair, including the diagnostic case.
Timing starts inside Node after inventory receipt and the root package
read. It includes later content requests, analysis and evidence selection.
It excludes startup, the external tsc control, publication and MCP.
Memory was sampled after forced GC at repair, before the failure tests.
Reset matched all ten captures but held about 171 MiB more heap than
fresh analysis at that point. This sample cannot establish steady-state
memory or justify a rollout.

## Publication and cancellation

The real TypeScript workspace monitor ran with polling and a research
discovery transport. A second generation in the same worker retained
all selected files in the snapshot, including unchanged inputs. It
produced two confirmed calls and two unavailable sites. Replacing
leaf.ts with identical bytes invalidated that generation.

Another identical replacement occurred after decoding and before
publication. The next discovery paused while serving the client file.
No graph was available. Invalidation cancelled that read, removed the
worker group and allowed a new process to publish a verified generation.
The test delays delivery after the descriptor read and before the
worker receives its bytes.

The [installed cycle 51 control](NATIVE-0.9-51.md#installed-replay)
passed for both input strategies. The cycle 52 and 53 replays passed
with the shared research changes. The focused suites passed 92 tests
with one AnyIO pytest warning. Ruff, strict mypy and Node syntax checks
passed on the touched scripts.

## Reproduction

Use the [cycle 53 setup](NATIVE-0.9-53.md#reproduction) on POSIX with
the trusted offline fixtures, cycle 51 wheel and cycle 31 packages.
The measurements used macOS arm64, Node 26.13.0 and Python 3.14.4.

```sh
umask 077
b="$PWD/.ai/cycle54"
mkdir -p "$b"
export NODE_COMPILE_CACHE="$b/node-cache" SYNAPSE_DATA_DIR="$b/data"
(
  set -e
  export SYNAPSE_NO_IGNORE_BOOTSTRAP=1 SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
  for cycle in 51 52 53 54
  do
    uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m "research.navigation.native$cycle" "$PWD/.ai"
  done
)
.venv/bin/python -m pytest -q tests/core/watch/test_project.py tests/core/watch/test_semantic.py \
  tests/core/watch/test_typescript.py tests/core/semantics/test_typescript.py \
  tests/core/navigation/test_backend_path.py research/navigation/test_native40.py \
  research/navigation/test_native41.py
```

[Cycle 55](../NEXT.md#09-cycle-55--installed-backend-readiness) returns
to release readiness for the five current language families.
