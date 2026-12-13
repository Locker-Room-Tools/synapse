# Cycle 42 D · Concurrent navigation after inactivity

## What broke

Only the request that advanced the last-used marker waited for a native
sweep. Other requests could query the old index while the first one
waited. On `f9cabd8`, two of four concurrent orientations returned no
match for a new function after a missed file event.

[Navigation readiness](../../src/synapse/core/lifecycle.py) now shares the
marker check and wait under a process-local lock per root. Each caller
still performs its own readiness checks. Other roots proceed independently.
Locks expire when no reader holds a reference. A second MCP process does
not share the lock.

When an active compatible event watcher has a pending resume, the first
caller tries a small read-only check. Compare the complete set of indexed
paths and SHA-256 hashes against current discovery. Reject changed,
missing, added or nonregular files, discovery errors and unreadable stores.
Cap the check at 64 indexed files, 512 directory entries and 1 MiB of
source. The 15 ms target is cooperative. A directory listing or filesystem
read can take longer. Verification failure retains the existing 300 ms
wait budget including time spent checking. The marker still prompts a
sweep even if verification succeeds. There is no filesystem snapshot or
guarantee that an edit racing the check will be visible.

## Missed notification under load

Repeat the [cycle 41 experiment](CYCLE41.md) on macOS, CPython 3.14.4.
Use a shared event watcher with six roots under continuous edits. At
second 36 create a function in a new file in the seventh root. Discard
one native notification batch for that file in each run and issue four
concurrent real `synapse_orient` requests for the new name in one process.
Finish after 67 seconds, check final markers and compare each index with
a forced rebuild.

| Metric | Cycle 41 | Shared wait and small check |
| --- | ---: | ---: |
| Correct first replies | 2/4 | 4/4 |
| Empty reply times | 26, 28 ms | none |
| Correct reply times | 227, 233 ms | 161, 163, 163, 163 ms |
| Separate SQLite visibility probe | 236 ms | 142 ms |
| Ignored writes / source replacements | 14,736 / 1,476 | 15,096 / 1,512 |
| Host CPU, one core = 100% | 88.48% | 87.05% |
| Final indexes equal to clean builds | 7/7 | 7/7 |

One burst per build, under variable load. These figures reproduce the
race and its mitigation. They do not predict the miss rate or prove a
CPU improvement. The shared-host replay used the watcher changes before
merging the independent language changes.

## Unchanged files

Run two dedicated native watchers side by side, one per build, on
identical one-file Python projects. Issue 150 warmup calls, then 1,000
orientations for the same name, wait 36 seconds and issue one more request.

| Metric | Cycle 41 | Cycle 42 |
| --- | ---: | ---: |
| Warm p50 / p95 | 3.24 / 5.16 ms | 3.24 / 5.17 ms |
| Watcher CPU over loop and pause | 49 ms | 48 ms |
| First reply after pause | 42.0 ms | 4.3 ms |

In separate runs alongside each loaded shared host, the first unchanged
reply took 158 and 18.5 ms respectively. The warm p50 values were 4.60
and 5.11 ms. There is no claim of faster warm navigation. Timing varies
with host load and the phase of the native wait. The local harness and
logs are in the cycle 42 worktree under `.ai/loss/`, `.ai/warm.py`,
`.ai/pair-*`, `.ai/baseline.log` and `.ai/candidate.log`.

Next test independent MCP processes and a large unchanged workspace.
Keep full-set verification or wait for the writer when a new file could
change the answer. A hash of one displayed source cannot rule that out.
