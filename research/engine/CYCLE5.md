# Cycle 5 · Indexing and watch updates · 2026-12-12

Compare release v0.7.0 (`36e710a`) directly with cycle 4 (`a018c8e`).
Keep the existing engine for now. Across the three inputs below,
forced rebuilds took 28–55% less wall time. One edited file still
triggers substantial work in dependent files. Profile that path before
changing the parser or the schema.

## End-to-end core timings

A is the release and B is cycle 4. Each cell gives the mean of two
observations per arm in A B B A order. Each process starts with an empty
data directory and runs all four steps. The machine was shared. The
three comparisons ran sequentially before the larger experiments.

| Corpus | Files / symbols | Forced s | Unchanged ms | Edit ms | Watch revert ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Synapse | 174 / 3,779 | 1.980 → 1.430 | 37.1 → 36.9 | 518 → 385 | 521 → 355 |
| VS Code base | 520 / 14,080 | 4.892 → 2.213 | 101 → 92 | 184 → 168 | 155 → 128 |
| VS Code base + editor | 1,447 / 45,087 | 15.199 → 7.226 | 460 → 314 | 2,657 → 1,503 | 2,563 → 1,349 |

| Corpus | Forced CPU s | Unchanged CPU ms | Peak RSS MB after build | Published DB MB |
| --- | ---: | ---: | ---: | ---: |
| Synapse | 1.938 → 1.397 | 36.8 → 36.6 | 68.3 → 70.6 | 18.18 → 17.75 |
| VS Code base | 4.748 → 2.155 | 98.7 → 90.5 | 102.4 → 103.2 | 57.37 → 55.83 |
| VS Code base + editor | 14.809 → 7.012 | 337 → 311 | 188.8 → 188.4 | 212.57 → 206.97 |

The last unchanged comparison showed a much smaller CPU change than
wall change. Treat differences as directional. These samples cannot
estimate tails. Memory and file sizes use decimal MB.

[The harness](cycle5.py) measures a forced core rebuild through
publication, a regular unchanged scan, then the same scan after appending
a self-calling function. It reverts that change via a synchronous
`WatchWorker.apply_batch`. OS caches remain warm. Timings exclude startup,
copying, writing the change, graph verification and watch event delivery.
Every process indexed zero files on the unchanged pass and one on each
change. All 12 processes agreed within each corpus on SHA-256 digests of
all symbol and relation columns ordered by ID at build and edit. Each
watch revert restored the initial digest. This checks graph rows only.
No application behavior or storage contract changed in this experiment.

## Reproduce

Apple M4, macOS 27.0.1, Python 3.14.4, SQLite 3.50.4, tree-sitter 0.27.0,
tree-sitter-language-pack 1.28.1. Use the same environment for all arms,
with local grammars installed, assertions enabled and a local VS Code
clone at `VSCODE_REPO`. Run from the repository root. The harness writes
only to temporary copies. Its JSON lines report seconds, host-native
`ru_maxrss` (bytes here), database bytes and optionally CPU microseconds.

```sh
export SYNAPSE_NO_IGNORE_BOOTSTRAP=1
d=$(mktemp -d)
pin=3677fc95d0132b38fd8e8b64b8946d4709499eca
mkdir "$d/A" "$d/B" "$d/syn" "$d/vscode"
git archive v0.7.0 src | tar -xf - -C "$d/A"
git archive a018c8e src | tar -xf - -C "$d/B"
git archive b6ee279 | tar -xf - -C "$d/syn"
git -C "$VSCODE_REPO" archive "$pin" src/vs/base src/vs/editor | tar -xf - -C "$d/vscode"
for corpus in syn base vs
do
  case "$corpus" in
    syn) root="$d/syn"; edit=src/synapse/core/workspace.py ;;
    base) root="$d/vscode/src/vs/base"; edit=browser/animatedValue.ts ;;
    vs) root="$d/vscode/src/vs"; edit=base/browser/animatedValue.ts ;;
  esac
  for arm in A1 B1 B2 A2
  do
    PYTHONPATH="$d/${arm%?}/src" python research/engine/cycle5.py "$root" "$edit" > "$d/$corpus-$arm.jsonl"
  done
  PYTHONPATH="$d/B/src" python research/engine/cycle5.py "$root" "$edit" --profile > "$d/$corpus-profile.jsonl"
  python - "$d"/"$corpus"-*.jsonl <<'PY'
import json, sys
from pathlib import Path
runs = [[json.loads(row) for row in Path(p).read_text().splitlines()] for p in sys.argv[1:]]
assert len(runs) == 5 and all(len(run) == 4 for run in runs)
for step in (0, 2, 3):
    assert len({run[step]['graph'] for run in runs}) == 1
PY
done
```

## Cycle 4 CPU samples

One additional instrumented run per input shared the machine with a
larger build. Wrappers time selected Python calls with the process CPU
clock. Numbers below are milliseconds, rounded. They include wrapper
overhead and exclude unlisted work. Reconciliation **includes**
dependent parsing, reference construction and relation writes.

