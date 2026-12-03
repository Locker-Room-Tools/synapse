# Upgrading the relation index while a watcher is active

Synapse 0.6.7 can hold a write transaction for longer than the default five-second SQLite busy timeout. Creating a secondary index from a navigation reader also acquires a write lock. Three schedules on the full VS Code database distinguish these two directions of contention. [Cold-build measurements and corpus](vscode-full-relation-index.md)

## Initial implementation

| Schedule | Observation |
| --- | --- |
| Reader starts creating the index, then the source file changes | The edit landed 27 ms after the first observed progress inside the DDL. The reader returned the expected class. The original watcher persisted the edit and its revert, with zero recorded errors. |
| Watcher begins the file write before the reader opens | With a handler that defers the optional DDL on `SQLITE_BUSY`, the reader returned the class while the index was still absent. A fresh reader later created it. The original watcher persisted the edit and its revert with zero recorded errors. |
| Watcher is poised to write when the reader acquires the DDL lock | The original watcher timed out in its file upsert and exited with `database is locked`. The reader succeeded and created the index. The watch journal held an unfinished intent. |

The third schedule used one synchronization point. A SQLite trace hook paused the old watcher just before its first `INSERT INTO files` VM program. The candidate then opened the index and called the usual `synapse_orient` function. After its first 50,000 VM instructions inside the index build, the driver let the watcher proceed within 3 ms. The candidate DDL ran at normal speed. The watcher exhausted its busy timeout. Deferring DDL only when the reader itself encounters a busy error therefore leaves the opposite lock ordering exposed.

## Fixture and checks

Each run started a real released 0.6.7 foreground polling watcher on an isolated copy of the pinned VS Code checkout, using Python 3.14.4, SQLite 3.50.4 and macOS arm64. Each copied database started from the 0.6.7 baseline with 16,733 files, 508,239 symbols and 2,499,488 relations. The harness remapped the workspace metadata and absolute project-root column before the first sweep. The first idle sweep had to complete. Poll interval was one second.

The edit appended two uniquely named functions in `src/bootstrap-cli.ts`; the caller invokes the other function. A successful edit required a matching SHA-256 file hash, both symbol rows and the invocation relation with the correct caller and target name. The revert had to restore the original hash and remove those rows. The two successful initial schedules preserved the database inode, the indexing timestamps of all 16,732 other files, and the original watcher PID. At the end, ordered normalized file rows and all symbol and relation rows matched the published full-build checksums. SQLite's query plan selected the new composite index for the per-file, per-kind delete.

## Watch-lock handoff

The revised candidate requested a graceful stop of the incumbent, acquired the workspace watch lock to install the index, and started a replacement watcher. The replay used the ordinary navigation function in fresh processes. We ran each schedule on its own full copy and started two independent navigation callers. Each caller asked for `MainThreadCommands`.

| Schedule | Both readers observed complete after first caller started | Owner of edit | Owner of revert |
| --- | ---: | --- | --- |
| First caller starts the DDL; edit and second caller arrive after SQLite's progress signal | 20.7 s | Replacement watcher | Replacement watcher |
| Incumbent starts the write transaction; both readers arrive during that transaction | 140.0 s | Incumbent watcher drains its transaction before stopping | Replacement watcher |

All four callers returned the original class handle, `s_Uq7Ku7w-cVSRZE2LDA-O2w`. Each trial ended with one live replacement owner and zero errors in its status. The incumbents exited successfully. In the first trial a second detached startup lost the workspace lock and logged `WatchAlreadyRunning`; both clients completed successfully. These elapsed times include navigation, process startup, waiting for the active writer, and host contention. They illustrate the possible wait on the first request during an upgrade.

To reproduce the schedules, use the baseline database from the full-corpus benchmark, a disposable source copy and separate data directories. Start the released watcher with `synapse watch start --foreground --poll-interval 1` and wait for an idle sweep. In the first schedule, install a SQLite progress callback on the candidate connections and trigger the edit and second client after 50,000 VM instructions inside the index DDL. In the second, trigger both clients from the old watcher's first file-upsert SQL trace and let the transaction proceed. Verify the resulting database with fresh read-only connections. Stop the replacement after the revert check. The first caller and its competitor invoked the MCP tool function directly; no client-side transport deadline was imposed.

Both revised schedules preserved the database inode and every unaffected file timestamp. After each revert, the normalized file data and every symbol and relation row matched the original full-database checksums. The replacement daemons were stopped after verification. [Per-trial results and hashes](vscode-live-relation-upgrade.json)

These two schedules exercise ownership and correctness on one macOS host. The trials overlapped on independent copies, so the times describe those runs and include variable machine load. An unusually long in-flight write or a client with a shorter tool timeout can still require a retry.
