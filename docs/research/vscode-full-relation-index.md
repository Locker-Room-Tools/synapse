# Per-file relation index on the full VS Code corpus

Adding a SQLite index on `relations(file_id, kind)` reduced cold indexing wall time from 1 h 50 min 16 s to 7 min 21 s in one full-corpus comparison. The candidate used 8.22% more database space. Both arms produced the same 508,239 symbols and 2,499,488 relations across 16,733 files with zero failures. [Measurements and checksums](vscode-full-relation-index.json) · [Benchmark script](vscode-full-relation-index.py)

| Metric | Baseline | Candidate |
| --- | ---: | ---: |
| Wall time | 6,616.405 s | 440.512 s |
| Process CPU time | 4,322.048 s | 331.241 s |
| Database size | 3,043,897,344 B | 3,294,228,480 B |

Wall time decreased by 6,175.893 s (15.02× speedup) and process CPU time by 13.05×. The additional index occupied a net 250,331,136 bytes. File, symbol and relation digests matched, as did the persisted repository map, its version and the reference fingerprint. The measured savings justify testing the index as a production change; separate migration and concurrent-writer checks would still be needed before shipping it. A first cold query can still wait several minutes for full readiness. [Sample-size series and incremental results](https://github.com/Locker-Room-Tools/synapse/blob/385f003/docs/research/vscode-relations-file-kind.md)

## Method

The two arms use the same installed Synapse 0.6.7 wheel, macOS arm64, Python 3.14.4, tree-sitter 0.27.0 and language pack 1.14.3. We used the original pinned VS Code archive and the same ignore configuration as the navigation study. The input has 16,733 indexable paths after applying default rules and excluding one Dart fixture. Each arm hashes every relative path and its bytes before timing the build. [Corpus and exclusion details](vscode-command-navigation.md)

Baseline runs the released schema. In the candidate process only, the research harness appends `CREATE INDEX IF NOT EXISTS idx_relations_file_id_kind ON relations(file_id, kind)` to the schema before opening any database. Both runs use fresh data directories on the same volume. Elapsed and process CPU times cover the entire `index_workspace` call, including schema initialization, reference persistence and the repository map. Verification runs outside the timer. Database size counts SQLite pages. The OS file cache remains warm, and the shared machine also ran smaller research jobs. Baseline ran first. The candidate began only after the control completed its output checks. This gives one descriptive full-build pair without an estimate of run-to-run variance.

The end-state check compares four portable file columns (ID, path, language, content hash), every symbol column and every relation column, ordered by primary key. This excludes file timestamps and the absolute workspace location. It measures logical content; SQLite page layouts are expected to differ. The sample-size series also exercises incremental edit/revert behavior.

## Adding the index to an existing database

A separate one-off DDL probe used an APFS clone of the closed 0.6.6 full database, SQLite 3.54.0 and the same index definition. Index creation plus a truncating WAL checkpoint took 8.95 s and added 229,949,440 bytes to the original 3,043,819,520-byte file. Repeating the idempotent DDL took 0.000020 s. The delete plan selected the new composite index for both equalities. This measures a schema addition to existing relations. A release changing symbol extraction can trigger an additional full rebuild.

## Reproduction

Use the archive of VS Code commit `3677fc95d0132b38fd8e8b64b8946d4709499eca` as extracted on macOS, with the grammars for Synapse 0.6.7 installed. Both invocations must use the same source directory and a distinct, nonexistent data directory. On a fresh checkout, save the following ignore file to reproduce the Node and Rust bootstrap presets and the fixture exclusion:

```gitignore
.pnpm-store/
.yarn/
.turbo/
.parcel-cache/
storybook-static/
*.min.js
*.bundle.js
*.rs.bk
/extensions/vscode-colorize-tests/test/colorize-fixtures/test.dart
```

```sh
python docs/research/vscode-full-relation-index.py "$VSCODE_CHECKOUT" "$BASELINE_DATA" > baseline.json
python docs/research/vscode-full-relation-index.py "$VSCODE_CHECKOUT" "$CANDIDATE_DATA" --candidate > candidate.json
python -c 'import json; a,b=[json.load(open(k+".json")) for k in ("baseline","candidate")]; assert a["manifest_sha256"]==b["manifest_sha256"] and a["tables"]==b["tables"]'
```
