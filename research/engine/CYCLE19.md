# Cycle 19 · TypeScript module bindings and import paths

Starting point `69a2ca8`. Use the same [VS Code base and editor
snapshot](CYCLE8.md#reproduce) as the previous cycle. The 1,447 files
include 1,434 TypeScript files eligible for module analysis. The engine
still accepts only clean, non-symlinked TypeScript sources for these
proofs. Other languages retain their existing query sets.

## One traversal

The baseline profile recorded 1,447 joint symbol and reference queries
plus 1,434 separate module queries. Append the packaged module query to
the joint query on eligible inputs. Partition by pattern origin, using
UTF-8 byte lengths. Collect module captures by name for the existing
binding analysis. Keep independent extraction available for callers
with an existing tree. Registration inspection still uses its own
capture filtering.

On each of the 1,434 TypeScript files compare the original and new
parser on identical bytes, alternating which runs first. Symbol lists,
raw reference representations and module binding values matched, including
imports, exports, calls and method slots. CPU for the two parsers totaled
8.085 and 7.226 seconds respectively in that pass.

Run [parser11_pair](parser11_pair.py) on the full 1,447 files with warmed
queries, alternating ABBA and BAAB within files. The cost per pass fell
from 3.226 to 2.868 seconds CPU (11.1%). Inputs are in memory. This
excludes writes and reconciliation.

## Import path reuse

Cache the result of `import_target` for one caller's reconciliation.
The key includes the importing path because a parent class can import
from a different directory. It also distinguishes a bare call from a
super call. A super call must track a missing or competing target even
if the same specifier previously failed for a bare call. The cache
expires before processing the next caller. Export and method selection
still happen per use.

Instrument `references.import_target` on a forced build with the joint
query in both arms. Without reuse the resolver ran 12,329 times. With
reuse it ran 2,839 times (77.0% fewer). Both saw 2,821 distinct keys.
Some keys recur across callers in inheritance chains. The sorted
`python_import_facts` rows, graph, repository map and sampled FTS
results matched. This is a reduction in path computations, not a timing
estimate for the whole reference phase.

## End-to-end timing

Run [cold_pair](cold_pair.py) with the baseline and candidate source
directories and the frozen root. The [cycle 17 protocol](CYCLE17.md)
uses four pairs in fresh interpreters. All eight builds passed database
and FTS integrity checks and matched graph, map and ranked search digests.

| Median per build | Baseline | Candidate | Pairs with lower cost |
| --- | ---: | ---: | ---: |
| Parse CPU | 4.314 s | 3.913 s | 4/4 |
| Total CPU | 7.975 s | 7.737 s | 1/4 |
| Elapsed | 8.741 s | 8.092 s | 1/4 |
| Peak RSS | 172.3 MB | 172.5 MB | 1/4 |

The first baseline took 13.136 s CPU and 16.618 s elapsed. The other
three baseline builds were faster than their paired candidates. The
lower overall medians do not establish an end-to-end speedup.

For a second check load both parsers and reconciliation functions in one
interpreter, warm the TypeScript and JavaScript queries and alternate
ABBA BAAB. Run garbage collection before each forced build. Use fresh
data directories and check the graph and map after each build. With
phase probes disabled the CPU medians were 9.846 and 9.726 s. Elapsed
medians were 10.573 and 10.582 s. Each version won two pairs. The
repeatable gain is in parsing. Overall build time remains inconclusive.

## Watch and navigation

Replay the [cycle 11 cross-file edits](WATCH11.md) with
[burst](burst.py) and a common seed from cycle 18. Use four fresh
processes in ABBA order. In each, retarget calls in one file and revert,
then change calls and imports in two files and revert. All 16 graph and
map digests matched their corresponding forced-build controls. The
observations include synchronous watch work and exclude filesystem
notification delays and graph verification.

| Batch | Median CPU ms | Median elapsed ms | Peak RSS MB | CPU wins |
| --- | ---: | ---: | ---: | ---: |
| Retarget one file | 172.4 → 151.4 | 182.5 → 168.0 | 61.5 → 61.9 | 4/4 |
| Change two files | 453.1 → 432.7 | 465.2 → 458.5 | 66.5 → 69.7 | 2/4 |

The two-file result was mixed. The sample is small and the forward and
reverse operations in each process are correlated.

Run [the path replay](../context/path11_replay.py) against both builds
of the 520-file VS Code base snapshot. Hash each raw UTF-8 reply before
decoding. All 144 orientations and 288 inspections matched, including
the default and source variants. The graph and import facts also matched.
The separate [16-project panel](C16.md) retained its 512 response hashes.
A stdio smoke test followed two TypeScript registration re-exports
and a two-hop Python path with source.

The shared query uses the original packaged query text. The schema,
writer, extractor version and MCP contract remain unchanged.
