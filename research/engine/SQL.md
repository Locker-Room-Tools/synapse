# E1/E3 · Common names in warm inspections · 2026-12-12

Keep the extra index offline. It speeds up inspections of common names,
but every build must maintain it for a large fraction of all relations.
The next comparison should include incremental writes and a representative
mix of agent-selected targets on the entire VS Code graph.

## Inputs

Engine `4db7cc9` on Apple M4, macOS 27.0.1 arm64, Python 3.14.4,
SQLite 3.50.4, tree-sitter 0.27.0 and tree-sitter-language-pack 1.28.1.
Both corpora used local grammars and disabled ignore bootstrapping.

| Workspace root | Indexed files | Symbols | Relations | Unresolved references |
| --- | ---: | ---: | ---: | ---: |
| VS Code `3677fc95d0132b38fd8e8b64b8946d4709499eca`, `src/vs/base` only | 520 | 14,080 | 70,567 | 40,281 |
| Synapse `b6ee279`, full archive | 174 | 3,779 | 14,551 | 6,509 |

The VS Code subtree contains 595 files. The index covers 513 TypeScript,
four JavaScript and three Bash files. Paths and IDs are relative to the
subtree. Declarations elsewhere in VS Code cannot resolve in this run.

## Why these queries

`ReadProjections.unresolved_references_by_name` fetches the first five
hypotheses in file and ID order. A full page triggers a second query for
the exact total. On VS Code, `test` alone has 2,694 unresolved sites.
The baseline uses `idx_relations_to_name` for both statements and a temporary
B-tree for ordering. The candidate adds this partial index to a scratch copy.

```sql
CREATE INDEX idx_unresolved_references
ON relations(to_name, kind, to_symbol_id, from_file_path, id)
WHERE kind = 'references' AND to_symbol_id IS NULL
```

With bound parameters, SQLite searches the new index in result order and
uses a covering index for the count. It still visits matching index entries
to count them. A preliminary variant with only the name and ordering keys
removed the sort but left the count on the old index.

## Warm core replay

[sql_replay.py](sql_replay.py) opens the source index read-only, makes
two identical backups and adds the index to B. It warms each arm once,
then runs ABBA twice. Every response matched the initial A response byte
for byte, including the separately traced pass. The trace counted 1,266
statements per arm for VS Code and 1,092 for Synapse, including transaction
statements. Both arms still run the same queries.

Each pass has ten singles per stress group and 40 triples. The groups select
the highest incoming relation counts, the most unresolved names and the
files with the most symbols. The last two use the smallest stable ID of a
method, function or class for each name or file. The triples use a seed-42
sample of 120 methods, functions and classes sorted by ID before sampling.
Groups can overlap. Each arm contributes 40 samples per stress group and
160 for triples. The table shows median / nearest-rank p95 wall time in ms.

| Cases | VS Code A | VS Code B | Synapse A | Synapse B |
| --- | ---: | ---: | ---: | ---: |
| Common names | 1.780 / 4.141 | 1.052 / 1.324 | 0.876 / 1.702 | 0.860 / 1.561 |
| High fan-in | 3.862 / 5.174 | 3.791 / 5.536 | 2.325 / 2.803 | 2.310 / 2.837 |
| Large files | 1.127 / 2.088 | 1.111 / 2.188 | 1.039 / 1.752 | 1.019 / 1.847 |
| Random triples | 2.294 / 3.721 | 2.215 / 3.922 | 1.523 / 2.968 | 1.522 / 3.076 |
| All | 2.236 / 4.256 | 2.111 / 4.658 | 1.445 / 2.803 | 1.462 / 2.786 |

Total wall time over four passes changed from 685.8 to 651.4 ms on VS Code
and 466.9 to 470.1 ms on Synapse. The VS Code aggregate p95 rose despite
the common-name improvement. These are diagnostics on a shared machine
with concurrent work. Repeated inputs are correlated. The mix deliberately
overrepresents common names and excludes MCP and agent time.

| Corpus | Backup bytes A → B | Index creation | Wire SHA-256 |
| --- | ---: | ---: | --- |
| VS Code | 57,372,672 → 62,992,384 | 41.4 ms | `a15efe4768ef09f3094cbe1879de4b064e12df7c4cdfe63d4fd2e74bab1acba9` |
| Synapse | 18,178,048 → 19,410,944 | 6.1 ms | `087fc59202abde76220c1d158c9f983235da7b92d705bdb23797bd5678a3f375` |

## Fresh builds and unchanged passes

A separate experiment created the index before inserting any rows into B.
Every run used a new data directory and process, then repeated the same
workspace unchanged. The OS page cache remained warm. Execution order
was BAAB with VS Code followed by Synapse per arm. Each cell below shows
the two individual observations. All builds had zero failed files,
unchanged passes skipped every file and SQLite integrity checks passed.

