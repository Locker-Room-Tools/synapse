# Cycle 47 · Reusing a syntax tree after an edit

Keep tree reuse **offline**. For 32 successive edits to one VS Code
file, incremental parsing saved a median 45.76 ms of process CPU per
pair. Alternating between two paths eliminated all hits. Keeping the
tree increased median resident memory by 6.41 MiB in the same-file
experiment. Actual daemon hit rates and end-to-end gains remain unknown.

## What the prototype reuses

The [replay](parser47.py) substitutes only the Tree-sitter parser in
[parse_source](../../src/synapse/core/indexing/parser.py) in a single
process. On a hit it edits the previous tree and passes that tree to
`Parser.parse` with the complete new bytes. All queries, symbol and
reference extraction and binding collection run again.

- Retain one tree with at most 200,000 nodes and 1 MiB of valid UTF-8
  source. Match the absolute path, grammar and previous content hash. The replay supplies the previous hash for each simulated file.
- Compare 4 KiB blocks at both ends and expand the changed span to
  whole lines. Count UTF-8 bytes for columns. Reparse fresh for a span
  over 64 KiB, an oversized file, invalid UTF-8, NUL or a cache miss.
- Discard an incremental result with syntax errors and parse fresh.
  Never retain a tree containing errors. Dapper's `SqlMapper.cs` has
  an `ERROR` node on `41` at line 208 in every state under
  tree-sitter-c-sharp 0.24.0. All its edits took the fresh path.

## Paired replay

Use `c505d1f`, macOS arm64, CPython 3.14.4 and tree-sitter 0.27.0.
Run the [VS Code edits](MAP45.md) and [eight other projects](MULTI45.md)
in memory. Discard one sequence of body change, append, removal and
restoration. Alternate the order of the two variants by sequence
(AB, BA, BA, AB twice). Each row contains 32 pairs. Medians in ms
include parser construction and extraction. Tree CPU measures just
tree construction, including reuse checks and incremental editing.
File IO, hashing, SQLite, event delivery and navigation are excluded.

| File | Wall fresh / reuse | CPU fresh / reuse | Tree CPU fresh / reuse | CPU wins |
| --- | ---: | ---: | ---: | ---: |
| VS Code | 145.03 / 94.55 | 139.20 / 90.28 | 45.22 / 1.15 | 32 |
| Click | 44.15 / 29.93 | 38.65 / 27.05 | 10.69 / 0.67 | 32 |
| pytest | 19.20 / 13.90 | 18.09 / 13.03 | 5.16 / 0.48 | 32 |
| Gin | 13.91 / 10.12 | 12.34 / 9.10 | 4.68 / 1.09 | 32 |
| Cobra | 22.41 / 15.90 | 19.96 / 13.74 | 6.61 / 0.93 | 32 |
| serde_json | 31.21 / 21.25 | 28.24 / 19.25 | 9.01 / 0.65 | 32 |
| ripgrep | 92.91 / 61.93 | 79.74 / 54.56 | 24.13 / 1.30 | 32 |
| Dapper | 111.69 / 109.27 | 104.04 / 101.37 | 35.41 / 35.75 | 18 |
| MediatR | 4.56 / 3.64 | 4.21 / 3.43 | 1.39 / 0.74 | 26 |

The second replay alternated between the original path and a synthetic
sibling with identical edits, changing each path once per state over
four sequences. Hits fell from 256/288 to 0/288. On VS Code, median
wall time was 204.59 / 221.06 ms and CPU 188.77 / 195.79 ms. The
median paired CPU difference was just 0.02 ms against reuse, with
16/32 wins. Tree construction alone cost a median 4.52 ms more per
pair. Host load varied. Compare within each replay.

Across all 576 measured pairs the complete `ParsedSource` values
matched, including symbol and reference order and file scope.
[Additional tests](test_parser47.py) compare node types, byte ranges
and points after multiline edits with CRLF, Unicode and syntax errors.
They also cover recovery, path and grammar switches, stale hashes,
disjoint edits, invalid input and both retention limits.

A separate fresh VS Code profile wrapped stage calls with process CPU
timers. Over 16 edits after four warm-ups, the median total was 179.23 ms.
Parsing used 61.84 ms, query matching 48.38 ms, binding collection
34.24 ms, reference extraction 19.06 ms and symbol extraction 7.37 ms.
These are independent medians. Query matching and binding collection
remain substantial even when parsing gets cheaper.

## Memory and deployment

Run each variant in a separate process three times for two sequences
after warm-up. Measure RSS after garbage collection with `ps` and peak
RSS with `getrusage`. Values are medians in MiB for the entire process.
Allocator reuse and system noise can hide small changes.

| File | Retained nodes | RSS fresh / reuse | Peak fresh / reuse |
| --- | ---: | ---: | ---: |
| VS Code | 182,288 | 65.31 / 71.72 | 75.08 / 78.12 |
| pytest | 12,689 | 45.34 / 45.14 | 45.34 / 45.14 |
| Gin | 11,304 | 43.75 / 43.84 | 43.75 / 43.84 |
| serde_json | 23,816 | 50.42 / 50.94 | 50.42 / 51.06 |
| Dapper | 0 | 59.36 / 56.91 | 64.58 / 64.67 |

For VS Code with alternating paths (add `--alternate` to the memory
commands), median RSS was 68.50 / 82.80 MiB and peak RSS was
74.95 / 92.38 MiB. The prototype holds the prior entry until the next
parse returns, even on a miss. Drop mismatched entries before parsing
in a follow-up experiment.

The source and node limits bound retention, but native allocation
varies by grammar and the old and new trees can coexist during parsing.
[Reconciliation](../../src/synapse/core/watch/reconcile.py) creates
a new worker per batch. A production trial would need one owner in
the daemon per workspace, explicit handoff to the worker, a shared
memory budget and eviction on idle. Publish the new entry only after
commit. Clear it after rollback, deletion, rename, index replacement,
rebuild or a different writer generation. Verify the previous hash in
the transaction. First measure consecutive eligible edits in real event
traces, peak memory across workspaces and cold graph parity after
writer changes. The two controlled access patterns cannot predict
how often a real watcher could reuse a tree.

## Reproduce

Use the local VS Code source tree and pinned archives from the linked
replays. Run at the repository root with installed grammars and dependencies.

```sh
python -m research.engine.parser47 "$VSCODE" "$ARCHIVES" --repeat 8
python -m research.engine.parser47 "$VSCODE" "$ARCHIVES" --repeat 4 --alternate
for run in 1 2 3; do
  for project in vscode Dapper _pytest gin json; do
    for mode in fresh reuse; do
      python -m research.engine.parser47 "$VSCODE" "$ARCHIVES" \
        --repeat 2 --project "$project" --mode "$mode"
    done
  done
done
python -m pytest -q research/engine/test_parser47.py
```
