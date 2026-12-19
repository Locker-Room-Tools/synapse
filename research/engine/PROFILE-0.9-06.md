# 0.9 cycle 6 · Warm navigation and freshness

Keep v0.8.0 search and the polling default. The paired handler runs
favored a small SQLite change, but a second series reversed direction.
Native events exposed edits much sooner on this Mac at higher CPU cost
during sustained writes. These are local engine measurements. Both
tools, their replies and guidance stay unchanged.

## Warm handlers

Rebuilt the [two pinned roots](PROFILE56.md#reproduce) for v0.8.0
(`99a123c`). Synapse `b6ee279` had 174 files and 3,779 symbols.
The VS Code `3677fc95` base subtree had 520 files and 14,080 symbols.
Used macOS 27.0.1 arm64, Python 3.14.4 and SQLite 3.50.4. Replayed
[40 recorded sequences](profile56.jsonl) in order through the actual
MCP handlers, including the readiness checks and a shared polling host.
The [runner](profile56.py) excludes transport, model time and startup.
Each fresh process warmed the same two databases before timing.

Following the [grouped count profile](PROFILE58.md#what-remains-expensive)
and [ranking measurements](../benchmarks/TRIAL75.md#ranking-cost),
the pilot put 284 ms in declaration search including 83 ms in page
retrieval. A is the tag. B applies [one patch](like06.patch) to omit
SQLite's `ESCAPE` clause only for plain terms in aggregate counts.
Backslash, percent and underscore retain escaping. The page query,
bound values, ranking, readiness and persistent schema stay fixed.

Six pairs in AB, BA order repeated three times. Times are milliseconds
per 162 calls. Paired change is the median of the six B/A differences.
Nearest-rank p95 with six samples is the maximum.

| Metric | A p50 / p95 | B p50 / p95 | Paired change |
| --- | ---: | ---: | ---: |
| Elapsed | 602.05 / 609.84 | 573.92 / 598.19 | −4.06% |
| Process CPU | 577.69 / 587.33 | 557.21 / 584.01 | −3.40% |
| Orient elapsed | 387.04 / 397.27 | 373.52 / 388.19 | −2.61% |

All twelve passes matched their warm replies byte for byte. The SHA-256
of the ordered JSON list of reply strings was identical in A and B,
`245f8409e58258f0ca9f8319ce82afd1a83ab0238ad24aff926f724431794f5a`.

Elapsed changes by pair were −4.2%, −7.5%, +3.1%, −7.5%, −3.9% and
−0.7%. A separate seven-pass series in one process per arm, A then B,
gave **594.02 → 621.33 ms** median elapsed. Per-call elapsed below
pools those seven passes. Ordinary inspect includes one continuation
per pass. All path controls found a path and all line requests returned
windows. No missing or rejected handles were accepted.

| Handler | Calls per pass | A p50 / p95 ms | B p50 / p95 ms |
| --- | ---: | ---: | ---: |
| Orient | 44 | 6.785 / 18.981 | 6.333 / 19.211 |
| Inspect | 60 | 2.020 / 4.256 | 2.082 / 4.276 |
| Line | 21 | 1.060 / 1.298 | 1.087 / 1.672 |
| Path | 37 | 1.409 / 1.917 | 1.479 / 2.180 |

Separate SQL traces agreed on all counts. Both executed 2,754 top-level
SELECTs including 486 readiness reads and 44 grouped declaration counts.
Exclude transactions, 162 PRAGMAs and FTS internal trace comments.
Separate cProfile passes show where work occurs. SQLite self time
includes calls from readiness and rendering. Other rows include nested
calls, so the figures overlap and cannot be summed.

| Work per pass | A ms | B ms |
| --- | ---: | ---: |
| Readiness and root selection, `_navigation_workspace` | 178.42 | 186.33 |
| SQLite C functions, self time | 436.90 | 448.59 |
| Declaration counts and pages, `search_declaration_pages` | 283.60 | 286.70 |
| Page retrieval within that, `_search_page` | 82.76 | 82.97 |
| Inspect projection, `_build_selected` | 70.62 | 73.62 |
| Budget enforcement, `enforce_budget` | 50.95 | 55.57 |
| JSON encoding, `serialize` | 16.68 | 18.27 |

For a diagnostic, capture the 44 `SELECT COUNT(*), COUNT(CASE WHEN`
statements with their bound arguments from each arm's orientations.
36 statements differed. Replaying only those 44 queries on open
read-only connections after one warm pass per arm (ABBA five times)
gave identical rows. Median elapsed fell from 184.15 to 181.93 ms,
CPU from 183.92 to 181.85 ms. That small difference does not explain
the full paired gain. Keep the patch offline. A stronger candidate
would reduce the number of literal comparisons while preserving exact
substring counts, scopes and import exclusions. Keep stale-writer,
missing-grammar and database-replacement checks in every comparison.

## Shared watcher

The [watcher replay](watch06.py) ran polling, native events, native
events, polling in fresh stores using the unchanged engine and
watchfiles 1.3.0. Each arm checked one shared PID for a two-file
Python root and a 600-file neighbor. After six idle seconds it wrote
three unique markers 5.6 seconds apart in the small root, then three
more while replacing a neighboring file 69 times over 16.8 seconds.
The time grid targets 250 ms between background writes within each
round. Each write creates a temporary file and atomically renames it.

Probe the marker every 50 ms through orient, then require inspect to
show its exact source. Latency starts after rename and includes the
successful probe. The first polling pilot misinterpreted a single
object as a positional row. It was discarded before the four-arm run.
[Tests](test_watch06.py) cover both wire shapes, near matches and
wrong source.

| Measurement | Polling | Native events |
| --- | ---: | ---: |
| Idle host CPU, two runs | 0.46%, 0.54% | 0.78%, 0.69% |
| Quiet marker p50 / p95 ms | 3,405 / 4,010 | 109 / 117 |
| Mixed marker p50 / p95 ms | 1,682 / 2,259 | 104 / 110 |
| Mixed host CPU, two runs | 0.73%, 0.76% | 11.25%, 10.68% |
| Neighbor write p50 / p95 ms | 1.04 / 1.54 | 1.00 / 1.52 |
| Markers missed within a round | 0/12 | 0/12 |
| Final indexes matching clean builds | 4/4 | 4/4 |

CPU is user plus system time of the host process as a percentage of one
core. Writer delay measures filesystem write and rename, excluding
indexing. There were 138 neighbor writes per backend. The test checks
six markers per phase and backend, so p95 is the maximum. Polling
depends on alignment with the scan timer. The fixed phase order
cannot establish that background work helps polling. Short idle
samples and synthetic files limit extrapolation.

Both roots passed a final marker barrier before shutdown. No degraded
status or errors were reported at phase boundaries. After shutdown,
[verification](worktree_seed.py) compared input, graph, repository map,
Python import facts and sampled FTS results with fresh forced builds,
including SQLite and FTS integrity checks. Intermediate versions of
the busy file could coalesce. This measures eventual state and
small-root visibility. Individual notifications may be lost.
Before reconsidering the default, repeat with real edit traces, longer
idle periods, direct busy-root probes and Linux coverage.

## Reproduce

Use the locked dev and events extras, installed grammars and local Git
objects for the two inputs. Set `VSCODE_REPO` to a local VS Code
checkout. Run from the repository root with the venv active. The
scratch directory stays under the repository for `git apply`.

```sh
set -eu
mkdir -p .ai
d=$(mktemp -d .ai/cycle06.XXXXXX)
mkdir "$d/py" "$d/ts" "$d/base"
git archive b6ee279 | tar -xf - -C "$d/py"
git -C "$VSCODE_REPO" archive 3677fc95d0132b38fd8e8b64b8946d4709499eca:src/vs/base | tar -xf - -C "$d/ts"
git archive v0.8.0 src | tar -xf - -C "$d/base"
cp -R "$d/base" "$d/variant"
git apply --directory="$d/variant" research/engine/like06.patch
export SYNAPSE_DATA_DIR="$PWD/$d/data" SYNAPSE_NO_IGNORE_BOOTSTRAP=1
export SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=0
for root in py ts; do
  PYTHONPATH="$PWD/$d/base/src" python -m synapse index "$d/$root" --force
done
for arm in base variant variant base base variant variant base base variant variant base; do
  PYTHONPATH="$PWD/$d/$arm/src" python -m research.engine.profile56 "$d/py" "$d/ts" --once
done
for arm in base variant; do
  PYTHONPATH="$PWD/$d/$arm/src" python -m research.engine.profile56 "$d/py" "$d/ts" > "$d/$arm.json"
done
for root in py ts; do
  python -m synapse watch stop --workspace "$d/$root"
done
uv run --no-sync --with psutil==7.2.2 python -m research.engine.watch06
```

Use the `recorded` section for timings and attribution. Exclude the
historical common-name and count-reuse probes. For the candidate,
run the following checks after the replay.

```sh
PYTHONPATH="$PWD/$d/variant/src" python -m pytest -q \
  tests/core/index/test_reads_name_channel.py tests/core/test_navigation_readiness.py \
  tests/core/test_lifecycle.py
python -m pytest -q tests research/engine/test_watch06.py
```
