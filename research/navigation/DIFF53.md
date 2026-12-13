# Cycle 53 · Concurrent changes during Git review

Run `python -m research.navigation.contention53` from the repository with
the dev and events extras, Python grammar and Git available on POSIX.
The script creates a private three-file repository, a detached watcher,
and a separate private review worker for each trial. It calls the same
worker transport used by the experimental server, without the outer
MCP transport. The fixture has one test calling the changed function
and 120 unrelated functions.

## Observations

In three rounds, alternate which mode runs first. Pass the watcher's
data directory as a possible donor in one mode and require a fresh
build in the other. Replace the changed file every 50 ms plus scheduling
and sampling time until the worker responds. Count distinct new indexed
content hashes observed over that interval. One observation can miss
several updates. The worker startup is included in the edit window.

| Trial | Edits | Observed new hashes | Reviews rejected | Quiet controls passed |
| --- | ---: | ---: | ---: | ---: |
| Donor offered | 171 | 9 | 3/3 | 3/3 |
| Fresh build | 257 | 17 | 3/3 | 3/3 |

Each active request reported checkout drift. Retrying in the same
session also failed closed. After waiting for the watcher to publish
the final hash, a new review returned the direct test and an identical
cached page. All six pairs retained the original watcher PID.

The busy interval covered worker startup and review, so this test
cannot establish an overlap with a particular SQLite transaction.
The experiment allows a certified copy to fall back to a clean build.
[Cycle 52](DIFF52.md) separately checks successful reuse. Host load
varied substantially during this run. Quiet first requests took
4.09–12.70 s with a donor and 3.98–8.82 s without one. Cached repeats
took 317–657 ms. Use these as observations only. Next instrument actual
copy decisions and transaction overlap on a stable host. Windows
process cleanup remains untested. Keep the tool experimental.
