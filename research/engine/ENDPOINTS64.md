# Cycle 64 · Fetch endpoint definitions after ranking

On the [cycle 63 replay](RELATIONS63.md#paired-replay) at `9a30cf0`,
loading definitions by ID inside inspection used 0.554 of 9.046 CPU
seconds in an instrumented pass. Of 83,453 symbols loaded across
6,849 requests, 15,955 did not survive group selection. This affected
1,395 requests. Count each call separately, with repeats.

Group selection uses the endpoint ID, stored site evidence and usage
language. It can rank before loading the symbol. After selection, collect
the retained IDs with the anchors' parents and all child IDs. Fetch this
union in the original read snapshot. Preserve child ordering, missing
endpoints, group limits and totals. No schema or writer change.

| Language | Definitions before | After |
| --- | ---: | ---: |
| Go | 1,017 | 714 |
| Rust | 17,749 | 13,741 |
| C# | 64,687 | 53,043 |
| All | 83,453 | 67,498 |

Count rows returned by `get_symbols_by_ids`, then compare the IDs with
parents, children and the four retained group lists after `_build_selected`.
The new version fetched 19.12% fewer definitions. Both used 6,767 calls
to that reader. Budget trimming happens later.

## Paired timing

Follow the cycle 63 procedure with separate copies of the inspection
module in one Python 3.14 process. Alternate the first implementation
on each request and reverse the starting order every pass. Time only
`inspect_symbols` and compare full replies outside the timers.

| Pass | Baseline CPU, s | After CPU, s | Baseline elapsed, s | After elapsed, s |
| --- | ---: | ---: | ---: | ---: |
| 1 | 8.608 | 8.556 | 9.131 | 9.083 |
| 2 | 8.573 | 8.496 | 9.007 | 8.878 |
| 3 | 8.778 | 8.671 | 9.295 | 9.159 |
| 4 | 9.278 | 9.172 | 10.427 | 10.098 |

Median paired change was −1.03% CPU, −1.44% elapsed and −1.65% p95.
Median per-request latency barely moved. The host was shared. All 6,849
batch replies matched on every pass, including the original SHA-256
`018379ad2c780262d1cfde91c1fa0f06e2d1edf8cd93850fd91929f93c91218f`.
The same single-anchor control as cycle 63 matched all 2,064 replies
across six focuses and two budgets. Keep the change.
