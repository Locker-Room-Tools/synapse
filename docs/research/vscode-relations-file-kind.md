# A file-and-kind index for relation writes

The previous profile identified two per-file deletes whose cost grows with the relation table. We compared the published 0.6.7 wheel with the same wheel creating one additional SQLite index during normal schema initialization. Both execute the production indexing and incremental reconciliation paths. [Prior profile](vscode-cold-index-profile.md) · [0.6.7 writes](https://github.com/Locker-Room-Tools/synapse/blob/v0.6.7/src/synapse/core/index/writes.py)

```sql
CREATE INDEX IF NOT EXISTS idx_relations_file_id_kind ON relations(file_id, kind);
```

## Results

Cold wall time fell by 12–13% on 256 files, 38–42% on 1,024 and 76% on 4,096 (paired runs). The cold database grew by 8.4–9.0%. The 4,096-file result comes from one pair. The smaller samples have two pairs each, with reversed arm order.

| Files | Pair | Cold wall, baseline → index (s) | Process CPU (s) | Reference writes (s) | All relation inserts (s) | Cold DB, MiB |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 256 | 1 | 6.99 → 6.16 | 6.56 → 5.86 | 4.19 → 3.45 | 3.09 → 3.79 | 72.42 → 78.91 |
| 256 | 2 | 13.21 → 11.55 | 11.35 → 9.66 | 6.50 → 7.36 | 5.20 → 7.88 | 72.42 → 78.91 |
| 1,024 | 1 | 32.29 → 18.70 | 30.33 → 17.56 | 21.58 → 9.54 | 9.79 → 10.98 | 212.88 → 231.59 |
| 1,024 | 2 | 52.73 → 32.89 | 44.76 → 27.41 | 33.99 → 14.91 | 14.94 → 17.32 | 212.88 → 231.59 |
| 4,096 | 1 | 530.87 → 128.64 | 398.77 → 104.06 | 428.07 → 53.98 | 65.75 → 64.19 | 813.21 → 881.61 |

The baseline plan scanned the relation table for the file-only delete and searched by kind for the file-and-kind delete. The candidate selected the new index for both. In the 4,096-file pair, aggregate reference-write time dropped from 428.075 s to 53.98 s. Aggregate time in the nested relation-insertion helper was 65.75 s and 64.19 s across the two outer write operations. The cold run also writes structural relations during symbol replacement. These timers cannot assign the entire gain to an individual delete.

| Files | Edit, baseline → index (s) | Revert (s) | Remove (s) | Restore (s) |
| ---: | ---: | ---: | ---: | ---: |
| 256 | 0.203 → 0.163 | 0.200 → 0.174 | 0.170 → 0.149 | 0.194 → 0.157 |
| 1,024 | 0.990 → 0.755 | 0.723 → 0.522 | 0.817 → 0.594 | 0.621 → 0.534 |
| 4,096 | 22.090 → 22.200 | 19.739 → 9.959 | 23.889 → 7.581 | 18.652 → 5.576 |

The incremental table uses median wall times within each arm and size. On 4,096 files, editing this file took about 22 seconds with either schema. The other three incremental operations completed sooner with the candidate. A single edited file and process-level timings give limited evidence about user-visible watcher latency.

All 50 measured states passed the cross-arm normalized-row comparison, including the edited and removed states. Revert and restore reproduced the cold digests in each run. The three cold samples contained 70,688, 197,814 and 720,558 relations respectively. These measurements justify testing the index on the full tree. They leave the full-build gain and the one-time cost of adding the index to an existing populated database open.

## Corpus and method

Nested samples contain the 256, 1,024 and 4,096 lowest SHA-256 hashes of relative `src/vs/**/*.ts` paths. Matrix runs use separate interpreters with fresh source copies and empty data directories. A manifest asserts both filenames and contents. The 256-file corpus matches the previous profile. The host ran macOS 27 arm64, Python 3.14.4, SQLite 3.50.4, tree-sitter 0.27.0 and tree-sitter-language-pack 1.14.3. The OS page cache remained warm. A full baseline build shared the host with the sample runs. Host contention and cache order limit precision, especially on the smallest sample. [Pinned VS Code source](https://github.com/microsoft/vscode/tree/3677fc95d0132b38fd8e8b64b8946d4709499eca)

Each run times `index_workspace` on an empty database. Identical low-overhead wrappers in both arms record elapsed time in `replace_symbols_for_file`, `add_relations_for_file` and their nested insert helper. The outer wall timer includes schema initialization, resolution, commit, map refresh and metadata. The relation insert timer spans the helper's row-list materialization and SQLite `executemany` across both write methods. Summing that nested metric with either outer timer double counts work. Database size is the main file after a WAL truncate checkpoint. Timings exclude sample copying, checkpoints, ingestion of results and verification.

The remaining four phases incrementally index the same production file, `src/vs/platform/agentHost/common/logRedaction.ts`. The edit appends a function with a call. Revert restores the original bytes. Remove deletes the file, and restore puts it back. Each latency includes source discovery, hashing, affected references and the repository map. Normalized digests cover ordered file identity, language and content hashes, and all stored symbol and relation columns. Absolute workspace roots and file timestamps vary across copies. We compare equivalent phases across arms and compare both restorations against each arm's own cold output.

## Reproduce

Install the 0.6.7 wheel and dependencies above, then install the TypeScript grammar. Start with a new output file. Use the same checkout path for all runs. The CSV records each phase as it completes. [Runner](vscode-relations-file-kind.py) · [Measurements](vscode-relations-file-kind.csv)

```sh
for size in 256 1024 4096; do
    for arm in baseline index; do
        python docs/research/vscode-relations-file-kind.py "$VSCODE_CHECKOUT" "$size" "$arm" 1 results.csv
    done
done
for size in 1024 256; do
    for arm in index baseline; do
        python docs/research/vscode-relations-file-kind.py "$VSCODE_CHECKOUT" "$size" "$arm" 2 results.csv
    done
done
```
