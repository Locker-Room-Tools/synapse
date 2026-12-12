# Cycle 6 · Incremental indexing and integer relation keys

## Incremental indexing on the isolated engine branch

Keep two changes. During a write transaction, compare dependent reference rows
in insertion order before replacing them. Compare all 15 columns, including
confidence, resolution and usage. Any differing value, order or count takes
the existing delete and insert path. An identical sequence can skip every
index update. The full scan now also uses the watch worker's binding test.
If every changed file retains the same declaration IDs, names, qualified
names and kinds, skip general name-based invalidation. Still resolve changed
files and track import dependencies. Preserve broad invalidation on a changed
binding or deletion. When there is no work, skip global resolution tables and
reuse a valid repository map. A missing, malformed or outdated map still takes
the repair path.

The engine branch compared `83a67ea` and `34d9622` on VS Code base + editor
(1,447 files and 45,087 symbols). These results isolate the engine changes
before integration with other cycle 6 work. The baseline created the seed
database once. Each fresh process in ABBA order started with the same seed
and replayed the five steps below. Times exclude copying and hashing the
result rows. Each cell gives two observations per arm in milliseconds,
baseline → candidate. The host was shared and the two pairs are descriptive.

| Step | Wall ms | CPU ms |
| --- | ---: | ---: |
| Unchanged scan | 367, 344 → 97, 94 | 361, 338 → 96, 93 |
| Same-size body edit | 2,361, 1,768 → 475, 516 | 1,977, 1,680 → 466, 432 |
| Watch revert of body edit | 328, 350 → 347, 352 | 324, 335 → 340, 343 |
| Add one function | 1,969, 2,523 → 1,141, 1,076 | 1,868, 1,939 → 1,124, 1,046 |
| Watch revert of addition | 1,756, 2,312 → 1,095, 959 | 1,707, 2,106 → 1,059, 934 |

In `base/browser/animatedValue.ts`, the body edit changed `nowMs >= this`
to `nowMs <= this`. The declaration edit appended the cycle 5 recursive
function probe. Every step matched the baseline's ordered digest of every
symbol and relation column. The body edit left those graph rows unchanged.
Regression tests also exercise a body edit that changes outgoing references.
Watch timings measure synchronous batch application and exclude event
delivery. The body-only watch path already skipped dependents and showed
a small slowdown in this sample.

For the addition, process CPU inside reference writes fell from 683 and
743 ms to 60 and 55 ms. Dependent parsing still took about half a second.
The database ended at 227.36 MB versus 232.17 MB. Peak process RSS in MB
was 195, 120 → 120, 118. Only the first baseline included seed creation in
its high-water mark. Isolate that phase before drawing memory conclusions.
Next measure edit bursts and instrument dependent parsing on the full
checkout. Keep coverage for receiver shadows and import changes when
testing narrower invalidation.

## Integrated comparison with cycle 5

The final production changes at `18c8684` include the TypeScript resolver.
When only top-level TypeScript functions change, the writers track changed
names separately. They also revisit users of potential module exports on
edits that can change export eligibility or introduce a competing filename.
Other declaration changes still invalidate names across the edited file.

These are medians of four runs per version on the same 1,447 VS Code files.
Each version seeded its own graph because writer 17 intentionally changes
the stored edges. The order was A B B A B A A B. The last A of the first
block and first B of the second briefly overlapped. Host load varied.
The unchanged baseline ranged from 769 to 1,636 ms and the candidate from
125 to 926 ms. Treat these numbers as directional. One cold seed per
version is insufficient to draw conclusions about rebuild speed.

| Step | Wall ms, cycle 5 → 6 | CPU ms, cycle 5 → 6 |
| --- | ---: | ---: |
| Unchanged scan | 910 → 312 | 684 → 171 |
| Same-size body edit | 3,326 → 873 | 3,026 → 827 |
| Watch revert of body edit | 476 → 765 | 453 → 718 |
| Append function | 2,818 → 909 | 2,562 → 837 |
| Watch revert of addition | 2,495 → 827 | 2,284 → 706 |

The **body-only watch regression** needs follow-up. Median reconciliation
CPU rose from 259 to 450 ms, including 64 ms parsing dependencies. Repository
map refresh grew from 168 to 232 ms. Parsing alone cannot explain the
regression. Profile resolution tables and map refresh under controlled load
before adding persistent import caches.

Every step matched across repeats within each version. The final candidate
also matched independent forced rebuilds with and without the added function
across all symbol and relation columns. A separate comparison between
`973ae6b` and the narrower invalidation prototype held graph semantics
fixed. All 20 digests matched their corresponding steps. Dependent parse
CPU on addition fell from 1,357 and 1,751 ms to 93 and 85 ms. This comparison
preceded the on-disk competitor check.

