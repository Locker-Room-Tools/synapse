---
title: Lazy lookup on large public repositories
---
# Lazy lookup on large public repositories

## Method

On 2026-12-12, we ran the experimental `research/lazy_lookup.py` in probe-only
mode on two GitHub codeload archives, safely extracted with Python's `data`
tar filter. No fetched code was executed. The corpus snapshots are VS Code
`3677fc95d0132b38fd8e8b64b8946d4709499eca` (archive SHA-256
`069fcbab7d6f1378c39cb0c33828326a76adfa04145b175f5cc2c8915e381273`)
and CPython `203e49aa3fbde9afa8521208552a27b971873621` (archive SHA-256
`bf0872404e3d0a7055dfc2788babe346254447317348aac33a9879df5ab4c4a9`).
The local pinned probe copy has SHA-256
`777f77352cb06f59ea18afbdff6680d65b01c3b895abdec40f95f27270343a77`;
the Synapse checkout was at `5f758110c71aaaa613ac98585ee39adb1b0d6058`.

Each name was run once per limit on an arm64 macOS laptop
with Python 3.14.4. Times are elapsed lookup times including discovery and
parsing, with filesystem cache state uncontrolled; they are illustrative, not
distributional or cold-start benchmarks. The default scans at most 512 files;
the wider run uses 5,000 for CPython and 20,000 for VS Code, retaining the
default 24 parsed-file cap. The probe discovers 3,594 and 16,734 candidate
source files respectively. It reports every run as partial, stops after the
first verified matching file, and checks its preview against the file digest.
We independently checked the intended definition locations against the source
text. The [follow-up](#indexed-handoff) checks handles and source against full indexes.

Run the probe at `5f75811` with the extracted directory as `CORPUS`.

```sh
.venv/bin/python research/lazy_lookup.py CORPUS NAME... --probe-only
.venv/bin/python research/lazy_lookup.py CORPUS NAME... --scan-limit LIMIT --probe-only
```

## Results

Columns show elapsed milliseconds / files scanned / files parsed / outcome;
all coverage is partial. An intended match means the independently checked
target file was returned, not that every matching declaration was found.

| Corpus and intended target | Default 512 | Wider scan |
| --- | --- | --- |
| CPython `Queue`, `Lib/queue.py:40` | 52 / 1 / 1 / intended match | 54 / 1 / 1 / intended match |
| CPython `ZipFile`, `Lib/zipfile/__init__.py:1902` | 165 / 512 / 2 / scan limit | 685 / 2,446 / 19 / intended match |
| CPython `getinfo`, `Lib/zipfile/__init__.py:2161` | 111 / 512 / 0 / scan limit | 334 / 2,446 / 5 / intended match |
| CPython `put`, `Lib/queue.py:137` | 118 / 135 / 24 / parse limit | 104 / 135 / 24 / parse limit |
| CPython `__SynapseAbsentLookup739__` | 78 / 512 / 0 / scan limit | 396 / 3,594 / 0 / candidates exhausted |
| VS Code `MainThreadCommands`, `src/vs/workbench/api/browser/mainThreadCommands.ts:17` | 382 / 1 / 1 / intended match | 381 / 1 / 1 / intended match |
| VS Code `Range`, `src/vs/editor/common/core/range.ts:33` | 338 / 2 / 2 / other match | 329 / 2 / 2 / other match |
| VS Code `DisposableStore`, `src/vs/base/common/lifecycle.ts:416` | 493 / 477 / 24 / parse limit | 441 / 477 / 24 / parse limit |
| VS Code `CommandService`, `src/vs/workbench/services/commands/common/commandService.ts:15` | 337 / 2 / 2 / intended match | 332 / 2 / 2 / intended match |
| VS Code `executeCommand`, `src/vs/workbench/services/commands/common/commandService.ts:52` | 473 / 512 / 22 / scan limit | 464 / 536 / 24 / parse limit |
| VS Code `registerCommand`, `src/vs/platform/commands/common/commands.ts:74` | 482 / 512 / 21 / scan limit | 438 / 544 / 24 / other match |
| VS Code `__SynapseAbsentLookup739__` | 384 / 512 / 0 / scan limit | 3,644 / 16,734 / 0 / candidates exhausted |

The returned `Range` is a real declaration in
`extensions/copilot/src/util/vs/editor/common/core/range.ts:35`, a copy distinct
from the intended editor file. The wider `registerCommand` match is the real
function in `extensions/copilot/src/extension/completions-core/vscode-node/extension/src/telemetry.ts:24`,
not the intended registry method. These are exact-name successes but fail the
specified target task. Filenames promote `queue.py`, `mainThreadCommands.ts`,
and `commandService.ts`, while definitions in differently named files rely on
the bounded content scan. The returned `MainThreadCommands` symbol span starts
at line 16, including its decorator; the class declaration is line 17.

The exhaustive-candidate synthetic misses are still partial: CPython skipped
36 oversized and 2 unavailable files; VS Code skipped 51 oversized and 1
unavailable file. Neither run reported unavailable grammars. Even apart from
skips, a byte search does not cover alternate spellings. Candidate-list
exhaustion is therefore not proof of repository-wide absence. Full per-run
counters, returned spans, hashes, and previews are in the four local JSONL
files (`cpython-512`, `cpython-5000`, `vscode-512`, `vscode-20000`).

## Implications

Widening the scan recovers some definitions, but does not fix a 24-file parse
cap reached by common names, and a full absent-name scan costs substantially
more. The more serious target-selection problem occurs even on a hit: the
first verified file can be a copied or unrelated declaration. Preserve the
partial/stop metadata and do not treat a hit or miss as exhaustive. Evaluate
bounded production/path-aware candidate ranking and caller-provided scope before
raising limits; allow an agent to refine a partial result rather than hiding
the stop. Measure how caching discovery changes repeated lookups and compare
any ranking change against a broader, independently specified target set. These
are proposed directions, not improvements measured by this experiment.

## Indexed handoff

The opt-in preview ranks package names and production paths and uses declaration
syntax to prioritize parsing. We replayed 18 requests on the same archives with
`preview_orientation`. All 26 returned matches, including repeated requests,
resolved to a unique stored handle with the same name, path and start line. Each
source window matched the corresponding file. Every response reported partial
coverage and fit the 3,200-character cap.

Full reference indexes used `5f75811` with a Dart query fix to allow the grammar
to load. They built concurrently, with no failed files. CPython took 140 s for
3,594 files and 171,869 symbols. VS Code took 367 s for 16,734 files and
508,244 symbols. This comparison checks declaration identity and source only.
The later Python binding changes affect relation targets.

| Query | Unscoped preview | With a scope |
| --- | --- | --- |
| CPython `ZipFile` | 170 ms, intended package | |
| CPython `getinfo` | 346 ms, intended method | |
| CPython `put` | 301 ms, asyncio queue | 7 ms, `Lib/queue.py` |
| VS Code `Range` | 902 ms, editor class first | |
| VS Code `DisposableStore` | 1,099 ms, intended class | 25 ms, `src/vs/base/common` |
| VS Code `executeCommand` | 1,162 ms, editor widget | 4 ms, `src/vs/workbench/services/commands` |
| VS Code `registerCommand` | 955 ms, editor commands | 3 ms, `src/vs/platform/commands` |

Both synthetic misses reached the byte cap (607 ms and 2,161 ms respectively).
The other requests were `Queue`, `ZipFile getinfo put`, `MainThreadCommands`,
`CommandService` and `Range DisposableStore CommandService`. These are single runs
with uncontrolled filesystem caches. A valid handle can still select a different
declaration than the one the agent wanted.

In a separate run on a fresh CPython workspace, the in-process MCP function
`synapse_orient(terms=["ZipFile", "getinfo"], preview=True)` returned both
declarations in 129 ms after scanning one file. We immediately passed the handles
to `synapse_inspect`. Both resolved with matching source prefixes and 20 returned
relations at 140 s from the start. Repeating orientation returned indexed ranking.
Preview reduces time to first source. The first graph query still waits for the build.
See the [lifecycle test](../../tests/core/test_preview_lifecycle.py) for the call sequence.

## Batch inspection

The first two triples in the [VS Code token sample](inspection.md#packing-on-two-larger-repositories)
exposed an expensive query plan. SQLite used `idx_relations_kind` to search
for containment and reference edges, then filtered on the three requested
symbols. Fetching top-level siblings and counting them also scanned the
symbols table once per query. We repeated the run on the same reference
index with the [read change](../../src/synapse/core/index/reads.py) from
`c82fcc4`. It selects the incoming or outgoing endpoint index and looks up
each file ID by its unique path.

| Three-handle request | Original | Updated | SHA-256 of serialized response |
| --- | ---: | ---: | --- |
| First | 16,251 ms | 77 ms | Identical |
| Second | 21,826 ms | 15 ms | Identical |

These are single observations of `inspect_symbols` with an open index, in
separate processes, original first. They exclude indexing, startup and handle
selection. Filesystem caches and concurrent load were uncontrolled. A separate
run of all 40 updated triples had a median of 44 ms, a nearest-rank 95th
percentile of 584 ms and a maximum of 1,884 ms. The two paired observations
do not establish a general speedup factor.

The [regression test](../../tests/core/index/test_read_session.py) checks
SQLite's plan for incoming edges, outgoing edges, sibling rows and their count.
It avoids timing thresholds tied to one machine.
