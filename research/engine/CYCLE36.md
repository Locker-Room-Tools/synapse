# Cycle 36 · Warm navigation, edit visibility and review evidence

macOS arm64, Python 3.14, disposable data stores. Only A changes runtime
behavior. B and C run outside the server. No new MCP tools, parameters,
required packages or persistent data formats.

## A · Warm SQLite navigation

The readiness check reads the reference fingerprint, schema version,
handle completeness and required access indexes in one transaction.
After readiness the two default tools use a fresh read-only snapshot for
the response. Keeping no connection between requests avoids retaining the
old file after atomic publication. Mutating initialization and repair keep
the writable path. Readiness and projection remain separate transactions.

Compared the cycle 35 runtime at `6b2181c` with the optimized read path
on a fixed archive of its `src/synapse` and `tests` (226 Python files,
5,234 symbols). The same index served four fresh processes in ABBA
order with a ready dedicated watcher. Each process warmed orient and
all six cases, then rotated the starting case for 60 rounds. Timings
cover Python MCP handlers, excluding stdio and model time. Each case
had 120 observations per version. Per-case SHA-256 digests of the exact
JSON matched across all rounds and processes. A separate traced request
per case counted four SQLite opens before and two after, with 21 CREATE
statements before and zero after. CREATE counts include IF NOT EXISTS.

| Request | Median ms before → after | p95 ms before → after |
| --- | ---: | ---: |
| Map | 4.287 → 3.259 | 5.154 → 3.939 |
| Orient | 12.373 → 10.886 | 13.303 → 12.886 |
| Inspect one | 5.134 → 3.992 | 5.599 → 5.168 |
| Inspect three | 12.872 → 11.588 | 14.001 → 14.297 |
| Impact | 5.167 → 3.966 | 5.953 → 4.821 |
| Path | 2.201 → 1.240 | 2.629 → 1.611 |

Terms and batch handles were `index_workspace`, `_prepare_workspace`
and `SymbolIndex` in that order. Single and impact use the first,
path uses the second to the first. Batch p95 increased by 0.296 ms in
this sample. Repeat on varied requests under concurrent writes before
drawing conclusions about tail latency. Regression tests exercise actual
MCP handlers, a missing fingerprint, failure to open a missing file,
write rejection and atomic replacement between snapshots.

## B · File events as wake hints

[Replay](event_wake.py) uses optional watchfiles 1.3.0 with native
notifications, a 100 ms debounce ceiling, 30 ms step and a five-second
safety sweep. Each wake delegates to the existing PollingSweep. The
event payload never determines what is safe to remove. A full input
hash sweep has a separate 600-second interval.

On 101 Python files, twelve function renames became visible through
core orient in 93.15 ms median (80.7–119.5 ms). Each old name disappeared.
A burst deleted 25 files, moved 25, edited 25, changed ignore rules and
added a child in a new directory. That child appeared in 92.6 ms.
Discarding the next real event left the new function invisible until
timer recovery at 4,610.5 ms. The resulting inputs, graph, repository
map, Python import facts and sampled FTS searches matched a clean build.
SQLite, foreign key and FTS integrity checks passed.

Three idle polling sweeps over about 15 seconds used 11.3 ms of process
CPU. Three sweeps with native wakeups over 15.5 seconds used 19.2 ms.
This small single trial shows extra idle work. Measure sustained idle
usage, large-root bursts, real queue overflow, Linux and Windows before
considering integration. A discarded notification only simulates loss.

## C · Git changes and related tests

[Offline replay](../navigation/change_impact.py) compares a base commit
to the net checkout, including untracked files outside Git ignores.
It reads old Git blobs, verifies current file hashes against the index
and maps changed lines to the smallest enclosing declaration on each
side. File moves follow Git rename detection. A renamed declaration
can appear as a deletion and an addition. Repeated keys are ambiguous.
Only Python uses AST headers to distinguish signature and body edits.
Unsupported files and unmapped lines stay visible.

The current graph supplies one shortest witness per candidate. Each
hop needs an exact or scoped invocation site inside its caller. The
replay never walks unique-name edges. It reports direct unique-name
calls separately as unverified hints. The test selector requires a
test-prefixed function or method under a test path. These structural
paths cannot guarantee runtime coverage. Deleted symbols have no live
handle or current test paths.

The [fixture](../navigation/test_change_impact.py) exercises a staged
body edit, an unstaged signature edit, two deletions, a file move and
an untracked addition. All six labels matched. It returned the direct
and two-hop tests, excluded a neutral reference and an unrelated test,
and isolated one unique-name hint. It also rejected stale file contents.

Replay on the actual SQLite change (`e6592b5` to `f01042e`) reported
both changed production signatures and four modified bodies. The two
Markdown files were gaps. Counts include candidates beyond the five
shown in each group, within the traversal limits.

| Production declaration | Change | Candidates | Unverified | Limits hit |
| --- | --- | ---: | ---: | --- |
| index_maintenance_reason | signature | 30 | 1 | fan-in, nodes |
| SymbolIndex.__init__ | signature | 0 | 0 | — |
| SymbolIndex._connect | body | 19 | 0 | depth, nodes |
| navigation_repair_reason | body | 0 | 6 | depth |
| synapse_orient | body | 0 | 14 | — |
| synapse_inspect | body | 0 | 6 | — |

The replay caps output at 32 files and 32 changes, accepts up to
512 KiB per side and explores three hops, 64 nodes and 128 adjacency
rows per expansion. Git enumeration and the initial offline index still
cover the checkout. Zero candidates never establishes absence. Next
check explicit Python imports and shadowing on held-out reviews, measure
task tokens, calls and precision, then evaluate multiple independent
paths. Keep inferred targets out of the verified graph.

## Running the prototypes

Use a development environment with the Python grammar installed.
Install watchfiles only in the experimental environment.

```sh
python -m research.engine.event_wake
python -m pytest -q research/navigation/test_change_impact.py
python -m research.navigation.change_impact /path/to/checkout --base HEAD
```

For the recorded review, point the last command at a clean checkout
of `f01042e` and pass `--base e6592b5`. The replay indexes into a
temporary store and disables ignore-file bootstrap.
