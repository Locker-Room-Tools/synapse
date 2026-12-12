# Cycle 5 · Python calls to module functions

The directed path from `synapse_inspect` to `one_hop` stopped at two
`unique-name` links in the frozen `a018c8e` checkout. In
`src/synapse/core/navigation/inspection.py`, `inspect_symbols` calls
`_inspect_in_session` on line 657 and that helper calls `_build_selected`
on line 663. The module defines both helpers unconditionally. With
`20f015e`, a real `synapse_inspect(mode="path")` request returned all four
hops, including `tools.py:233` and `inspection.py:439`, with 43 visited
symbols, no limit reached and 320 estimated tokens.

## Evidence and bounds

Reuse the Python import pass to match a bare invocation at its UTF-8 byte
position to one undecorated top-level function, including async functions.
Module statements must follow the definition. Inside a direct function or
method body the compiler's symbol table must identify a global lookup.
Another module may define the same spelling. The target must still map to
one indexed function at the right file and declaration line.

A second binding, local alias or parameter, detected reflective access,
star import, observed module mutation or competing package child can
block this evidence. Nested functions, lambdas, comprehensions, class
suites and unsupported syntax remain outside this rule. Other resolution
strategies can still return their own evidence. The result is structural
`scoped` evidence at medium confidence. It cannot establish runtime order,
arbitrary monkey-patching or the execution of a branch.

The existing schema 7 call records now include local sites. Writer 15
assumes every stored site has a corresponding import. Writer 16 protects
incremental updates during upgrade. Extractor 10 and the writer contract
invalidate stale reference fingerprints. Reindexing the baseline without
`--force` rebuilt all 222 files, retaining 4,897 symbols. Tests exercise
both incremental writers through edits, mutation and submodule creation
and removal.

## Frozen comparison

Under `src/`, the trusted Python graph grew from 834 to 1,496 call sites.
Of the 662 newly scoped sites, 610 had been heuristic and 52 ambiguous.
[The audit](module_calls.py) compiled the frozen sources without running
them. All 662 matched a CPython `LOAD_GLOBAL` or module `LOAD_NAME` at
the indexed line, column and name plus a top-level code object at the
target name and line. This checks compiler lookup positions and function
identity. The compiler shares Python semantics with the resolver's symbol
table. These checks do not measure runtime precision or recall.

[The path replay](path_replay.py) compares inspection with unrestricted
reachability on the same extracted graph. It excludes self-pairs.

| Index and node bound | Direct found / reachable | Multi-hop found / reachable | Found within five hops / eligible | Verified hop records |
| --- | ---: | ---: | ---: | ---: |
| Baseline, 64 | 737 / 737 | 878 / 968 | 1,615 / 1,615 | 3,137 |
| Module calls, 64 | 1,290 / 1,290 | 5,150 / 8,426 | 6,440 / 6,968 | 17,759 |
| Module calls, 96 offline | 1,290 / 1,290 | 5,570 / 8,426 | 6,860 / 6,968 | 19,713 |

All returned paths matched their reference shortest length. Comparing
the same 1,705 baseline pairs, 1,599 previously found paths remained,
two misses became hits and 88 misses remained. The denser frontier hit
the 64-node limit on 16 previously found paths. An offline 80-node retry
recovered ten and 96 recovered all sixteen. Across all new pairs, 3,148
misses reported the node limit and 918 reported depth, with overlap.

Keep the production bound at 64 for now. Single shared-host runs measured
6.54 ms p95 at 64 and 11.02 ms at 96 with the same expanded graph.
Concurrent work makes this a cost signal only. Next compare a bounded
reverse search from the target with 96-node forward search on larger,
mixed-language graphs, including unrelated endpoints and independent
path labels.

## Reproduction

Use a development environment with the Python grammar and a trusted
checkout. The recorded run used CPython 3.14.4. The baseline invocation
loads the archived engine and the later invocations use the development
engine. Use a disposable workspace with no running watch.

```sh
export SYNAPSE_NO_IGNORE_BOOTSTRAP=1
scratch=$(mktemp -d)
root="$scratch/repo"
mkdir "$root"
git archive a018c8e | tar -x -C "$root"
PYTHONPATH="$root/src" python -m synapse index "$root"
python -m research.navigation.path_replay "$root"
python - "$root" "$scratch/base.sqlite" <<'PY'
import sqlite3
import sys
from pathlib import Path
from synapse.core.workspace import db_path
with sqlite3.connect(db_path(Path(sys.argv[1]))) as db, sqlite3.connect(sys.argv[2]) as copy:
    db.backup(copy)
PY
python -m synapse index "$root"
python -m research.navigation.module_calls "$root" "$scratch/base.sqlite"
python -m research.navigation.path_replay "$root"
python -m research.navigation.path_replay "$root" --nodes 96
```