## Integer endpoints

Keep this experiment offline. [The cycle 5 projection](CYCLE5.md#sqlite-endpoint-keys)
measured just endpoint triples. [The full replay](integer_full.py) uses the
production schema, triggers, FTS and secondary indexes. The candidate adds
an explicit auto-incrementing symbol key, retains unique stable IDs and
handles, and uses deferred foreign keys for both nullable relation endpoints.
A temporary mapping preserves keys of surviving IDs during file replacement.
The control stores both endpoints as text.

The harness first records production snapshots of a fresh index, an added
function and deletion of that whole file. For each scratch database it
loads the seed with deferred secondary indexes, then replays changed files
and relation and import-fact differences derived from the snapshots.
Snapshot preparation, finding deltas, WAL checkpoints and integrity checks
are outside timing. Timings cover SQL replay including commit. They exclude
parsing and reference resolution. Each arm ran twice in ABBA order.

| Corpus | Seed MB | After deletion MB | Load ms | Edit ms | Delete ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Synapse | 19.07 → 15.23 | 19.75 → 15.80 | 184, 586 → 185, 172 | 6.8, 28.6 → 6.0, 11.4 | 215, 472 → 169, 205 |
| VS Code base | 61.43 → 52.67 | 61.70 → 52.90 | 1,177, 1,038 → 1,167, 848 | 9.6, 13.0 → 6.9, 5.6 | 45, 42 → 36, 36 |

The edit touched one file in each replay. Deletion touched 43 files on
Synapse and four on VS Code base including the deleted file. The seed
shrank 20.1% and 14.2% respectively. Each build also ran the cycle 5 mix
of 1,024 warm queries, now returning up to ten complete incoming relation
rows with their original endpoint IDs. High host contention makes timing
attribution unreliable, especially the last Synapse control.

| Corpus | Query p50 µs | Query p95 µs |
| --- | ---: | ---: |
| Synapse | 40, 84 → 35, 47 | 155, 815 → 159, 225 |
| VS Code base | 50, 48 → 46, 41 | 611, 429 → 371, 352 |

All public rows matched after decoding, including nullable endpoints, and
all query digests matched. SQLite, foreign key and FTS checks passed at
every stage. A rolled-back file deletion preserved the seed digest. A WAL
reader held its previous file hash during each update and saw the new
state after ending its snapshot. A legacy query binding a stable string
directly to the endpoint column silently missed an existing edge in each
integer database. A rollout would need explicit reader compatibility,
writer fencing and rebuild testing. No production schema, key or writer
contract changed here.

## Reproduce

Use the [cycle 5 environment](CYCLE5.md#reproduce) with a local VS Code
clone and installed grammars. Run from this repository root with assertions
enabled. Both harnesses work on disposable copies.

```sh
export SYNAPSE_NO_IGNORE_BOOTSTRAP=1
d=$(mktemp -d)
mkdir "$d/A" "$d/B" "$d/syn" "$d/vscode"
git archive 83a67ea src | tar -xf - -C "$d/A"
git archive 34d9622 src | tar -xf - -C "$d/B"
git archive b6ee279 | tar -xf - -C "$d/syn"
pin=3677fc95d0132b38fd8e8b64b8946d4709499eca
git -C "$VSCODE_REPO" archive "$pin" src/vs/base src/vs/editor | tar -xf - -C "$d/vscode"
vs="$d/vscode/src/vs"
python -m research.engine.incremental "$vs" "$d/A/src" "$d/B/src"
PYTHONPATH="$d/B/src" python -m research.engine.integer_full "$d/syn" src/synapse/core/workspace.py
PYTHONPATH="$d/B/src" python -m research.engine.integer_full "$vs/base" browser/animatedValue.ts
```

For the integrated comparison, use a separate seed per writer contract.
Continue from the same directory and corpus prepared above. Use the
integration checkout for `research` and select each build through `PYTHONPATH`.

```sh
mkdir -p "$d/final" "$d/replay/A" "$d/replay/B"
git archive 18c8684 src | tar -xf - -C "$d/final"
for arm in A B; do cp -R "$vs" "$d/replay/$arm/tree"; done
export SYNAPSE_DATA_DIR="$d/replay/data"
for arm in A B B A B A A B; do
    src="$d/A/src"
    if [ "$arm" = B ]; then src="$d/final/src"; fi
    PYTHONPATH="$src" python -c '
from pathlib import Path
import sys
from research.engine.incremental import measure
measure(Path(sys.argv[1]).resolve())
' "$d/replay/$arm/tree" >> "$d/replay/$arm.jsonl"
done
```