| Forced | Total | Parse | Replace symbols and local relations | Reconcile | Create lookup indexes | Map |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Synapse | 1,503 | 563 | 152 | 219 | 28 | 19 |
| Base | 2,380 | 986 | 543 | 521 | 140 | 39 |
| Base + editor | 12,190 | 4,559 | 3,602 | 2,425 | 558 | 175 |

| Step | Total | Reconcile | Dependent parse | Relation write | Map |
| --- | ---: | ---: | ---: | ---: | ---: |
| Synapse edit | 426 | 369 | 191 | 76 | 21 |
| Synapse watch | 409 | 365 | 190 | 70 | 19 |
| Base edit | 161 | 83 | 11 | 15 | 38 |
| Base watch | 150 | 92 | 12 | 16 | 42 |
| Base + editor edit | 1,527 | 1,250 | 460 | 479 | 123 |
| Base + editor watch | 1,702 | 1,459 | 519 | 600 | 142 |

For the combined input the watch worker spent under 1 ms parsing the
changed source itself. The next experiment should count dependents and
verify whether changes confined to a function body can skip re-resolving
other files. Require parity with a fresh rebuild after body changes,
renames, imports and deletions. The existing watch test here adds and
removes a declaration. It cannot establish that narrower invalidation
is safe.

## Parse experiments

[parse_reuse.py](parse_reuse.py) ran the production forced build with
two alternative ways to supply parse results. These are exploratory
single passes, plain then cache then pool, while the full archive run
was active. Load varied considerably. All 15 build digests agreed
with the corresponding unmodified or edited graph from the comparison
above.

### Bounded reuse across copies

The first build fills a process-local LRU of 1,024 parsed sources.
The second build uses a different root and data key, with the same
one-file change as above. The lookup key is relative path, language
and exact bytes. The process uses fixed parser code, grammars and
queries. Both builds resolve references and write SQLite independently.

| Corpus | First plain / cached s | Second plain / cached s | Second hits / files | Peak RSS after second MB |
| --- | ---: | ---: | ---: | ---: |
| Synapse | 1.633 / 1.576 | 1.614 / 1.012 | 173 / 174 | 69.4 → 72.6 |
| Base | 2.876 / 3.447 | 2.774 / 2.184 | 519 / 520 | 95.6 → 106.9 |
| Base + editor | 12.059 / 14.385 | 12.521 / 11.802 | 0 / 1,447 | 185.3 → 215.5 |

The first two copies reused every unchanged parse. The third sequential
scan evicted entries before reaching them. Its timing difference cannot
be attributed to reuse. Entry count also leaves retained bytes unbounded.
Keep this offline. Test a byte budget and eviction resistant to sequential
scans. Any persistent cache must check parser, query and grammar versions
and verify invalidation across renames and edits.

### Process prefetch

Three spawned workers parse batches of 32 files in advance. The parent
rereads source, checks for exact byte equality, consumes results in
discovery order and remains the only writer. Startup, transfers and
shutdown count toward elapsed time. CPU sums parent and terminated
children. The largest child RSS does not measure concurrent memory.

| Corpus | Plain / pool wall s | Plain / pool CPU s | Pool parent / largest child MB |
| --- | ---: | ---: | ---: |
| Synapse | 1.633 / 1.509 | 1.555 / 2.518 | 62.8 / 48.1 |
| Base | 2.876 / 3.176 | 2.733 / 5.404 | 87.7 / 54.5 |
| Base + editor | 12.059 / 12.095 | 10.736 / 12.705 | 171.6 / 58.3 |

CPU rose on all three inputs. Keep the sequential writer and parser.
Measure transport and batch stalls before trying more workers.

## SQLite endpoint keys

[integer_keys.py](integer_keys.py) projects ordered stable symbol IDs
into a node table and each relation into its ID and two nullable
endpoints, with both directional indexes. The control stores text IDs.
The candidate stores local integers, retains the stable ID map, looks
up the requested target and joins back to return source IDs. All
ordered endpoint triples and query results matched, including nulls.

Each row gives two ABBA observations per arm, control then candidate
within a cell. In each process the four scratch builds read the same
local index. After one warm pass, time eight passes over the 64 highest
and 64 lowest nonzero fan-in targets. Each statement fetches up to ten
incoming rows ordered by relation ID, for 1,024 timed queries per build.

| Corpus | Projection MB | Build ms | Query p50 µs | Query p95 µs |
| --- | ---: | ---: | ---: | ---: |
| Synapse | 9.82 → 6.10 | 49, 43 → 39, 36 | 23, 24 → 18, 19 | 118, 118 → 84, 81 |
| Base | 29.60 → 20.96 | 196, 173 → 155, 159 | 23, 25 → 22, 22 | 263, 254 → 217, 187 |

The projections shrank 38% and 29%. These figures apply only to the
projected tables. The probe omits file data, other relation columns,
FTS, migration, update churn and writer compatibility. Next measure
the complete schema with explicit durable integer keys and test
delete/reinsert, rollback and old-reader behavior before considering
a migration. Do not expose local keys as public symbol identities.

### Reproduce the probes

