# Cycle 27 · Worktree selection and returning to a branch

The production change in `f6e2c84` applies to a new linked checkout
when the main checkout has been edited since a clean build. The branch
snapshot experiment runs only in disposable repositories. There is still
one active database per checkout. Schema 7, writer 27 and the MCP contract
are unchanged.

## Choosing a worktree strategy

A small diff can move a declaration whose name occurs throughout the
graph. In the initial Prometheus client probe, only 51 of 166 files
referenced a name from the moved file. Those files held 61% of all
relations. Reconciliation actually parsed 81 dependent files, accounting
for 82% of relations, including the effect of the second edit.

The original 16-file overlap sample still rejects obvious divergence.
For an incremental donor the new check then enumerates filenames in
directories known to the donor. For paths missing on disk, it looks up
both simple and qualified declaration names. It counts the relation rows
of files that reference those names, once per file. At 60% of the donor's
relation rows, Synapse chooses a fresh build. The threshold is a heuristic
based on the first five projects. We checked it on six further projects
without retuning. Clean SQLite backups bypass this check.

The estimate can miss added declarations, ignore changes and edits within
existing files. Ambiguous names can overestimate the cost. The decision
cannot authorize unverified rows or skip the final target scan. SQL errors
and malformed donor paths cause a clean build. A malformed SQLite BLOB in
a path initially raised a JSON encoding error during testing. The production
path now rejects the donor before constructing the query.

### Cross-project replay

Each linked checkout moves the file ranked first by incoming links and
adds a declaration to the second. The main index has received a watch
edit. Each row gives process CPU milliseconds for a single call to
`index_workspace` in a fresh cache, in prior reuse, forced, adaptive order.
Each strategy must match on file inputs, symbols, relations, repository map,
import facts and sampled ranked searches. All 33 builds passed these and
the SQLite, foreign-key, full-text consistency and workspace identity checks.

| Snapshot | Prior reuse | Forced | Adaptive | Decision |
| --- | ---: | ---: | ---: | --- |
| Synapse | 1211.1 | 2615.7 | 980.3 | Reuse |
| Prometheus client | 1298.5 | 1300.4 | 1177.0 | Fresh |
| MediatR | 1487.7 | 1058.5 | 980.4 | Fresh |
| Tokio | 4821.0 | 5355.9 | 4551.6 | Reuse |
| VS Code base | 6407.9 | 6106.7 | 5492.6 | Fresh |
| chi | 584.9 | 432.7 | 455.0 | Fresh |
| Cobra | 593.8 | 409.8 | 445.5 | Fresh |
| FastMember | 328.3 | 188.0 | 221.4 | Fresh |
| serde_json | 600.7 | 646.1 | 633.1 | Reuse |
| Gin | 1191.6 | 907.2 | 909.5 | Fresh |
| Dapper | 2218.6 | 2124.1 | 2361.6 | Fresh |

The sum fell from 20.74 to 18.21 CPU seconds (12.2%) against prior reuse.
Nine rows were faster and two were slower. Dapper cost 6.4% more and
serde_json cost 5.4% more. On a shared machine, even repeats of the same
strategy vary materially. The Prometheus client controls differed by only
2 ms. The initial two-round experiment with a full path inventory and
reversed order in the second round saved 8.1% against prior reuse across
the same projects. These are selected move cases, not a workload average.

### Common cases and costs

The first prototype performed an extra crawl with full ignore handling.
Ten inventory-only trials with in-memory SQLite path lists on the five
original projects gave median CPU costs of 12.4–44.1 ms. Restricting the
walk to known directories reduced those medians to 3.2–13.2 ms. File bytes
and effective ignores remain the responsibility of the authoritative scan.

A separate 30-build check exercised matching files, one local edit and
the move on Prometheus client, MediatR and VS Code base, plus a TypeScript
export removal. All results matched. All seven non-move cases reused the
index. Their adaptive results cost 0.31–1.95 CPU seconds versus 1.02–5.96
seconds for a fresh build. Against prior reuse, individual changes ranged
from 8.5% faster to 26.6% slower. The slower Prometheus edit took 489 ms
versus 386 ms in that run. Measure the natural mix of edits before
extrapolating. The [cycle 25 harness](incremental_seed.py) still measures
unconditional reuse for historical comparison.

## Returning to a branch

