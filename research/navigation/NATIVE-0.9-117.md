# 0.9 cycle 117 · SQLite readers during repair

**An open reader can block publication even when no other process
is rebuilding the index.** The [cycle 116 observation](NATIVE-0.9-116.md#open-reader)
reproduced on a one-function Python project. The installed 0.9.0
rehearsal wheel took 121.585 seconds to report a locked database.
The new wheel reported it in 5.381 seconds. After closing the reader,
the same MCP session recovered on retry in both runs.

## Cause

Synapse builds a temporary database under the workspace writer lock.
Before replacing the old database, it checkpoints the WAL and switches
to DELETE journal mode. An open SQLite reader can make the switch
fail immediately. Previously, [publication](../../src/synapse/core/index/schema.py)
retried the switch for one second. After the failed publisher released
the writer lock and discarded its temporary file,
[navigation](../../src/synapse/core/lifecycle.py) treated any SQLite
operational error as a competing repair. It then waited 120 seconds
for a writer that did not exist.

The switch now has a five-second retry window matching the configured
SQLite busy timeout. Only the busy switch retries. The staged database
and writer lock stay in place throughout. A SQLite error triggers a
readiness recheck. If the index still needs repair the caller sees an
error with the original cause. A failed daemon stop also surfaces
directly.

A caller losing the writer election still waits. The
[owner check](../../src/synapse/core/watch/supervisor.py) covers the
writer and daemon launch locks, including a freshly created lock
awaiting its PID. Allow one second without either owner for the
handoff. While ownership continues, the 120-second deadline can
still renew on writes to the temporary database. The wait never
takes the writer lock or removes its files. The SQLite schema,
writer contract, extraction fingerprint and MCP surface are unchanged.

## Installed replay

Each arm used a fresh workspace with a deliberately stale reference
fingerprint and a valid handle from the previous index. A read-only
connection read the journal mode. The timed interval started at
`synapse_inspect` after server initialization. In the two-client cases
the second stdio server issued its request after the first created
the temporary database. Timings are single observations on macOS
arm64 and include the slower response in each pair.

| Reader and clients | Seconds | Result |
| --- | ---: | --- |
| Closed before inspect | 0.512 | Source returned |
| Closed 1.5 s after staging began | 2.585 | Original request returned source |
| Held until the response | 5.381 | Locked database, retry succeeded |
| Two clients, released after 1.5 s | 2.571 | Both returned source |
| Two clients, held until both responses | 6.816 | Publisher reported the lock, waiter reported incomplete repair, retry succeeded |

On a blocked publication the reader still saw the old fingerprint.
After recovery every arm returned the expected source, passed
`PRAGMA integrity_check`, had a current reference fingerprint and
left no temporary database. These times do not bound indexing,
checkpointing, daemon startup or an entire MCP request.

The extra reader was deliberately held by the diagnostic client.
The [ordinary navigation test](../../tests/core/test_navigation_readiness.py)
retains Python references to the four SQLite connections opened by
a ready orient and inspect pair and verifies all four were explicitly
closed. Concurrent calls can overlap their read snapshots. This
experiment does not measure how often real projects encounter
long-lived readers.

## Replay

Use separate private environments for wheels sharing the same Python
version. For the new wheel follow the [offline preparation](NATIVE-0.9-98.md#reproduction)
for the binary host, omitting Go inputs and the source arm. Start
with an empty directory in `$root` outside the checkout. Place the
rehearsal wheel in `inputs/wheels`, resolve its dependencies into
`resolved` and copy the installed grammars to `inputs/grammars`.

```sh
.venv/bin/python -I research/navigation/pack91.py prepare "$root"
mkdir -p "$root/research/navigation"
cp research/navigation/native9[34].py "$root/research/navigation/"
sh research/navigation/host91.sh "$root" readers native117
.venv/bin/python -I research/navigation/pack91.py check "$root"
```

The [driver](native117.py) uses a 30-second guard per arm.
To reproduce the baseline separately, use the cycle 116 wheel,
run only the held arm and raise the guard to 150 seconds.
The original baseline used a separate offline environment with
the same stale-index fixture. Neither run used a model.

## Release checks

Both plugin manifests now use 0.9.6. The rehearsal 0.9.0 wheel
SHA-256 is `4b0b70e69c7a1d447e1c020915fe02f35fee57e152c1abf58154e4a0fb7c7c8a`.
The isolated build checked the source inventory, RECORD, both
plugin manifests and the wheel pin. Only the schema module, lifecycle,
watch supervisor and RECORD changed in the wheel relative to cycle 116.

The targeted suite passed 568 tests, including the
[multiprocess rebuild checks](../../tests/core/test_multiprocess_rebuild.py).
The Windows sharing-mode test was skipped on macOS. AnyIO emitted
its existing pytest deprecation warning. The first run inherited
`SYNAPSE_NO_IGNORE_BOOTSTRAP=1` from the replay and failed three
ignore-file checks. The full targeted rerun used the normal defaults.
Ruff, formatting and strict mypy passed on the six changed Python files.

GitHub returned no push or pull request runs for `7e2f74c`.
The working changes are unpublished. The [remaining release work](NATIVE-0.9-112.md#remaining-release-work)
includes platform CI on the actual revision and fresh plugin installs.
[Cycle 118](NATIVE-0.9-118.md) checked
a second active project during an upgrade from the released 0.8.0.
