# Cycle 57 · Private donor capture for Git review

On a quiet 78.3 MiB rollback-journal donor the first Git review took
about one third of the time of a fresh build in two paired runs.

| Run | Private reuse | Fresh build | Separate capture only |
| --- | ---: | ---: | ---: |
| Focused fixture | 1,252 ms | 3,871 ms | 2.8 ms |
| Review suite | 3,297 ms | 9,861 ms | 12.4 ms |

Each arm started a new worker. The direct test and cached replies were
byte-identical. An additional in-process run timed capture separately,
verified reuse (`force=False`) and returned the same answer. The host
kept its original hash and DELETE journal mode.

## What changed

The [worker](review_worker.py) captures the database, metadata, seed
stamp and any WAL under its private store before opening SQLite. It
tries the existing copy-on-write helper and allows ordinary copies for
up to 128 MiB of measured file sizes in total. This experimental limit
leaves room for the fixture while avoiding a second large physical copy
on filesystems without cloning. Growing files can exceed the initial estimate.

A rollback journal, missing required file, linked file, copy failure
or observed change in file identity, size, mtime or ctime disqualifies
the candidate. SQLite rebuilds the WAL index privately. The worker never
copies shared memory. These checks cannot prove a consistent multi-file
snapshot. The existing `copy_workspace_seed` still checks compatibility
and verifies the backup digest or logical row checksum. A miss leads
to a private rebuild. A verified seed still goes through filesystem
reconciliation and checkout checks. The worker drops staging after the
first reply is computed. Parent cleanup covers a killed worker.

## Watcher and replacement checks

The [first-writer race](test_review56.py) holds a real backup after one
page. With a private donor the host entered WAL in 2 ms, matching the
fresh-build control. A repeat with a stronger assertion opened in 5 ms,
committed the edit and passed a fresh quick check **before** the backup
resumed. The direct host reader from [cycle 56](DIFF56.md) still caused
a busy timeout at 10,436 ms when held. The other direct controls resumed or killed the reader. These
are deliberate stalls. All arms published the edit, passed a fresh quick
check and returned the direct test on retry.

The [replacement and checksum tests](test_review57.py) cover three more cases.

- Replacing a WAL database with a DELETE database between selection
  and ordinary copy. The changed inode disqualified the candidate.
- Replacing the host after capture. Seed verification succeeded even
  with the replacement held under `BEGIN EXCLUSIVE`.
- A real rollback journal during a write, a live WAL containing the
  watcher's commit, and a private copy with its file rows deleted.
  Only the intact WAL candidate passed verification.

Run `python -m pytest -qs research/navigation/test_review*.py` on POSIX
with the Python grammar and dev and events extras. Observations above
are individual runs on a shared arm64 Mac with Python 3.14.4 and SQLite
3.50.4. Both quiet pairs tried reuse first. First-reply timings include
worker startup and exclude the outer MCP transport.

This remains a research worker change. Direct `ReviewSession` callers
still choose their own donor. The portable copy path was forced on macOS.
Linux filesystems, Windows cleanup and sustained WAL checkpoint churn
remain unmeasured. Next compare reuse rates and disk cost under checkpoint
load on a filesystem without cloning.
