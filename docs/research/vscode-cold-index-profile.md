# Where cold indexing spends time on a VS Code TypeScript sample

A cold Synapse 0.6.7 index of 256 VS Code files took 9.49 s median (three plain runs). Across two profiled runs, persisting reference rows took 55–57% of total elapsed time. The parser took 20% including tree-sitter and model extraction. A separate read-only probe on the archived full index found an expensive per-file lookup worth testing on larger builds.

## Timings

| Scope | Profile 1, s | Profile 2, s |
| --- | ---: | ---: |
| Whole index | 8.39 | 9.16 |
| Per-file parsing and symbol writes | 2.98 | 3.05 |
| ↳ Parsing inside that stage | 1.70 | 1.79 |
| Cross-file reference reconciliation | 5.05 | 5.79 |
| ↳ Building reference relation objects | 0.35 | 0.45 |
| ↳ Preparing, deleting and inserting reference rows | 4.63 | 5.27 |
| Repository map | 0.08 | 0.06 |

The indented rows are included in their parent. The uninstrumented runs took 10.78, 8.85 and 9.49 s elapsed and 8.92, 8.07 and 8.12 s process CPU. The profiled runs took 7.95 and 8.44 s process CPU. Across the whole profile, SQLite connection methods accounted for the largest exclusive times. In the first run, `executemany` took 4.29 s and `execute` 1.57 s. In the second, they took 4.78 s and 1.67 s. These methods cover multiple SQL statements. The profiling does not separate storage latency from SQLite execution.

## A file lookup in the full index

For every changed file, `replace_symbols_for_file` deletes old relations by `file_id`. Later, `add_relations_for_file` deletes reference rows by `file_id` and `kind` before inserting replacements. These predicates also run when building a cold index. The archived full VS Code index has 2,115,351 reference rows. Its SQLite plan for the first delete scans `relations`, and the second uses `idx_relations_kind` for all matching reference rows. [Write operations in 0.6.7](https://github.com/Locker-Room-Tools/synapse/blob/v0.6.7/src/synapse/core/index/writes.py)

We queried the archived 0.6.6 database read-only with SQLite 3.50.4. For `mainThreadCommands.ts`, selecting IDs with the second predicate returned 35 rows. SQLite called its progress callback 10,576 times at 1,000 virtual-machine instructions per callback. Adding an equality predicate on the same path in `from_file_path` selected `idx_relations_from_file_path`, returned the same 35 IDs and used fewer than 1,000 instructions. This measures row lookup on one completed index. It does not time the delete, writes or an entire build, and the two path fields need not be equivalent for other writers.

**Next experiment.** Compare an index on `relations(file_id, kind)` with the current schema on fresh 256-, 1,024- and 4,096-file samples. Record total wall and process CPU time, delete plans, relation insertion time, database size and normalized row parity. Check incremental replacement and removal too. The new index could increase insert costs. A separate fresh-database variant could skip proven redundant deletes and preserve the existing incremental path. First establish which costs grow with corpus size before extrapolating to the hour-long build or selecting lazy stages.

## Reproduction and limits

Use Python 3.14.4, Synapse 0.6.7 with its release lock, tree-sitter 0.26.1, language pack 1.14.3 and the installed TypeScript grammar. The script selects the 256 smallest SHA-256 hashes of relative `src/vs/**/*.ts` paths from the pinned tree and asserts the hash of the manifest with file contents. Each run gets a fresh interpreter, source copy and empty data directory. Copying, output hashing and verification sit outside the index timer. The OS file cache stays warm. All five outputs contain 9,414 symbols and 70,688 relations with identical normalized file, symbol and relation digests. [Pinned VS Code tree](https://github.com/microsoft/vscode/tree/3677fc95d0132b38fd8e8b64b8946d4709499eca) · [Script](vscode-cold-index-profile.py) · [Raw timings and profiles](vscode-cold-index-profile.jsonl)

```sh
for mode in plain profile plain profile plain; do
    python docs/research/vscode-cold-index-profile.py "$VSCODE_CHECKOUT" "$mode"
done
python docs/research/vscode-cold-index-profile.py "$ARCHIVED_FULL_INDEX" probe
```

These macOS arm64 runs shared a host with other local work. Two profiled runs happened to be faster than the plain median. They support within-run attribution only. The sample omits most symbol candidates and cross-file edges of the complete tree. The earlier full build used tree-sitter 0.27.0 and Synapse 0.6.6. It has no stage timings. [Full baseline](vscode-command-navigation.md)
