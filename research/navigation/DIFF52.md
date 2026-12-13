# Cycle 52 · Cancellable review and a live donor

The [POSIX review experiment](review_mcp.py) keeps the cycle 51 tool
schema. A [private worker](review_worker.py) owns the checkout snapshot,
SQLite copy and cached page. The MCP event loop can receive cancellation
during synchronous parsing, SQLite work or a Git operation. The first
valid call starts the subprocess. Subsequent requests share it in order.

A request has 90 seconds once it acquires the session lock. An MCP
cancellation of the active call or a timeout stops the worker. Send
SIGTERM to let Git cleanup unwind, then kill the worker if it has not
exited in one second. Reap the child before releasing the lock.
Cancellation of a queued request leaves the active request alone.
Restart the server after cancellation, timeout, checkout drift or worker
failure. The server does not silently start a new snapshot for old
selectors. A forced kill can leave temporary files until the server exits.
This remains a research command for trusted, quiet POSIX checkouts.

## Controls

[Integration tests](test_review52.py) on macOS cover three cases.

- Start a real detached watcher on a temporary Git repository, wait for
  its first edit to appear, and open a review in another data directory.
  The certified copy succeeds without a forced rebuild. A second edit
  reaches the original index under the same watcher PID. The first
  review refuses the stale selection.
- Send a real stdio MCP cancellation after the private build has acquired
  its writer lock on a 12,000-function fixture. A later request gets a
  restart result and the private lock disappears.
- Force a short timeout against a sleeping subprocess. The worker must
  be reaped and the session marked closed.

Run `python -m pytest -q research/navigation/test_review52.py research/navigation/test_review_mcp.py`.
The [previous measurements](DIFF51.md) cover the direct handler. The
subprocess adds interpreter startup and IPC. The watcher test exercises
a live donor between writes. It does not characterize sustained write
contention or Windows process trees. Exercise these before considering
a shipped profile change.