[The prototype](branch_snapshots.py) keeps one immutable snapshot of the
original checkout with a default admission limit of 128 MiB. A verified
SQLite backup and its clean-build checksum belong to that workspace and
Git tree. Restoration checks identity, extraction and grammar compatibility,
copies into an empty private store, validates the copy and runs a normal
filesystem reconciliation. The working directory determines the result.
The prototype discards the database if the Git tree changes during the sweep.

Each project returns to A after a one-file newline edit, after the move
described above, and after the same move with a dirty return. The last
case uses detached HEAD, stages an edit, edits that file again and adds
an untracked declaration. A forced build provides the dirty reference.
A single A snapshot serves all three returns.

CPU milliseconds, one return per scenario and strategy. Each pair shows
ordinary reconciliation followed by restoration cost. Snapshot capture
is a separate one-time cost. Size is the additional database in MiB.

| Project | Small | Move | Dirty | Capture | MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| Synapse | 83.1 → 75.0 | 1053.1 → 87.6 | 1077.4 → 200.1 | 89.2 | 18.19 |
| Prometheus client | 101.2 → 86.2 | 1415.3 → 81.2 | 1469.5 → 180.2 | 106.3 | 19.91 |
| MediatR | 102.0 → 84.0 | 1730.6 → 80.1 | 1719.5 → 173.9 | 120.3 | 22.78 |
| Tokio | 256.3 → 218.0 | 3634.8 → 242.9 | 3619.1 → 537.0 | 318.3 | 55.80 |
| VS Code base | 140.0 → 208.4 | 5833.0 → 214.8 | 5662.4 → 417.1 | 312.9 | 58.91 |

All 30 return results matched the corresponding clean indexes. After the
move, a warm snapshot reduced CPU by 91.7–96.3%. Charging capture in full
to the first return still saved 83.2–91.0%. The dirty returns saved
81.4–92.6% with an existing snapshot and 73.1–87.1% including capture.
On the small edit no project recovered the capture cost in one return.
Even with a ready snapshot the small VS Code case cost 49% more CPU.
These are one-off trials on a shared machine.

The timers exclude Git checkout, initial indexing, result verification
and starting a daemon. The restore timer includes checking the current
tree twice. Process CPU excludes Git subprocess CPU. The JSON lines also
record elapsed time, which includes those subprocesses. All restores
run in an empty private store. The experiment excludes publishing over a
live database and waiting for readers. The retained snapshot size excludes
temporary space for a restored copy and SQLite sidecars.

### Safety and release decision

Tests cover the size cap, a mismatched workspace, another linked checkout,
a branch recreated at a different tree, a reset to the original tree,
detached HEAD, changed ignore rules, and truncated or damaged copies.
Additional disposable Git probes rejected a rebased tree and matched a
clean build of the files left by a merge conflict.

A forced switch immediately after scanning exposed a stale private result.
The prototype now checks the tree again before returning and rejects that
case. A tree check cannot detect every rapid sequence ending at the same
tree or edits made after the last file read. Production use still needs
watch event replay, an atomic handoff, tests with concurrent readers and
a shared eviction policy. Keep branch snapshots experimental. Measure
whether repeated expensive switches pay for capturing, keeping and
publishing a snapshot before allocating extra disk by default.

## Reproduce

Use Python 3.14.4, Git, installed grammars and regular-file snapshots from
the [cycle 17 panel](CYCLE17.md) plus [VS Code base](CYCLE24.md#reproduce).
The harnesses create temporary Git repositories and isolate the data
directory. JSON lines report seconds and bytes.

```sh
python -m research.engine.adaptive_seed --moves-only --rounds 1 \
  "$SYNAPSE_ROOT" "$PROMETHEUS_ROOT" "$MEDIATR_ROOT" "$TOKIO_ROOT" "$VSCODE_BASE" \
  "$CHI_ROOT" "$COBRA_ROOT" "$FASTMEMBER_ROOT" "$SERDE_JSON_ROOT" "$GIN_ROOT" "$DAPPER_ROOT"
python -m research.engine.adaptive_seed --rounds 1 \
  "$PROMETHEUS_ROOT" "$MEDIATR_ROOT" "$VSCODE_BASE"
python -m research.engine.branch_snapshots --max-mib 128 \
  "$SYNAPSE_ROOT" "$PROMETHEUS_ROOT" "$MEDIATR_ROOT" "$TOKIO_ROOT" "$VSCODE_BASE"
```
