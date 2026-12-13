# Cycle 48 · Tree reuse across native watch batches

Keep this [experiment](parser48.py) offline. Two trees covered 11 of 16
scripted edits to a few large files. They covered only **7 of 72** direct parses
from recent Synapse history. Full extraction agreed in **88 of 88**
comparisons. The results do not justify retaining native trees in every
workspace.

## Native events and locality

On `3b55491`, macOS arm64, CPython 3.14.4, tree-sitter 0.27.0 and
watchfiles 1.3.0, build a temporary index in a child process. Run the
real foreground supervisor with native events. Write the next batch
when the supervisor enters its wait, then let the native backend wake
the polling sweep. Each sweep creates a new worker. Measure from just
before the write through the next wait, including notification, journal,
database work and status publication. The 10 s polling fallback exceeds
the replay's 5 s missing-event limit.

- **History** starts with 99 Python files from the parent of `1de4bf7`.
  Replay the 32 most recent first-parent revisions changing Python under
  `src/` through `3b55491`. The 72 writes touch 24 paths. Each batch
  contains the exact changed blobs from one revision. This preserves
  commit order and grouping. It cannot measure intermediate editor saves.
- **VS Code** uses the 105 TypeScript files directly in the
  [pinned checkout's](MAP45.md) `src/vs/platform/agentHost/node/copilot`
  directory. Replace the first `new Error` with a numbered identifier.
  Visit `copilotAgentSession`, `copilotSessionSandbox` and
  `copilotSessionLauncher` in the order `AAAA BABA CCBC AAAA` (A, B and C
  respectively). This is a scripted
  locality control with real native events.

One timing sequence per configuration in separate processes, fresh then
one tree then two. Times in ms are median process CPU and median / nearest
rank p95 wall per batch. RSS in MiB is the whole replay process after
collection and its high-water mark. This includes input buffers. The
first edit is cold in every replay. Shared host load varied substantially.
These are raw observations and cannot establish a speedup.

| Workload | Slots | Hits / direct parses | CPU | Wall p50 / p95 | RSS / peak |
| --- | ---: | ---: | ---: | ---: | ---: |
| History | 0 | 0/72 | 555.4 | 743.3 / 1503.5 | 62.5 / 63.3 |
| History | 1 | 4/72 | 490.9 | 670.4 / 1547.9 | 64.5 / 64.5 |
| History | 2 | 7/72 | 363.1 | 448.1 / 1507.4 | 66.9 / 67.2 |
| VS Code | 0 | 0/16 | 492.1 | 606.5 / 1013.2 | 87.9 / 89.9 |
| VS Code | 1 | 7/16 | 418.6 | 559.9 / 1144.0 | 97.2 / 99.5 |
| VS Code | 2 | 11/16 | 335.6 | 406.6 / 1009.4 | 98.7 / 104.7 |

The 25 history batches with zero two-slot hits took median CPU of
608 ms fresh versus 406 ms with two slots. That difference alone is as
large as the overall difference. The observed peak RSS increase reached
14.8 MiB on the VS Code subset. Next measure on an isolated host, with
interleaved variants and recorded editor saves across active workspaces.

## Correctness and cost controls

A trial owns a pool for one workspace. A worker takes it for the
transaction and returns staged entries only after the journal completion
succeeds. The previous hash comes from inside `BEGIN IMMEDIATE`. Compare
it with the retained bytes' digest and require matching absolute path
and grammar. Keep the [cycle 47](PARSER47.md) whole-line edit and
fresh-parse guards, including the 64 KiB change limit and fallback on
syntax errors. Rerun every extraction step. Dependents use the ordinary
fresh parser and cannot evict directly edited files.

- Evict the oldest entry before a full-pool miss. Retain at most 1 MiB
  source and 200,000 nodes **combined**. A new tree can coexist with
  earlier trees while parsing. The bounds apply between batches. A
  module-level reader avoids a class closure extending the lifetime of
  evicted trees. A CPython test disables cyclic collection to check this.
- Drop the pool on removal, rollback or a changed database/WAL stamp.
  Expire it after 60 idle seconds at the next wait or batch. The stamp
  excludes access times so ordinary reads cannot cause that false miss.
  This is a conservative filesystem hint. It cannot prove generation
  identity under races. A production trial still needs a reliable writer
  generation, aggregate memory limit and explicit daemon lifecycle hooks.
  The replay patches parser entry points in a single process and must
  never run in a shared watcher.
- In separate two-slot runs compare complete `ParsedSource` values
  (ordered symbols, raw references and scope) for every direct parse.
  After each workload the [snapshot](multi45.py) matched a forced rebuild
  for files, symbols, relations, import facts, metadata, fingerprint and
  the FTS probe. Foreign key and FTS integrity checks passed. The rebuild
  comparison covers final states only. [Tests](test_parser48.py) also
  exercise rename, rollback after extraction, stale hashes, idle expiry,
  rebuild, aggregate bounds and recovery after invalid syntax.

## C# conditional argument

The [reproducer](dapper48.py) uses tree-sitter-c-sharp 0.24.0 directly.
The following fragment suffices without Synapse, generics or comments.

```csharp
f(1
#if X
+2
#endif
);
```

The parser places `1` under `ERROR` and reads `+2` as a unary expression
inside `preproc_if`. Both plain alternatives parse cleanly. The error
also disappears when each branch contains the complete argument.

In Dapper's `SqlMapper.cs` the sole error covers `41` on line 208.
Mask only that expression's directives with spaces, keeping CRLF and
byte offsets fixed. Compare the original with both `41` and `41 + 4`.
All three yield the same 230 symbols, 3,126 raw references and scope.
Across three forced indexes of all 165 files, digests agree over every
column of 4,416 symbols and 23,612 relations. Content hashes necessarily
differ. The observed cost for this file is the loss of reuse eligibility.

Do not mask directives in production. Replacing the added constant by
`Get()` in the small class fixture preserves a scoped invocation in the
conditional source. Removing the inactive branch removes that edge.
The graph records syntactic evidence, with no build-symbol evaluation.
Keep the fresh fallback and retest the minimized input on grammar updates.

## Reproduce

Run from the repository root with local grammars, the events extra and
the archives from [cycle 45](MULTI45.md). The history replay requires
the Git objects above. Each run writes only in a temporary workspace.

```sh
for slots in 0 1 2; do
  python -m research.engine.parser48 --slots "$slots" --vscode "$VSCODE"
  python -m research.engine.parser48 --slots "$slots"
done
python -m research.engine.parser48 --verify --vscode "$VSCODE"
python -m research.engine.parser48 --verify
python -m research.engine.dapper48 "$ARCHIVES"
python -m pytest -q research/engine/test_parser47.py research/engine/test_parser48.py
```
