# Cycle 45 · Byte offsets and reference writes

Changing the first `new Error` to `new TypeError` in the
[VS Code caller](MAP44.md) changed 5,079 of 6,272 relations. The
[parser](../../src/synapse/core/indexing/parser.py) includes the absolute
byte position in every reference ID. Of those changes, 5,077 affected
only the ID. One also changed a byte column and the edited site changed
its target spelling. On the full checkout the edited site also changed
resolution. A four-byte shift therefore dominated the cost of the
[previous suffix rewrite](WRITES44.md).

## Guard and fallback

The [writer](../../src/synapse/core/index/writes.py) still compares the
ordered prefix and accepts changed structural edges only via a rebuild.
Inside a transaction it now tries one full row update at the first changed
reference and a batch of ID, line and column updates after it. The batch
requires equal lengths, at least one following move and exact equality of
every other field after the first changed site. Rows keep their rowids.
The incoming records supply all IDs and coordinates directly.

If a later site differs in any other field or either sequence ends early,
the writer replays the suffix. A conflicting ID skips an update. A short
update count also triggers replay from the original first differing row,
which removes any partial updates and keeps the last occurrence of each
ID in input order. No schema, identity, extraction or writer contract change.

[Writer tests](../../tests/core/index/test_symbol_index.py) cover mutation
counts, metadata, aligned shifts and collisions with the prefix, an earlier
update or a pending old ID. [Both incremental paths](../../tests/core/watch/test_relation_edits.py)
compare against forced builds after a changed call shifts the next one.
An extra local SQLite differential run matched 5,000 randomized sequences
against the previous writer, including collisions across files.

## Full checkout measurements

Use the [cycle 44 four edits](MAP44.md) and 16,734-file store with
CPython 3.14.4 on macOS arm64. Compare only the two reference writers,
A from `a012d22` and B from `703c0fe`, without any cycle 45 symbol changes.
Use one process, cloning the closed clean store per ABBA block. Warm with
one sequence per block, then time two more. Repeat separately on one
store after a warmup, one sequence per block in BAABABBA order. Time
`WatchWorker.apply_batch` and the nested reference writer, including
consumption of its input. Medians in milliseconds, eight observations
per cell per writer.

| Setup and edit | Watch wall A / B | Watch CPU A / B | Reference wall A / B | Reference CPU A / B |
| --- | ---: | ---: | ---: | ---: |
| Clones, body and restore | 1,763 / 1,155 | 1,481 / 1,038 | 345 / 100 | 313 / 95 |
| Clones, export and removal | 1,020 / 1,119 | 915 / 1,017 | 20 / 20 | 19 / 19 |
| Shared store, body and restore | 1,058 / 969 | 996 / 903 | 256 / 85 | 250 / 80 |
| Shared store, export and removal | 797 / 939 | 738 / 848 | 17 / 17 | 16 / 16 |

The reference writer improvement repeated under different host loads.
The unchanged export control also varied by 99–142 ms at the worker
level, so the end-to-end effect is uncertain. Direct SQLite triggers on
the full body edit counted 5,079 updates with no inserts or deletes.
The previous writer deleted and inserted 5,079 each. Across all four
states, serialized maps and ordered symbol, relation and import rows
matched on the caller, direct importer and 107 dependencies. After the
last restoration on the second B clone, all 2,499,731 relations matched
the clean build on every column and physical rowid. The foreign key
check was clean.

A broader attempt to collect updates throughout an unaligned suffix
increased median reference CPU from 159 to 214 ms when a body edit added
calls. The guarded version exits at the first subsequent metadata
difference. In a separate warm ABBAABBA run on the caller plus ten
Synapse Python files, adding calls and undoing them cost 270 / 271 ms
of reference CPU, while the aligned TypeScript edits cost 279 / 104 ms.
The additional calls replaced the first `new Error` with
`new Error(makeMessage()) || new Error`.
Three Python revision transitions per block (source changes from
`5c769bd` to `0da1d5f` to `a012d22` and back) had the same median
reference mutation count for both writers. Their median reference CPU
was 84 / 77 ms. All per-file graph, import, symbol and map digests agreed.

## Capped cross-file samples

The first body edit from a clean store preserved the physical order of
this file's relations relative to other files. The old writer moved
the changed tail to the end of the database. Across 935 distinct resolved
target IDs of the caller, 294 incoming prefixes differed only in order.
Of 20 targets exceeding the [128-row path cap](../../src/synapse/core/navigation/call_path.py),
11 differed in membership. Each version had 124 rows outside the other's
sample, including 117 scoped invocations and seven unique-name invocations.
The new sample retained these rows from the edited file. The old sample
included rows from other files instead. All 889 sampled `registerSingleton`
invocations had the same file sequence.

Path traversal sorts eligible edges **after** applying the row cap.
A different capped sample can affect a path search even with the same
graph. This comparison measures sample membership only. Next compare
path recall using known chains through high fan-in targets before
considering a history-independent sampling order.