Use each root and edit from the loop above for the parse experiments.
For the SQLite probe use Synapse and base with an isolated scratch
data directory and their locally built indexes.

```sh
export PYTHONPATH="$d/B/src"
export SYNAPSE_DATA_DIR="$d/data"
for arm in plain cache pool
do
  python -m research.engine.parse_reuse "$root" "$arm" "$edit"
done
for root in "$d/syn" "$d/vscode/src/vs/base"
do
  python -m synapse index "$root"
  python -m research.engine.integer_keys "$root"
done
```

## Full VS Code archive

One additional pair ran in B A order on the complete archive at the
same pin, with the normal crawler filters. The cycle 4 build indexed
16,734 files, 508,244 symbols and 2,499,492 relations. The host was
shared with other work including smaller probes during B. The gap
between wall and CPU time is substantial. Treat this single pair as
a scale check. Do not extrapolate a throughput guarantee.

| Engine / operation | Wall s | CPU s | Peak RSS MB | DB MB |
| --- | ---: | ---: | ---: | ---: |
| v0.7.0 forced | 395.42 | 310.84 | 1,602.9 | 3,282.20 |
| Cycle 4 forced | 216.54 | 150.50 | 1,680.9 | 3,196.69 |
| Cycle 4 unchanged | 54.20 | 10.04 | 1,680.9 | 3,196.69 |
| Cycle 4 edit | 92.55 | 33.74 | 1,680.9 | 3,241.95 |
| Cycle 4 watch revert | 82.46 | 39.90 | 1,680.9 | 3,243.25 |

The forced builds produced identical ordered symbol and relation
digests. Cycle 4 used 45.2% less wall time and 51.6% less CPU.
Peak RSS rose by 78 MB (4.9%) and published database size fell 2.6%.
Peak RSS is cumulative within a process. The edit added one declaration.
The watch revert restored the full build's graph digest. The unchanged
scan and the synchronous watch update both merit targeted profiling at
this size. Run them on a dedicated host before comparing latencies.

Reuse the environment and archive variables above. Run the release
only through the build and graph verification to bound the experiment.

```sh
mkdir "$d/full"
git -C "$VSCODE_REPO" archive "$pin" | tar -xf - -C "$d/full"
edit=src/vs/base/browser/animatedValue.ts
PYTHONPATH="$d/B/src" python research/engine/cycle5.py "$d/full" "$edit" > "$d/full-B.jsonl"
PYTHONPATH="$d/A/src" python research/engine/cycle5.py "$d/full" "$edit" --forced-only > "$d/full-A.jsonl"
python - "$d/full-B.jsonl" "$d/full-A.jsonl" <<'PY'
import json, sys
from pathlib import Path
b, a = [[json.loads(row) for row in Path(p).read_text().splitlines()] for p in sys.argv[1:]]
assert len(b) == 4 and len(a) == 1
assert b[0]['graph'] == a[0]['graph'] == b[3]['graph'] != b[2]['graph']
PY
```

## Integrated cycle 5 check

The full VS Code archive above was indexed again with `5a8c013`, including
the partial index and new Python resolver. The forced-only run used the
same measurement function with the extracted archive and a separate data
directory. One observation per build, warm OS caches and different levels
of host contention limit attribution. All three builds covered 16,734
files, 508,244 symbols and 2,499,492 relations.

| Engine | Forced wall s | CPU s | Peak RSS MB | Published DB MB |
| --- | ---: | ---: | ---: | ---: |
| 0.7.0 | 395.42 | 310.84 | 1,602.9 | 3,282.20 |
| Cycle 4 | 216.54 | 150.50 | 1,680.9 | 3,196.69 |
| Cycle 5 | 187.29 | 143.89 | 1,617.0 | 3,580.04 |

The integrated observation used 52.6% less elapsed time and 53.7% less
CPU than the release. The database grew by 9.1% versus the release and
12.0% versus cycle 4. Do not attribute the time difference between cycles
4 and 5 to adding a secondary index. The partial index has a creation cost.

An ordered row comparison against cycle 4 found identical symbols.
Exactly five Python sites changed in
`.github/skills/agent-host-logs/scripts/extract.py`. Four unqualified
calls kept their targets and moved from `unique-name` to `scoped`. The bare
`main()` at line 184 acquired the module definition at line 174. This
replaced one ambiguous relation with a scoped relation and a new row ID.
All other relation rows matched.

On the [seeded inspection workload](LOOKUPS5.md), the fresh cycle 5
snapshot returned 318 of 320 replies byte for byte. The single and triple
selecting the C++ fixture's `main` had 60 unresolved name hypotheses instead
of 61. The newly bound Python site left that list, changing the visible
page. Single p50/p95 were 4.77/24.06 ms and triple p50/p95 were
5.52/29.17 ms immediately after graph verification. The separate SQL
comparison holds the graph constant and produced all 320 replies unchanged.

To reproduce the forced-only stage from this checkout, use the same
source archive as above and run

```sh
PYTHONPATH=src python research/engine/cycle5.py "$d/full" "$edit" --forced-only
```
