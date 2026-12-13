# Cycle 55 · Cancelling Git review during a full backup

Run `python -m pytest -qs research/navigation/test_review55.py` with
the Python grammar on POSIX. The test pauses a real SQLite backup
after one page in a separate review process. The host publishes a
new file through `WatchWorker.apply_batch`. A separate reader checks
the committed hash before the test lets the review proceed.

- **Cancel** while another connection holds `BEGIN IMMEDIATE`. The
  worker exits, the private directory disappears and the closed
  session refuses another request.
- **Resume** after the commit. The old snapshot passes seed verification.
  Checkout drift prevents returning stale test evidence.

A fresh process finds the direct test in both cases. Three paired
runs on a busy Mac took 1.39–2.28 s after cancellation and 1.55–2.45 s
after resumption, measured from starting a fresh worker to its first
answer. These figures include Python startup.

This exercises an existing WAL donor. An initial run against a freshly
published rollback-journal database blocked the first writer switching
to WAL and hit its lock timeout while the reader was paused. Bound that
first-open delay on a large donor before enabling review by default.
Forced termination and Windows cleanup are still untested. The review
tool remains research-only.
