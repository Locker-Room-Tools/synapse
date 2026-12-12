# Cycle 10 · Watch edits that change the graph

Adding and then deleting exported recursive functions changed both the graph
and the repository map. On 1,447 VS Code base and editor files, median watch
time fell **15% for one file and 21% for four**. This compares `b81ec61` with
the isolated watch change at `9405875`. It covers local declaration changes
where the dependencies between files stay the same.

## Where the time went

In a profiled one-file addition, a repository map refresh took 242 of 424 ms
of process CPU. Sorting and grouping trusted cross-file references, matching
imports to files, and selecting examples repeated work across the workspace.
The same edit also changed the number of symbols in an area and could change
the ranking of trusted declarations.

Watch now reuses the previous bridges only when all these checks pass.

- The batch covers at most 16 existing files. Membership stays the same,
  dependent files retain their references and the stored map loads successfully.
- Every edited file retains identical import rows and exact or scoped outgoing
  reference rows targeting other files. The comparison includes site lines
  because a moved call can change a bridge example.
- No other file refers to an added or deleted symbol ID. This last lookup
  checks the existing target index even for dangling references. The symbol
  join can gain or lose an endpoint while the referring row stays identical.

The worker still rebuilds areas, counts, anchors and entrypoints on a graph
change. The prior shortcut for identical graphs remains in place. All checks
run on the same writer transaction. The schema and persisted format stay the
same.

## Measurements

The [replay](burst.py) appends a different exported function with a local
recursive call to each of four existing TypeScript modules. It measures the
one-file addition and deletion, then a four-file addition and deletion.
Each process restores the same seed. Eight processes ran A B B A B A A B on
a shared Apple M4 with Python 3.14.4, SQLite 3.50.4, tree-sitter 0.27.0 and
language pack 1.28.1. The forced verification ran concurrently with the timing
series. Wall time varied substantially, including one four-file baseline
addition at 1,038 ms.

| Median per batch | One file A → B | Four files A → B |
| --- | ---: | ---: |
| Wall ms, pooled | 529.1 → 450.3 | 642.1 → 510.0 |
| Wall ms, add | 518.7 → 456.5 | 690.6 → 578.6 |
| Wall ms, delete | 529.1 → 412.1 | 617.3 → 494.3 |
| CPU ms, pooled | 475.2 → 393.4 | 609.9 → 465.3 |
| Map refresh CPU ms | 299.8 → 164.7 | 311.1 → 164.2 |
| Reference reconciliation CPU ms | 122.6 → 127.4 | 214.9 → 213.4 |
| Peak RSS, decimal MB | 62.1 → 57.5 | 62.2 → 58.8 |

Pooled medians use eight correlated observations per arm and size. Add and
delete rows use four each. Timing covers synchronous batch processing and
excludes event delivery, edit writes and digest computation. The map refresh
timer excludes the reuse checks, which are included in batch totals. Peak RSS
is the process high-water mark and includes earlier digest checks.

All 32 graph and loaded-map digest pairs matched across builds at the same
step. Both deletions restored the seed. A separate candidate replay matched
a fresh forced index after each of the four steps. The [watch tests](../../tests/core/watch/test_incremental_facts.py)
exercise recursive additions and removals, changed entrypoints, moved call
sites, changed import-only bridges and dangling references.

## Reproduce

Use the [cycle 8 archive instructions](CYCLE8.md#reproduce) for the temporary
directories, pinned VS Code tree and local grammar cache. Substitute these
builds for A and B. Run the cycle 10 replay from the repository root.

```sh
git archive b81ec61 src | tar -xf - -C "$d/A"
git archive 9405875 src | tar -xf - -C "$d/B"
PYTHONPATH="$d/A/src" python -m research.engine.burst "$root" "$d/seed.db" > "$d/seed.json"
for run in A1 B1 B2 A2 B3 A3 A4 B4; do
  PYTHONPATH="$d/${run%?}/src" python -m research.engine.burst "$root" "$d/seed.db" \
    --declarations > "$d/$run.jsonl"
done
PYTHONPATH="$d/B/src" python -m research.engine.burst "$root" "$d/seed.db" \
  --declarations --verify > "$d/verify.jsonl"
python - "$d" <<'PY'
import json
import sys
from pathlib import Path
from statistics import median

d = Path(sys.argv[1])
expected = list(map(json.loads, (d / "verify.jsonl").read_text().splitlines()))
seed = json.loads((d / "seed.json").read_text())
assert len(expected) == 4
for arm in "AB":
    rows = []
    for run in range(1, 5):
        replay = map(json.loads, (d / f"{arm}{run}.jsonl").read_text().splitlines())
        for row, check in zip(replay, expected, strict=True):
            for field in ("files", "forward", "graph", "repo_map"):
                assert row[field] == check[field]
            for field in ("graph", "repo_map"):
                assert (row[field] != seed[field]) == row["forward"]
            rows.append(row)
    for size in (1, 4):
        group = [r for r in rows if r["files"] == size]
        print(arm, size, "wall ms", median(r["wall"] * 1000 for r in group),
              "CPU ms", median(r["cpu"] * 1000 for r in group),
              "map ms", median(r["phases_us"]["worker.refresh_repo_map"] / 1000 for r in group))
PY
```

Next profile changes that actually retarget cross-file calls. These still
recompute all bridges. Measure trusted incoming counts and anchor fallback
separately before considering more reuse.

## Integrated comparison

We repeated the same declaration replay with `b81ec61` and the integrated
cycle 10 engine, using one seed per writer contract. The TypeScript
changes alter the graph and map between builds. Two fresh processes per
arm ran in A C C A order. Each median pools four correlated observations
per arm and size, covering additions and removals. Each seed was built
on the same 1,447 VS Code files. No forced builds ran during these timed
steps. The host was shared.

| Median per batch | One file A → C | Four files A → C |
| --- | ---: | ---: |
| Wall ms | 381.0 → 255.1 | 451.8 → 292.8 |
| CPU ms | 363.1 → 239.3 | 407.5 → 280.8 |
| Map refresh CPU ms | 218.1 → 105.0 | 217.5 → 102.3 |
| Peak RSS, decimal MB | 63.3 → 61.1 | 63.6 → 63.4 |

Each addition changed both digests. Each removal restored its seed.
All 16 timed snapshots agreed between runs of the same version. A separate
four-step integrated replay with `--verify` compared both digests against
a fresh index after each batch. These timings apply to isolated declaration
changes. Changing a cross-file target can still require the full map.
