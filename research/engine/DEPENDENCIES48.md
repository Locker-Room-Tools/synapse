# Cycle 48 · Dependencies behind member calls

The [cycle 47 profile](MAP47.md) showed that a new declaration caused
87 additional parses in Dapper and 37 in pytest. Both counts fell to
zero for the same unrelated addition. Renaming a method with existing
callers still reparsed seven files in Dapper and one in pytest.

## Warm watcher replay

Each row shows the two medians in milliseconds for 16 pairs, with the
number of unedited files parsed during resolution. Compare `3b55491`
and `04d7808` within this run. Other jobs shared the host, so the
absolute times differ appreciably from earlier cycles.

| Project | Change and reversal | Extra parses | Wall | CPU | Faster wall pairs |
| --- | --- | ---: | ---: | ---: | ---: |
| Dapper | Body | 0 → 0 | 403.0 → 415.8 | 356.7 → 354.4 | 9/16 |
| Dapper | Unrelated class | 87 → 0 | 1,856.9 → 412.9 | 1,567.8 → 345.5 | 16/16 |
| Dapper | Rename method | 87 → 7 | 2,729.7 → 1,354.9 | 2,007.0 → 1,031.8 | 16/16 |
| pytest | Body | 0 → 0 | 117.3 → 115.6 | 107.0 → 104.7 | 9/16 |
| pytest | Unrelated function | 37 → 0 | 872.2 → 107.6 | 762.6 → 97.3 | 16/16 |
| pytest | Rename method | 37 → 1 | 908.1 → 248.7 | 824.3 → 217.2 | 16/16 |

The median speedups for declaration edits ranged from 2.0× to 8.1×.
Body edits already skipped dependents. There was no consistent wall
time benefit for them. The 96 pairs weight three edit types equally.
The distribution in a working editor may differ considerably.

## What changes in the index

A caller of `s.save()` can depend on the name `Sink` through an annotation
even when it never directly references that name. Writer 35 expanded the
names of surviving Python classes to their members. Adding an empty C#
class named `Sink` in another file exposed a gap. The shared resolution
pool gained a competing type. A clean rebuild weakened the Python edge
to `unique-name` while both incremental paths still reported `exact`.

Writer 36 records additional names actually consulted by resolution.
This includes missing lookups. Each file stores the final component of
each key once, omitting names already covered by its reference rows.
Long names and expressions have bounded digest keys. A partial SQLite
index supports the reverse lookup in batches of 500 keys. Updating the
file replaces the rows transactionally. Removing it cascades through
the file foreign key. Seed checksums already cover the fact table.

Both writers compare binding identities for Python and C# and retain
the C# method signature check. A change rechecks the union of direct
and indirect users. This is still a file-level decision. Common names,
changed stable IDs and edited imports can fan out to many callers.
The change preserves existing workspace-wide resolution semantics,
including competition between languages. A separate accuracy study
should decide which languages may share candidates.

## Storage cost

After a forced build of each project, sum SQLite page counts at 4 KiB
per page. Across the eight projects the databases grew from 26,883 to
26,963 pages, a total of 320 KiB (0.30%). The figures include the
partial index and exclude WAL files. Dapper gained 683 indirect rows
and 124 KiB, pytest 817 rows and 84 KiB, Click 186 rows and 24 KiB and
MediatR 281 rows and 72 KiB. Each Go and Rust database gained one
index page and no indirect rows. Other language mixes may differ.

## Reproduction and checks

Use macOS arm64, Python 3.14.4, the locked dev and events extras and
the local archives from [cycle 45](MULTI45.md). The [replay](multi45.py)
adds two optional renames, `PurgeQueryCache` in `Dapper/SqlMapper.cs` and
`parametrize` in `_pytest/python.py`. Each rename leaves the callers'
bytes untouched. The default CLI retains the original four edits.

```sh
export PYTHONHASHSEED=0
python -m research.engine.multi45 "$archives" --renames
python -m research.engine.multi45 "$archives" --project Dapper --project _pytest --renames --repeat 8
python -m pytest -q tests/core/watch/test_incremental_facts.py research/engine/test_multi45.py
```

For the paired run, use separate processes and isolated databases with
the same replay driver. Switch processes after each edit. Discard one
warm sequence and use AB, BA, BA, AB, BA, AB, AB, BA for the next eight.
Write the file before timing `WatchWorker.apply_batch` with
`perf_counter_ns` and `process_time_ns`. A wrapping mock counted calls
to `references.parse_source` in both builds. The measurements include
its overhead and exclude event delivery and navigation.

All 36 edited states across eight projects matched independent forced
builds, including file content, ordered symbols and relations, dependency
facts, metadata, fingerprints, FTS probes and integrity checks.
The 32 original states matched the previous writer on all compared
fields apart from the new dependency facts and writer fingerprint.
Both restored method states matched their pre-rename snapshots.
