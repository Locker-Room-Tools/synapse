# Cycle 23 · Seeding an isolated Git worktree

**Keep this as a research prototype.** A ready index can save most of a
forced build for an identical checkout. Savings depend heavily on the files
that change. Each worktree still gets a full database. The experiment also
found two reasons to reject automatic reuse without additional safeguards.

## Paired measurements

Median elapsed milliseconds for eight pairs per row. The seeded total
includes SQLite backup and rewriting every `files.project_root`. The
copy column reports that portion separately. Percentages compare medians.

| Snapshot | Files | Branch | Forced | Seeded | Copy | Reduction | Seed wins |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| Synapse · Python | 174 | Same | 1420.5 | 54.9 | 33.8 | 96.1% | 8/8 |
| Synapse · Python | 174 | Edited | 1553.9 | 469.0 | 37.4 | 69.8% | 8/8 |
| Prometheus · Go | 166 | Same | 544.3 | 46.2 | 31.7 | 91.5% | 8/8 |
| Prometheus · Go | 166 | Edited | 550.6 | 478.7 | 28.6 | 13.1% | 8/8 |
| Tokio · Rust | 813 | Same | 2061.9 | 128.1 | 81.0 | 93.8% | 8/8 |
| Tokio · Rust | 813 | Edited | 2753.2 | 1585.0 | 88.0 | 42.4% | 7/8 |

All 96 target builds passed the checks below. Elapsed times varied
substantially between the two runs on this shared host. For edited Tokio,
forced medians rose from 1.85 to 5.43 seconds and seeded medians from
1.29 to 1.90 seconds. One seeded run was slower than its forced pair.
Treat the percentages as observations on these inputs. The absolute
times and the edited-branch gains in particular need a quiet-host repeat.

The identical copies occupied the same SQLite file sizes as fresh builds.
After edits the seeded files were 19.5, 22.1 and 61.3 MB, compared with
19.1, 20.9 and 58.5 MB for forced builds, in table order.

### What the comparison covers

- Use local regular-file [cycle 17 snapshots](CYCLE17.md#inputs-and-verification)
  of Synapse, Prometheus client and Tokio. Create a disposable Git repository
  for each and attach a linked worktree on a new branch. Build the donor
  once per run using the same interpreter, grammars and source revision.
- First index identical files. Then commit a move within one directory
  (one deletion and one addition) and append a function to another file.
  Rank files by incoming cross-file relations, then all incoming relations
  to symbols, then path. Move the first and edit the second. These stress
  edits can break imports. The comparison checks parity with a fresh build
  of the same bytes, independently of whether that branch compiles.
- Alternate forced and seeded builds in AB, BA, BA, AB order twice. Each
  build gets a fresh data directory. Seed only from the private donor via
  a read-only SQLite connection and the backup API. Run the existing
  incremental indexer against the entire target tree. It skips all files
  for identical inputs and indexes two files and removes one after edits.
- Timings cover indexing including metadata writes. They exclude donor
  construction, Git setup, verification and interpreter startup. This is
  a warm-process, warm-filesystem comparison against an empty database.
  It does not measure first MCP latency, watch contention, donor discovery,
  safe publication, disk exhaustion or a large branch switch.
- Compare all symbol and relation rows, file paths, languages and hashes,
  Python import facts and the stored repository map. Check workspace ID,
  metadata path, every file root, SQLite quick check, foreign keys and
  FTS5 external-content integrity. Compare six search probes by rank and
  stable ID, up to 100 matches each. SQLite rowids can change after edits.
  Recheck the donor at the end of each run.

## Failure controls and adoption

[Four tests](test_worktree_seed.py) exercise a moved import target, a
committed WAL update, a raw copy and a deliberately incomplete donor.

1. With an unmodified backup the incremental pass skipped all three files
   and retained the donor root on every row. The prototype rewrites roots
   and lets the indexer create fresh workspace metadata. No watch state,
   lock or usage marker is copied.
2. Deleting all relations while leaving a current extraction fingerprint
   produced a structurally valid but incomplete copy. The unchanged-file
   pass skipped all files, and graph comparison caught the omission.
   This is an injected fault. Its frequency in real caches is unknown.
   With a stale fingerprint committed in the WAL the backup captured
   the change and normal indexing rebuilt all three files correctly.

Before considering adoption, establish donor completeness and compatibility,
including extraction, grammar and writer versions. Stage a private snapshot,
reconcile it against target files and ignore rules, and publish atomically
under exclusive target ownership. Fall back to cold indexing on uncertainty.
Check changed ignore rules, large divergences, simultaneous writers and crash
recovery. Deleted donor content may survive in SQLite free pages, so also
assess data retention before moving caches between worktrees.

## Reproduce

The indexing source was `095a822`, with Python 3.14.4 and SQLite 3.50.4.
Use a POSIX development environment with Git and installed grammars. Run
from the repository root with absolute paths to the three snapshots.

```sh
python -m pytest -q research/engine/test_worktree_seed.py
for pass in 1 2; do
  python -m research.engine.worktree_seed "$SYNAPSE_ROOT" "$PROMETHEUS_ROOT" "$TOKIO_ROOT" \
    > "seed-$pass.jsonl"
done
```

[The harness](worktree_seed.py) emits one row per target build. Group by
`project`, `changed` and `reuse`. Times in JSON are seconds. Pair by pass
and zero-based `run` within each group.
