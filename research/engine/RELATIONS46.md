# Cycle 46 · Structural edges and single-call edits

The [cycle 45 replay](MULTI45.md) added one final `contains` edge in
Gin, Cobra and MediatR. The edge connects the package or namespace to
`Cycle45Probe`. The [previous writer](OFFSETS45.md) discarded both
structural edges and references on any structural change. In Cobra the
equal-width `getOut` to `getErr` edit also rewrote 536 references,
although only the first of them changed.

The [writer](../../src/synapse/core/index/writes.py) now keeps the
identical structural prefix during transactional reconciliation.
Appending or replacing an edge still replays references after the new
edges to preserve per-file rowid order. Truncation can keep later uses
for the reference pass. Any uses interleaved before the cut are removed.
Ordered inserts still let the last occurrence of a repeated ID win.

If a changed reference is followed by unchanged sites, the existing
guarded update can now write just that reference. A count mismatch,
another change beyond ID and coordinates, or a conflicting update still
falls back to ordered suffix replay. Schema 8 and writer contract 34
are unchanged.

## Writes and parity

Run [multi45.py](multi45.py) at `6e804b2` and `8273abe` with the same
archives, Python 3.14.4, SQLite 3.50.4 and locked dependencies as
[cycle 45](MULTI45.md). All 32 states per writer matched clean builds,
including per-file ordered rows, maps, import facts, FTS checks and
foreign keys. Digests agreed between writers. The following table
includes every edit with different row counts. Counts come from SQLite
row triggers, excluding FTS internals.

| Edit | Deletes / inserts before | Deletes / inserts after | Updates after |
| --- | ---: | ---: | ---: |
| Gin append | 509 / 510 | 276 / 277 | 0 |
| Gin removal | 510 / 509 | 1 / 0 | 0 |
| Cobra append | 779 / 780 | 545 / 546 | 0 |
| Cobra removal | 780 / 779 | 1 / 0 | 0 |
| Cobra call or restoration, each | 536 / 536 | 0 / 0 | 1 |
| MediatR append | 182 / 183 | 148 / 149 | 0 |
| MediatR removal | 183 / 182 | 1 / 0 | 0 |
| All 32 edits | 4,015 / 4,015 | 972 / 972 | 15,318 |

The earlier writer performed 15,316 updates. Symbol writes were
unchanged. A local SQLite differential run with seed 469 compared 25,000
edits to two-file databases, including repeated IDs across files and
interleaved structural and reference rows. Ordered per-file rows agreed
after both passes. The [writer tests](../../tests/core/index/test_symbol_index.py)
pin mutation counts, duplicate order and mixed input recovery.

## Paired timing

Use the [paired method](MULTI45.md#paired-follow-up-with-the-combined-writer)
on the three projects with changed mutation counts. A is `6e804b2`, B
is `8273abe`. Warm up once, then alternate which worker goes first across
eight sequences in ABBA BAAB order. Time only `WatchWorker.apply_batch`.
The table reports median milliseconds. The local driver and log are
`.ai/target.py` and `.ai/target.jsonl` in the cycle 46 relation worktree.

| Edit | Wall A / B | CPU A / B | Lower wall in B | Lower CPU in B |
| --- | ---: | ---: | ---: | ---: |
| Cobra call and restoration | 99.7 / 65.1 | 78.3 / 57.5 | 14/16 | 16/16 |
| Append, three projects | 124.3 / 125.5 | 97.4 / 89.1 | 15/24 | 21/24 |
| Removal, three projects | 121.2 / 85.5 | 96.8 / 70.5 | 21/24 | 24/24 |
| All four edits, three projects | 99.2 / 75.2 | 83.1 / 60.6 | 68/96 | 73/96 |

The strongest CPU evidence is for removals and the Cobra call.
Other tests and replays ran concurrently. MediatR wall time in
particular varied widely. An earlier four-sequence run on all eight
projects, before the mixed-order guard, gave median wall times of
166.6 / 165.7 ms and lower wall time in 78/128 pairs. These results
do not establish a general end-to-end speedup.

## Cross-file order

For the twelve edited states in the three projects, group relations
with a non-null endpoint by source and separately by target. Compare
the first 128 IDs in rowid order, using the [path cap](../../src/synapse/core/navigation/call_path.py).
All 21,284 outgoing samples matched. Of 24,531 incoming samples, 614
differed in order or membership. Membership changed in 15 of the 48
samples over the cap.

In each of the append, removal and restoration states, four targets
retained a `contains` edge in the first 128 in place of one reference.
These were Gin's `Context.Set` and Cobra's `Command`, `Command.AddCommand`
and `Command.Flags`. After the Cobra body edit alone, these three Cobra
targets exchanged 1, 1 and 26 references respectively. Each observation
counts a target once per state. The full relation sets matched.

Next check path recall on known callers of these targets. A stable
sampling policy should be measured before changing capped traversal.
The 969 remaining reference replays on append preserve file order.
