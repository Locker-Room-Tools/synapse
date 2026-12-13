# Cycle 38 B · Repository maps after isolated edits

On 1,447 VS Code files, cProfile attributed 210 of 232 ms for one addition
to map refresh. Bridge collection took 95 ms and trusted anchor collection
55 ms. Renames already reused bridges but still ranked incoming references.

The watch transaction now updates area counts, restores area ordering and
reselects entrypoints for a single isolated file. It requires unchanged
dependents, no outgoing relations in either snapshot and no trusted incoming
references to old or new IDs. Higher-ranked kinds must already fill the
fallback declaration pool if any edited declaration could enter it. An
addition must also preserve the area partition and match no existing import.
Otherwise normal map refresh rules apply. No new persisted state.

## Worker timings

CPython 3.14.4 on macOS, disposable VS Code `src/vs/{base,editor}` copy
plus a root Python file containing `pass` to stabilize the partition.
1,448 files and 45,087 symbols before the addition. Time
`WatchWorker.apply_batch` after writing root `probe.py` with
`def unique_new_probe_0():` and an indented `pass`. Change the final
digit to 1, then remove the file through the worker before repeating.
ABBA order, three pairs per block, shared host under concurrent load.

| Median of six batches | d5abebe | Isolated update |
| --- | ---: | ---: |
| Add file | 355 ms | 41 ms |
| Rename function | 214 ms | 25 ms |

After each edit the stored map matched full recomputation. Independent
forced builds matched the map and SHA-256 digests of ordered symbol,
relation and Python import fact rows. Tests also cover an empty file
completing an import, repartitioning, entrypoint changes and fallback
anchor displacement.

These timings exclude filesystem detection and reconciliation. Additions
still scan the relation name index. Next measure how often real edits
qualify and profile the fallback on files with outgoing calls.
