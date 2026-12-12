# Cycle 26 · TypeScript invalidation

Watch and incremental indexing in `f236b71` use the consulted import paths for
direct TypeScript calls. The previous writer expanded every module edit
to all top-level function names, including private helpers. In the VS Code
base snapshot, `shift` and `concat` occurred at 89 reference sites. Only
four had a stored target in `browser/ui/list/rangeMap.ts`.

A declaration identity change still triggers name lookup for fallback
resolution. A direct named import and a `super` call through the same
module can now share a path lookup. The fingerprint includes the target
path, named exports and class bindings. Missing files and competing paths
remain dependencies even when the lookup fails. If the fingerprint set is
incomplete or another input has changed on disk, the caller is revisited.
See [architecture](../../docs/architecture.md) for the persistence rules.

## Watch replay

The input was the same 520-file VS Code `src/vs/base` snapshot as
[cycle 25](CYCLE25.md). Each row includes two edits and two reversions
per version. Times are median process CPU milliseconds for
`WatchWorker.apply_batch`, including checksum maintenance. Parse counts
cover calls to `parse_source` inside reference reconciliation, including
import lookups. The edited file itself still goes through normal indexing.

| Edit | Prior CPU | New CPU | CPU saved | Extra parses before → after |
| --- | ---: | ---: | ---: | ---: |
| Append newline to rangeMap.ts | 1158.4 | 33.4 | 97.1% | 87 → 0 |
| Change arithmetic in shift | 910.0 | 40.7 | 95.5% | 87 → 0 |
| Remove export from shift | 1273.3 | 305.3 | 76.0% | 87 → 9 |
| Append newline to common/arrays.ts | 2430.1 | 123.9 | 94.9% | 187 → 1 |

The two versions produced matching input, symbol and relation, repository
map and sampled ranked search digests for all 16 paired states. Each of
the 32 watch results also matched a clean build of that state with its
own writer, including the import facts. Checks cover SQLite, foreign keys
and full-text consistency. The harness excludes filesystem discovery,
daemon startup and result verification from the timer.

These cases exercise common names and heavily referenced files. They
are a small sample on a shared host. The number of avoided parses is
more reproducible than absolute CPU time. Removing an export can still
cause other users of that module to be checked, even if they import a
different name. A later study could compare per-binding evidence against
the extra storage and maintenance it requires.

## Cold builds and storage

On the original snapshot, the database grew from 61,558,784 to 61,775,872
bytes (+212 KiB, 0.35%). Import facts grew from 84 to 1,640 rows.
The initial watch replay included five cold builds per writer across
different file states. Median build CPU rose from 5.77 to 6.28 seconds.
The replay was run under variable load, so a separate experiment alternated
versions on identical sources.

Eight fresh processes ran forced builds on the original snapshot in
AB, BA, BA, AB order (A is writer 26, B is writer 27). Median CPU time
increased from 7.325 to 7.546 seconds (+3.0%). The new writer used more
CPU in three of four pairs. Graph and map digests matched across all
eight runs. This is a potential cold-build cost. The sample is too small
and host load too variable to estimate a stable percentage.

## Additional checks

- The regression tests cover an unrelated same-name import, a receiver
  method, body edits, an export toggle, a reassignment, import retargeting,
  incomplete proofs and mixed named and base-class calls. A fingerprint-only
  change also updates the main checkout checksum for worktree reuse.
- A real linked checkout reused both files after an unrelated function
  became exported. Its graph and import facts matched a forced build.
- In an isolated upgrade, a live writer 26 was replaced by writer 27.
  The new index recorded the named path and module fingerprint. The old
  client reported the newer writer and left the new process running.
  Schema 7 and extractor 18 remain unchanged. The new writer contract
  triggers one rebuild for existing indexes on first use.
- As controls, one newline edit and its reversal matched clean builds on
  zlib (C), FastMember (C#), chi (Go), serde_json (Rust) and Synapse
  (Python). The edit used the file with the most relation rows in each
  snapshot. These are correctness checks only.

## Reproduce

Use Python 3.14.4, installed grammars and a regular-file snapshot of
VS Code `src/vs/base`. From the cycle 26 checkout, run the same harness
against the two source trees. Timings in the JSON lines are seconds.

```sh
prior=$(mktemp -d)
git archive 5abe097 src | tar -xf - -C "$prior"
PYTHONPATH="$prior/src" python -m research.engine.invalidation "$VSCODE_BASE" > before.jsonl
PYTHONPATH="$PWD/src" python -m research.engine.invalidation "$VSCODE_BASE" > after.jsonl
```

Compare matching `case` and `revert` rows on `inputs`, `graph`, `map`
and `fts`. The two writers intentionally persist different `imports` rows.
