# Cycle 56 · The first WAL writer during Git review

The experimental [worker](review_worker.py) now skips donors whose SQLite
header does not advertise WAL. A fresh full index uses a rollback journal.
A long read transaction there can block the host's first switch to WAL.
The worker builds privately instead. A WAL candidate still passes through
the existing seed verification. This changes neither production profile.

Run `python -m pytest -qs research/navigation/test_review56.py` on POSIX
with the Python grammar and dev dependencies. The [test](test_review56.py)
creates a 78.3 MiB donor using 12,000 unrelated functions with padded
identifiers plus a function and its direct test. The guarded case starts
the first host writer after the private build acquires its lock. Three
controls bypass only the worker's donor filter and pause a real SQLite
backup after one page, as in [cycle 55](DIFF55.md). A new reader must
observe `SQLITE_BUSY` before the test releases the backup or cancels it.

| Trial | Host writer open | First reply from a new worker |
| --- | ---: | ---: |
| Guarded private build | 3 ms | 1,837 ms |
| Resume the pinned copy | 355 ms | 1,956 ms |
| Hold through timeout | Busy after 10,373 ms, retry 240 ms | 2,409 ms |
| Stop the worker and cancel | 1,080 ms | 1,360 ms |

These are single observations on a shared arm64 Mac with Python 3.14.4
and SQLite 3.50.4. The open interval ends before applying the batch.
The stalled control deliberately holds the reader. SQLite's 5 s busy
timeout can run again because the connection retry window starts after
the first failure. The constructor failed before recording any watch
intent. A fresh reader saw the original hash in DELETE mode and a clean
quick check. The test explicitly reopened the writer after release.

All four edits reached WAL with the expected hash and passed a fresh
quick check. Only the intended edit appeared in Git. Both resumed copies
verified the original seed. Every surviving session rejected checkout
drift, and a fresh worker returned the direct test and an identical
cached page.

## Cleanup and cost

Before the fix, stopping a pinned child with SIGSTOP and cancelling its
request left a private directory behind after SIGKILL. The [parent](review_mcp.py)
now owns a per-worker directory and removes it on close after reaping
the child. The test confirms SIGKILL after the one-second grace period,
cleanup before server exit, and refusal of further requests.

For a quiet control, repeat the same fixture with the edit made before
opening each review. Time the first direct `ReviewSession` reply with
a separate private store in each arm. Pass the original donor, then the
worker's filtered donor, then the filtered donor after switching the host
to WAL. These took 684, 3,480 and 658 ms respectively, excluding process
startup. The two copies reconciled with `force=False`, the filtered
rollback donor forced a full build, and the replies matched byte for byte.
A separate run including worker startup took 799, 3,140 and 949 ms
respectively and also returned identical replies. The filter sacrifices
first-review speed on freshly published full builds.

The header check cannot pin file identity across atomic replacement.
Next race replacement between selection and the first donor read.
The forced kill covered SQLite work, leaving Git subprocess trees,
parent termination and Windows cleanup untested. Keep the tool experimental.
