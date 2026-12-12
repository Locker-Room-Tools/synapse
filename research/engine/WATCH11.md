# Cycle 11 · Retargeted calls and import edits

The [watch worker](../../src/synapse/core/watch/worker.py) can reuse repository
map bridges when a call switches to another symbol in the same external file.
The reference graph and anchor rankings still refresh. Schema 7, writer 21
and the stored map format stay unchanged in this isolated experiment.

## Why the comparison works

Bridge counts and their ranking depend on imports and file pairs. Examples
also depend on which resolutions appear at which lines, including repeated
sites. The final relation ID tie breaker cannot distinguish two rendered
examples at the same line with the same resolution.

For small batches with stable membership and unchanged dependents, watch
first checks the stored rows as before. If outgoing rows differ but imports
and the number of outgoing rows agree, it looks up the old and new trusted
targets together in the writer transaction. All must resolve outside the
batch so the current snapshot identifies both the old and new target files.
Watch compares the multiplicities of each target file, resolution and site
line. A mismatch, a missing or edited target, or a changed import row forces
a full refresh. The existing incoming check for added or removed symbol IDs
still runs before reuse.

The [tests](../../tests/core/watch/test_incremental_facts.py) exercise a
changed trusted anchor with unchanged bridges, a switch to a different
target file with unchanged imports, moved examples, import-only changes
and dangling edges. They compare incremental snapshots with forced builds.

## Results

The [replay](burst.py) edits a disposable copy of 1,447 VS Code base and
editor files. In `screenReaderContentRich.ts` it switches the named import
and four `getActiveWindow().document` calls to `getActiveDocument()` from
the same module. The two-file batch also changes `screenReaderContentSimple.ts`
to use `mainWindow.document` and inserts a separate import from `window.js`.
This second edit shifts declaration lines and exercises full invalidation.
Each edit is followed by its reversal.

| Median per batch | Retarget only, A → B | With import change, A → B |
| --- | ---: | ---: |
| Wall ms | 633.3 → 459.0 | 1,282.9 → 1,545.1 |
| CPU ms | 553.5 → 396.6 | 1,154.1 → 1,282.4 |
| Map CPU ms | 297.7 → 168.6 | 283.9 → 314.0 |
| Reference reconciliation CPU ms | 116.3 → 126.7 | 785.9 → 869.8 |
| Peak RSS, decimal MB | 66.8 → 60.8 | 67.2 → 66.0 |

A is `0e5a95f`, B is `8a05140`. Four fresh processes per build ran in
A B B A B A A B order. Each median pools eight correlated observations
per build and batch size. Wall and process CPU include synchronous batch
handling and exclude edits and digest computation. Map CPU excludes reuse
checks. RSS includes prior digest work. The shared Apple M4 host ran Python
3.14.4, SQLite 3.50.4, tree-sitter 0.27.0 and language pack 1.28.1. The
forced verification and other jobs overlapped the timing series.

All 32 graph and loaded-map digest pairs matched the corresponding forced
rebuilds. Both edits changed the graph. Only the two-file case changed the
bounded map. Each reversal restored the seed.

The import case was 20% slower on wall time in this series. Individual B
batches ranged from 611 to 1,842 ms. Most CPU time was spent reconciling
references before the bridge check. We repeated the replay after forced
verification ended, with two processes per build in B A A B order.
The retarget median was 299.0 → 282.6 ms and its map CPU was 169.2 → 102.1 ms.
The import median was 633.8 → 871.4 ms, with 406.8 → 523.8 ms of reference
reconciliation CPU. All 16 additional comparisons agreed with forced builds.
These paired replays support a reduction in map work on retargets. Both
series showed slower import batches, with large variation even in phases
preceding the changed code. The cause remains unresolved.

Next measure how many dependent files need reparsing when an import shifts
declaration IDs. Test changes to imported bases and competing bindings
before narrowing invalidation.

## Reproduce

Use the [cycle 8 setup](CYCLE8.md#reproduce) for the temporary directory
`d`, empty A and B directories, local grammar cache and corpus `root` at
VS Code `3677fc95d0132b38fd8e8b64b8946d4709499eca`. Use these two builds
instead of the cycle 8 archives. Run from the repository root with assertions
enabled.

```sh
git archive 0e5a95f src | tar -xf - -C "$d/A"
git archive 8a05140 src | tar -xf - -C "$d/B"
PYTHONPATH="$d/A/src" python -m research.engine.burst "$root" "$d/seed.db" > "$d/seed.json"
for run in A2 B2 B3 A3 B4 A4 A5 B5; do
  PYTHONPATH="$d/${run%?}/src" python -m research.engine.burst "$root" "$d/seed.db" \
    --cross-file > "$d/$run.jsonl"
done
PYTHONPATH="$d/B/src" python -m research.engine.burst "$root" "$d/seed.db" \
  --cross-file --verify > "$d/verify.jsonl"
python - "$d" <<'PY'
import json
import sys
from pathlib import Path
from statistics import median

d = Path(sys.argv[1])
seed = json.loads((d / "seed.json").read_text())
expected = list(map(json.loads, (d / "verify.jsonl").read_text().splitlines()))
assert len(expected) == 4
for arm in "AB":
    rows = []
    for path in sorted(d.glob(f"{arm}[2345].jsonl")):
        replay = map(json.loads, path.read_text().splitlines())
        for row, check in zip(replay, expected, strict=True):
            for field in ("files", "forward", "graph", "repo_map"):
                assert row[field] == check[field]
            assert (row["graph"] != seed["graph"]) == row["forward"]
            assert (row["repo_map"] != seed["repo_map"]) == (row["forward"] and row["files"] == 2)
            rows.append(row)
    for size in (1, 2):
        group = [r for r in rows if r["files"] == size]
        assert len(group) == 8
        print(arm, size, len(group), "wall ms", median(r["wall"] * 1000 for r in group),
              "CPU ms", median(r["cpu"] * 1000 for r in group),
              "map ms", median(r["phases_us"]["worker.refresh_repo_map"] / 1000 for r in group),
              "reconcile ms", median(r["phases_us"]["worker.reconcile_affected_references"] / 1000 for r in group),
              "rss",median(r["rss"] for r in group)/1e6)
PY
```

For the follow-up, repeat the timed loop with `B6 A6 A7 B7` and use
`[67]` in the input glob and four observations per group. Reuse the same
seed and verification output.

## Integrated comparison

After the other indexing jobs finished, the same timed order on the
integrated engine (`775c20e`) reproduced all 32 graph and map snapshots.
Both arms started from copies of the same cycle 10 database. This measures
the worker on existing rows without an upgrade or a background daemon.
The integrated build includes the ordered parser and conservative handling
of missing inheritance fingerprints.

| Edit | Median wall ms | CPU ms | Map CPU ms | Reconciliation CPU ms |
| --- | ---: | ---: | ---: | ---: |
| Retarget | 440 → 302 | 418 → 277 | 225 → 128 | 80 → 71 |
| Import and retarget | 892 → 762 | 858 → 733 | 224 → 215 | 574 → 466 |

The map saving repeated on retargets. The combined import edit improved
in this run, reversing the earlier direction. Most of the difference
came from reconciliation. The import change still requires a full map
refresh, so do not attribute its timing to bridge reuse.
