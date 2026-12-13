# Cycle 54 · A watcher commit during the SQLite copy

The [overlap test](test_review54.py) controls the point at which the
watcher publishes a second edit. [Cycle 53](DIFF53.md) established
that files changed during the worker request. It could not tell
whether a commit happened during the donor transaction.

Start a real detached watcher on a private Git fixture. Wait until
a first edit has a published hash. Use the resulting incremental
donor for a separate review session. The test pauses the review at
one of two points, replaces the source atomically and waits for a
fresh reader to see the new committed hash in the donor. The writer
keeps its PID. Both the row copy and the checksum run unmodified.

| Commit timing | What the private reader observed | Index action |
| --- | --- | --- |
| After obtaining the stamp, before the first transaction read | The new data failed verification against the old stamp | Discard the seed and build from scratch |
| After copying files, just before copying symbols | The verified copy retained the original file hash | Reconcile the copy with the latest edit |

The second case uses a SQLite trace callback on the private connection
and requires an active transaction. In both cases the private index
contained the new hash before the session rejected the checkout change.
A new session returned the direct test. A partial seed never supplied
a successful answer. Three consecutive paired runs passed on macOS.

Run `python -m pytest -q research/navigation/test_review54.py` with
the Python grammar and the dev and events extras. This isolates the
incremental row copy in the review handler. The full-build backup,
process cancellation under lock contention and Windows cleanup remain
separate experiments. Next race a full-build backup against a commit
and record verified copies, fallbacks and time to a usable retry.