| Corpus / arm | Fresh s | Unchanged ms | Peak RSS MB after build | DB bytes |
| --- | ---: | ---: | ---: | ---: |
| VS Code A | 5.397, 5.960 | 140, 167 | 95.1, 90.5 | 57,372,672 |
| VS Code B | 6.062, 5.818 | 231, 143 | 94.0, 94.2 | 63,750,144 |
| Synapse A | 3.234, 3.260 | 86, 63 | 62.6, 62.5 | 18,178,048 |
| Synapse B | 3.325, 3.266 | 62, 63 | 62.5, 62.5 | 19,574,784 |

The index consumed more pages when populated incrementally during the
build. On VS Code, SQLite `executemany` grew from 3.49–3.93 s in A to
3.82–4.08 s in B. Two profiled runs cannot establish a write penalty.
Baseline cumulative cProfile times below overlap. SHA-256 includes other
calls in the build. The resolver row measures only `resolve_reference`.

| Fresh baseline stage (ms) | VS Code | Synapse |
| --- | ---: | ---: |
| File discovery | 30–31 | 19–20 |
| Read bytes | 20–21 | 7–8 |
| SHA-256 constructor | 3 | 1 |
| Parse source | 1,170–1,222 | 849–900 |
| Resolve reference | 106–117 | 26–29 |
| SQLite executemany | 3,494–3,934 | 792–824 |
| Refresh repository map | 48–61 | 24–25 |

Before promoting an index, repeat on a quiet host, measure edited-file
writes and check watch parity. No migration or product change was tested.
The largest fresh-build cost on this VS Code subset warrants measuring
deferred secondary index creation in an isolated rebuild.

## Reproduce

Use the worktree environment from [coordination](../COORDINATION.md).
Supply local Git objects for the two pinned snapshots and a fresh scratch
directory. Set `VSCODE_REPO` to an existing local VS Code checkout.

```sh
export SYNAPSE_NO_IGNORE_BOOTSTRAP=1
mkdir -p .ai/pinned-synapse .ai/vscode-pin
git archive b6ee279 | tar -xf - -C .ai/pinned-synapse
git -C "$VSCODE_REPO" archive 3677fc95d0132b38fd8e8b64b8946d4709499eca src/vs/base | tar -xf - -C .ai/vscode-pin
for root in .ai/vscode-pin/src/vs/base .ai/pinned-synapse
do
  .venv/bin/python -m synapse index "$root"
  .venv/bin/python research/engine/sql_replay.py "$root" --sql-counts
done
```

For the build experiment run the following from the worktree root on macOS.
Use an empty cache per process. The build can replace the initial database,
so install the candidate on the actual pipeline writer.

```sh
for arm in B A A B
do
  for root in .ai/vscode-pin/src/vs/base .ai/pinned-synapse
  do
    SYNAPSE_DATA_DIR=$(mktemp -d "$PWD/.ai/run-XXXXXX") .venv/bin/python - "$root" "$arm" <<'PY'
import cProfile
import pstats
import resource
import sys
import time
from pathlib import Path

from synapse.core.index import SymbolIndex
from synapse.core.indexing import index_workspace, pipeline
from synapse.core.workspace import db_path

INDEX_NAME = "idx_unresolved_references"
root, arm = Path(sys.argv[1]).resolve(), sys.argv[2]
db = db_path(root)
assert not db.exists()

class MeasuredIndex(SymbolIndex):
    def __init__(self, path: Path) -> None:
        super().__init__(path)
        if arm == "B":
            with self.transaction() as cx:
                cx.execute(f"""CREATE INDEX IF NOT EXISTS {INDEX_NAME}
                    ON relations(to_name,kind,to_symbol_id,from_file_path,id)
                    WHERE kind='references' AND to_symbol_id IS NULL""")

pipeline.SymbolIndex = MeasuredIndex
for phase in ("fresh", "unchanged"):
    profile = cProfile.Profile()
    start = time.perf_counter()
    result = profile.runcall(index_workspace, root)
    print(arm, root.name, phase, time.perf_counter() - start,
          resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
          db.stat().st_size, result)
    pstats.Stats(profile).strip_dirs().sort_stats("cumulative").print_stats(
        "iter_source_files|read_bytes|hashlib|parse_source|executemany|refresh_repo_map|resolve_reference"
    )
with SymbolIndex(db).transaction() as cx:
    assert cx.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    found = cx.execute("SELECT 1 FROM sqlite_master WHERE name=?", (INDEX_NAME,)).fetchone()
    assert bool(found) == (arm == "B")
PY
  done
done
```
