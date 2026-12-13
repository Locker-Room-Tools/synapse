# Cycle 58 · Git review during WAL checkpoints

Under sustained writes, ordinary copies missed every time. The
[research worker](review_worker.py) now abandons stale copies sooner.
Across two runs this reduced cumulative staging from 629.2 to 260.0 MiB
(59% less). Quiet copies still verified, though their median times rose
in these runs. The production index and MCP surface are unchanged.

## Measurements

The [probe](test_review58.py) used a 26.2 MiB donor. A separate process
edited `lib.py`, committed the change through `WatchWorker` and alternated
PASSIVE and TRUNCATE checkpoints without sleeping. Each run tried 12
native captures followed by 12 forced ordinary copies. After stopping
the writer it repeated three quiet attempts per path in reverse order.

| Worker, run order | Commits | Native verified | Native ms | Copy verified | Copy ms | Copy MiB staged | Quiet copy ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Cycle 57 | 188 | 4/12 | 4.76 | 0/12 | 33.34 | 314.6 | 8.19 |
| Cycle 58 | 314 | 7/12 | 1.72 | 0/12 | 5.16 | 116.0 | 12.79 |
| Cycle 58 | 333 | 8/12 | 2.08 | 0/12 | 6.77 | 144.0 | 16.50 |
| Cycle 57 | 239 | 5/12 | 2.49 | 0/12 | 15.88 | 314.6 | 14.35 |

All 48 native database clones succeeded. Concurrent changes disqualified
24 candidates. Every surviving candidate passed `copy_workspace_seed`.
The native path is unchanged, so treat its varying hit rate as noise.
All 24 quiet attempts verified. Quiet native medians ranged from 1.77
to 2.73 ms. All 1,074 checkpoints completed and each final host passed
a fresh SQLite quick check and content hash comparison.

Times are medians for capture alone, excluding seed verification,
reconciliation and review. Staging sums logical file lengths before
verification, including rejected attempts. Native staging totaled
314.6 MiB per run with shared copy-on-write storage. These numbers
cannot establish device writes, peak disk usage or latency for a full
review. Verification takes time while the writer continues, so commit
counts differ. This stress test deliberately changes the checkout and
makes no claims about review answers during edits.

## Growth and fallback

[Cycle 57](DIFF57.md) charged the initial length against the 128 MiB
ordinary-copy limit, then copied to EOF. Appending four bytes to a
simulated WAL after measurement exceeded a reduced test limit by four
bytes even though the final check rejected the candidate.

The worker now copies at most each measured length in 4 MiB chunks.
Between chunks it checks the original donor file identities and times.
A short read, observed change or failed copy abandons reuse. The test
checks the bound, preserves the donor bytes and verifies that the
private rebuild runs with `force=True` and reports a direct test.
The final file check and seed verifier remain necessary because the
capture spans multiple files.

Run `python -m pytest -qs research/navigation/test_review58.py` with
the Python grammar and dev and events extras. The comparison used
the same probe with the worker from `353c166` and the revised worker
on a shared arm64 Mac, APFS, Python 3.14.4 and SQLite 3.50.4. The
ordinary path disabled cloning on APFS. Next measure intermittent
writes on Linux without reflinks. The prototype currently requires
POSIX and Windows cleanup remains untested.
