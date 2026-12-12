# Cycle 29 · Branch reuse after idle shutdown

Cycle 29 covers automatic idle shutdown, real Git revision pairs, small
independent edits and restoration costs. Schema 7, writer contract 27
and the public MCP payloads remain unchanged. The optional local watcher
hint is consumed under the checkout lock. See the [implementation
notes](../../docs/architecture.md#branch-snapshots-in-a-running-watcher).

## Real Git history

[The replay](branch_history.py) clones a local repository into a temporary
directory. It creates two named branches from the selected revisions,
builds a clean reference per revision and compares two independent
indexes through A → B → A → B → A. Each settled index must match the clean
inputs, graph, repository map, Python imports and sampled ranked FTS
results. The verifier checks SQLite, foreign keys, FTS and workspace
identity. These pairs sample real trees from Synapse. They do not measure
the frequency of these transitions in a developer's day.

Each pair below gives **ordinary / snapshot-enabled process CPU ms**,
summed over the two switches in the column. The first round trip includes
the cost of saving both trees. The first five rows measured the cycle 28
implementation to test its selection policy. The last row is the
mixed-language case after the cycle 29 fix.

| A → B | Changed paths | First round trip | Second round trip |
| --- | ---: | ---: | ---: |
| Parent → `f236b71` | 5 | 2454 / 2393 | 2338 / 2374 |
| `v0.8.0rc1` → `0c768c0` | 21 | 7450 / 5369 | 7050 / 663 |
| `v0.8.0rc1` → `a09672a` | 49 | 10142 / 6792 | 9091 / 583 |
| Parent → `7419b35` | 67 | 6108 / 3830 | 5959 / 431 |
| First parent → merge `43f65f7` | 126 | 7948 / 5650 | 7370 / 445 |
| `v0.7.0` → `v0.8.0rc1` | 137 | 12054 / 8075 | 11583 / 680 |

No snapshots were created for the five-path edit. The other four initial
cases reused both copies, saving 27.9–37.3% over the first round trip and
90.6–94.0% over the second. Individual outbound switches can still cost
more, including a 7.3% increase on the 21-path case.

The release pair exposed a miss. New Go, C# and TypeScript inputs changed
the grammar set. The departing set could neither verify the other branch's
snapshot nor advance the original evidence after a watch edit. The old
path missed every return, at 12066 / 12399 and 11593 / 11524 ms. The
final replay hit all three returns and saved 33.0% on the first round trip
and 94.1% on the second. The new path verifies the previous
grammar identity before advancing a checksum. A failed physical digest
can be retried with the target crawl's languages. Neither attempt opens
the private SQLite copy until its full digest matches.

One run per pair on a shared macOS host. Process CPU excludes Git
subprocesses, initial builds and verification. The JSON lines also
record elapsed time, which varied considerably under concurrent load.
The ordinary sweep ran first. Replays use the watch sweep under its
normal lock and exclude polling latency.

## Two inexpensive controls

On the pinned Synapse snapshot, move a file containing one independent
function, then separately add eight tiny files with independent functions.
Both fit the prior rule. It retained about 38 MB per pair and spent
827 and 1024 ms CPU on the first round trips, compared with 251 and
343 ms for ordinary reconciliation. The new selection check reads
cross-file references to names in the affected paths for small batches.
It retained zero bytes on both controls. In the new paired runs ordinary
and adaptive CPU were 373 / 322 and 302 / 296 ms. Treat small differences
as noise. The goal here is to avoid the extra capture and disk use.

## Idle, rebase and merge checks

A detached watcher in a linked worktree slept four times. After each Git
switch three concurrent navigation calls searched for the changed
untracked declaration. All twelve found it. The first wake saved a copy,
the next three replaced the active database. Each settled graph matched a
clean build and the main checkout's graph stayed unchanged.

In a separate disposable repository, a conflict during a merge left
markers in an indexed Python file. Restoring the current branch applied
the on-disk conflict and matched a clean build. After a rebase changed
the tree, the old snapshot missed. Regression tests also cover deleting
the departing ref while asleep, corruption, stale checksums, disabled
cloning, changing grammar sets and private status fields.

## Storage

[The storage probe](branch_storage.py) uses a private SQLite backup. The
table gives median process CPU ms over three runs on Python 3.14 and
APFS. Copy and clone entries time private staging only. Compression
entries include reads and writes and give encoded size in decimal MB,
encode CPU and restore CPU. Each restore was byte-checked and then
modified to verify that the source remained unchanged.

| Input | Copy | Clone | zlib level 1 | Zstandard level 1 |
| --- | ---: | ---: | ---: | ---: |
| Synapse, 19.08 MB | 9.21 | 1.02 | 2.93 MB / 148.59 / 30.31 | 2.44 MB / 44.92 / 23.89 |
| VS Code base, 61.55 MB | 34.08 | 0.98 | 9.59 MB / 479.68 / 97.05 | 8.29 MB / 144.16 / 83.17 |

Production tries copy-on-write and falls back to copying. Verification,
reconciliation and publication are additional costs. The probe did not
measure physical block savings. Logical cache accounting remains
conservative. Linux FICLONE still needs a native filesystem run.
Zstandard saved 86.5–87.2% of the retained bytes but required additional
CPU and whole-buffer memory here. Keep compression in research pending a
bounded streaming design and measurements under actual cache pressure.

## Reproduction

Use an editable installation with local grammars. Pass a repository
containing both revisions. The storage probe takes paths to SQLite indexes.

```sh
SYNAPSE_NO_IGNORE_BOOTSTRAP=1 python -m research.engine.branch_history . v0.7.0 v0.8.0rc1
python -m research.engine.branch_storage "$SYNAPSE_INDEX" "$VSCODE_INDEX"
python -m pytest tests/core/watch/test_branch_snapshots.py tests/core/watch/test_idle*.py
```
