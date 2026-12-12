# Cycle 7 · Watch body edits

On the [cycle 6 workload](CYCLE6.md), the median synchronous watch revert
fell from **841 to 381 ms** across two runs per arm. A separate burst of
ten edits per process gave **398 to 160 ms** across 20 edits per arm.
Both runs exclude filesystem event delivery. These are isolated engine
results for `105fa8b` and `979e6d8`, before integrating other cycle 7 work.

## What changed

Reconciliation always supplies structural facts. The separate name index
served only the fallback for callers without those facts. Drop that scan
and stream IDs, kinds and qualified names from SQLite. The resolver already
sorts each candidate list. Keep the full set of declarations so an unrelated
shadow or a competing type can still prevent an invalid resolution.

For one existing file, the watch worker compares every symbol and relation
column in ID order inside its write transaction. It reuses a valid map
only if these rows match and reconciliation rewrote no dependent references.
The file hash, symbols and references still go through normal indexing.
A missing or invalid map, membership change or larger batch takes the full
refresh path. No new persisted data or schema change is needed.

[Watch tests](../../tests/core/watch/test_watch_core.py) cover a TypeScript
export reassignment that leaves the edited graph unchanged but removes a
trusted caller bridge. An equal-length caller edit changes just the outgoing
relations. Both maps match fresh derivation. Other cases exercise broken
map repair and addition or removal of a file without declarations.

## Measurements

The corpus matched the previous local base + editor archive byte for byte
(1,447 files, 45,087 symbols, 192,639 relations). The [replay](incremental.py)
started each fresh process from a common baseline seed in A B B A order.
Each cell lists both observations for A followed by both for B, in ms.
The host was shared. Timings outside the watch body step varied too much
to establish improvements for full scans or declaration edits.

| Step | Wall ms | CPU ms |
| --- | ---: | ---: |
| Unchanged scan | 370, 218 → 239, 489 | 171, 115 → 201, 340 |
| Same-size body edit | 634, 749 → 783, 672 | 609, 669 → 735, 643 |
| Watch revert of body edit | 975, 706 → 290, 473 | 879, 669 → 281, 410 |
| Append function | 1,062, 894 → 705, 1,363 | 993, 856 → 658, 1,096 |
| Watch revert of addition | 763, 701 → 716, 885 | 715, 661 → 625, 747 |

Each of the 20 snapshots matched its corresponding baseline step on ordered
symbol and relation digests and the loaded map. A separate forced candidate
rebuild also matched each distinct state (original, body edit, addition).
Verification and the initial seed are outside the timings.

| Watch body CPU phase | A, ms | B, ms |
| --- | ---: | ---: |
| Reconciliation, inclusive | 536, 416 | 244, 371 |
| Fallback name index | 179, 148 | 0, 0 |
| Read symbol facts | 86, 63 | 46, 69 |
| Build structural lookups | 104, 81 | 73, 134 |
| Parse dependents and imports | 92, 63 | 59, 98 |
| Refresh repository map | 305, 223 | 0, 0 |

A separate cProfile trace of the forward edit in each arm showed one edited
file parse, two dependent parses and four TypeScript export parses. The
17 export lookups read and hashed four files. The batch-local module cache
already absorbs repeat lookups. Keep the source hash and competing-file
checks. Next measure lookup construction on a full checkout and the cost
of graph comparisons on unusually large individual files.

## Reproduce

Use the [cycle 5 environment](CYCLE5.md#reproduce) from the repository root.
Run with assertions enabled and a local VS Code clone.

```sh
d=$(mktemp -d)
mkdir "$d/A" "$d/B" "$d/vscode"
git archive 105fa8b src | tar -xf - -C "$d/A"
git archive 979e6d8 src | tar -xf - -C "$d/B"
pin=3677fc95d0132b38fd8e8b64b8946d4709499eca
git -C "$VSCODE_REPO" archive "$pin" src/vs/base src/vs/editor | tar -xf - -C "$d/vscode"
python -m research.engine.incremental "$d/vscode/src/vs" "$d/A/src" "$d/B/src" --verify-forced
```

For the supplementary burst, restore the baseline seed before each fresh
process in B A A B order. Reuse one worker for five alternating pairs of
the same body edit and revert. Time only each synchronous batch, including
the first one. Check graph and map after the tenth update. All four final
snapshots matched the original. Per-process wall medians in execution order
were 160, 397, 401 and 163 ms. Pooled median CPU fell from 390 to 157 ms.
The ten edits in one process share warm caches and are correlated.

## Integrated watch replay

The combined engine and TypeScript changes use writer 18. We compared
`105fa8b` and `5f74e1f` on separate copies of the same archive with their own
forced seeds. We ran four fresh processes per build in A B B A B A A B
order using the cycle 6 integrated procedure. The first run of each build
is included. Keep within-run comparisons separate from the absolute times
in the earlier cycle and the engine-only experiment above.

| Step | Median wall ms, 6 → 7 | Median CPU ms, 6 → 7 |
| --- | ---: | ---: |
| Unchanged scan | 237 → 93 | 107 → 92 |
| Body edit via scan | 508 → 392 | 496 → 387 |
| Body revert via watch | 390 → 176 | 385 → 172 |
| Append function via scan | 489 → 409 | 476 → 394 |
| Remove function via watch | 404 → 321 | 391 → 312 |

The single-file watch revert ranged from 383–438 ms before and 161–192 ms
after. Unchanged scans varied from 92–431 and 89–384 ms respectively.
The host was shared and some verification jobs ran concurrently. The
consistent improvement is the watch body update. A follow-up check after
the inner parameter fix at `6bb4805` matched both ordered graph and map
digests against forced indexing in the original, body and addition states.
