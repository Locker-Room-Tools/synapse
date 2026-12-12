# Cycle 5 · When unresolved-name indexing pays off

## Who issues the lookup?

The agent selects symbols. Ordinary inspection in `_build_selected` asks
`ReadProjections.unresolved_references_by_name` once for every distinct
resolved selection, even when the name has no matches. A full five-row
page also needs an exact count. The count preserves omission evidence.
Orientation, continuations without plain selections, path, snippet and
line windows bypass this step. These are replay frequencies, not telemetry.

On the [64 two-hop questions](../benchmarks/CHAINS.md), a batch of the
endpoints made 128 lookups. Of those, 117 were empty and eight required
counts. Orientation plus path made zero. In the 232 Synapse sequences
with one initial inspection and one follow-up, 439 of 464 lookups were
empty. Selecting the ten most frequent names would overstate the usual
benefit on this corpus.

## Lookup incidence and share of core inspection

[The probe](lookup_cost.py) compares independent SQLite backups. Arm B
adds a partial index on `(to_name, kind, to_symbol_id, from_file_path, id)`
for unresolved reference rows. The leading columns permit an exact count
from the index. The last columns order the first five results without a
temporary sort. Both arms return identical compact JSON for each request.

The first run used the cycle 4 reader, including its original class peer
query. Each group warmed up once per arm. Uninstrumented timing and
instrumented lookup timing ran separately in ABBA ABBA order. Shares are
medians of four ratios, including row mapping. The random sample takes 240
functions, classes and methods with seed 42, then reuses them in 80 triples.
The last column counts names with at least 100 unresolved sites per lookup,
including repeated names. Both VS Code corpora use the same Git revision.

| Corpus and request group | Lookups | Empty | Count queries | Time share A → B | 100+ |
| --- | ---: | ---: | ---: | ---: | ---: |
| Synapse initial | 232 | 218 | 3 | 2.8% → 2.6% | 0 |
| Synapse follow-up | 232 | 221 | 7 | 2.9% → 2.4% | 0 |
| VS Code base singles | 240 | 144 | 72 | 11.2% → 3.9% | 17 |
| VS Code base triples | 240 | 144 | 72 | 14.2% → 4.7% | 17 |
| Full VS Code singles | 240 | 114 | 99 | 23.0% → 0.8% | 48 |
| Full VS Code triples | 240 | 114 | 99 | 40.3% → 1.2% | 48 |
| Full VS Code top ten | 10 | 0 | 10 | 87.7% → 8.9% | 10 |

The full backup grew from 3,196,690,432 to 3,580,538,880 bytes (+12.0%).
Building the index separately took 8.4 and 15.7 s in two shared-host
observations. The second measurement overlapped a large rebuild. The cost
of maintaining the index during edits remains workload-dependent.

## A second bottleneck

A profile of a method with no unresolved matches spent 71 of 74 ms
inside `class_method_peers`. Both its count and nearest-method queries used
`idx_symbols_kind`, scanning methods across the repository. Restricting
both statements to the existing `idx_symbols_file_id` index scopes the work
to the declaration's file. The result order and exact count stay unchanged.
A regression test checks both SQL plans.

On the identical full VS Code snapshot, a second experiment compared the
two original plans with both fixes. These are per-pass p50 and p95 in ms
over 240 singles or 80 triples. The two observations in each arm come from
one ABBA sequence. Each pass created its own process. Caches and other
activity affect timings. The elapsed time covers core inspection only.

| Metric | Original A1, A2 | Both changes B1, B2 |
| --- | ---: | ---: |
| Single p50 | 69.62, 68.04 | 4.01, 2.15 |
| Single p95 | 139.03, 103.26 | 8.75, 5.43 |
| Triple p50 | 137.06, 138.03 | 4.64, 4.29 |
| Triple p95 | 233.74, 235.38 | 26.91, 27.05 |

A third ABBA sequence kept the corrected peer plan in both arms. With
only the partial index varied, single p50 overlapped (3.1–4.3 ms without
versus 2.5–4.4 ms with the index). Single p95 fell from 26–83 to 5–8 ms.
Triple p50 fell from 11.3–11.7 to 4.6–4.9 ms and p95 from 64–66 to 27 ms.
Ordered response digests matched across all eight passes. A rough isolated
payback calculation divides 8.4–15.7 seconds of standalone creation by
the observed 23–24 ms saved per triple, about 350–690 comparable triples.
This excludes disk cost, writes, initial indexing and any change in
workload. It is not a universal break-even point.

Keep both changes. The class query explains much of the median gain. The
additional index materially reduces the tail on a large graph. Its cost
has little support on the small Python sample alone. Monitor write overhead
and consider a size policy only with more measurements around the crossover.

## Reproduction

Use the [cycle 5 inputs](CYCLE5.md) and local grammars. Preserve the full
index built with cycle 4 and its matching source tree. Point `snapshot` at
a closed, checkpointed copy of that database. Keep artifacts outside Git.
Use `--mixed` only with the pinned Synapse workspace.

```sh
export SYNAPSE_NO_IGNORE_BOOTSTRAP=1
d=$(mktemp -d)
mkdir "$d/old"
git archive 7f9fd92 src | tar -xf - -C "$d/old"
PYTHONPATH="$d/old/src:." python -m research.engine.lookup_cost "$full" --snapshot "$snapshot"
cp "$snapshot" "$d/A"
cp "$snapshot" "$d/B"
python - "$d/B" <<'PY'
import sqlite3, sys
from research.engine.sql_replay import CREATE_INDEX
with sqlite3.connect(sys.argv[1]) as db:
    db.execute(CREATE_INDEX)
PY
for control in "$d/old/src" "$PWD/src"
do
  for arm in A B B A
  do
    engine="$PWD/src"
    if [ "$arm" = A ]; then engine="$control"; fi
    PYTHONPATH="$engine:." python -m research.engine.lookup_cost "$full" --snapshot "$d/$arm" --prepared
  done
done
```
