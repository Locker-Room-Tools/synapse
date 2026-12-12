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
