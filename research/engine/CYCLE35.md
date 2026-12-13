# Cycle 35 · Peak memory and first use of the shared store

## Concurrent wakeups

Compared the two permits from cycle 33 (`c743484`) with the additional
startup permit from cycle 34 (`5ae5832`) on macOS arm64, Python 3.14.
The shared mode stays opt-in. All measurements used temporary stores.
The daemon sampled its own unique set size (USS) and RSS with psutil
roughly every 40 ms. Samples exclude clients, other running processes
and the filesystem cache. A counter around the polling sweep confirmed
two and three simultaneous scans respectively.

The first set split the VS Code snapshot by sorted path, round-robin,
into four independent roots. It contained 16,734 files and 508,305
symbols. Each trial started a new host with four simultaneous requests.
The edited trials replaced or added one named TypeScript function per
file in 64 files per root while the host was stopped. After readiness
the probe checked the complete set of 64 marker names in each index.
The run order for edited trials was AB BA AB BA AB, A with two permits
and B with the startup reserve. Each trial shut down all sessions.

| Four roots, 256 changed files | Two permits | With reserve |
| --- | ---: | ---: |
| Median sampled peak USS | 169.38 MiB | 179.95 MiB |
| Largest sampled USS | 216.55 MiB | 227.66 MiB |
| Largest sampled RSS | 235.83 MiB | 245.38 MiB |
| Median time to all ready | 10.24 s | 9.21 s |

Two additional trials per layout with no edits peaked at 57.84 and
56.61 MiB USS respectively. A second set used the 4,183-file VS Code
partition with 135,249 symbols plus CPython (655 files), Tokio (813)
and Prometheus Go client (166). It changed 64 files in each language.
Two runs per layout gave peak USS of 135.62 and 182.05 MiB with two
permits, 156.86 and 180.41 MiB with the reserve. Some trials overlapped
other local workloads. These samples describe the measured workloads,
without establishing an upper bound or a throughput improvement.

Keep the reserve for now. Median peak USS increased by about 6% in
the first set. The [small-workspace wake experiment](CYCLE34.md)
showed a much larger relative reduction in foreground wait time.

## First use after upgrading

A cold shared store can reuse an inactive Git index through a native
copy-on-write clone. The source remains in place for older installations.
A hard link would let independent writers mutate the same SQLite file.
A conventional file copy would allocate another full database up front.
Neither is used as a fallback. Only database pages are cloned. The
existing staging and reconciliation pipeline checks the current files
and publishes its own metadata and watch session.

A disposable VS Code subset with 1,448 files and 45,088 symbols was
indexed with the installed 0.8.0rc2 CLI. On APFS, the first shared
build reused 1,448 unchanged files in 0.89 s. With a separate cold
destination after a declaration rename, it reused 1,447 files and
indexed one in 1.01 s. The original build took 7.45 s. These were
individual observations. The new database had a distinct inode, passed
SQLite quick_check and contained the new symbol. The old database
retained the original symbol and checksum. RC2 saw no shared PID and
its stop command left the shared session intact.

[Tests](../../tests/core/indexing/test_worktrees.py) cover equivalence
with a forced rebuild, stale or absent certification, source identity,
sidecars, locks, symlinks, hard links and failed clone cleanup. Linux
Docker storage did not support the native clone test. Test the Linux
success path on a reflink-capable filesystem before wider rollout.

An active watcher, a database with only a logical checksum, and a
filesystem without native cloning remain on the existing fallback
paths. Each store accounts for its logical file size. Changes can
eventually allocate two full copies. No old cache is deleted.

## Longer run

The first 90-minute probe stopped after six minutes because its keeper
had a six-minute idle timeout. Its replacement used a timeout longer
than the run, with an explicit check before launch. The probe verifies
that one host PID serves five rotating workspaces and a keeper. Every
round changes one declaration per workspace offline and again while
watching. It checks both replacements, stops the five sessions and
records settled USS, RSS, thread and descriptor counts. The replacement
finished on 2026-12-13 at 03:47:04 MSK and its host exited normally.

The 90-minute run completed 534 rounds, 2,670 workspace restarts and
5,340 verified symbol replacements across Python, Go, Rust, TypeScript
and C#. The 8,681 process samples all referred to one PID. Sampled peak
USS was 37.00 MiB. Every settled round returned to three threads and
seven open descriptors with the keeper active.

| Settled sample | Median USS, MiB | Median RSS, MiB |
| --- | ---: | ---: |
| Rounds 61–120 | 21.94 | 32.64 |
| Last 60 rounds | 21.90 | 32.96 |

The reporter used rounds 61–120 as its reference. Selecting by elapsed
minutes 10–20 instead gives 21.92 MiB median USS. After minute 10, all
five-minute median USS values were between 20.05 and 23.00 MiB. No
sustained growth appeared in this workload. The measurement covered
shared polling and repeated session teardown on macOS, with a different
workload and build from the later native event tests. Raw process logs
remain local in the cycle 35 worktree under `.ai/soak/night/`.
