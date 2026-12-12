# Cycle 8 · Small watch batches

On the [cycle 7 archive](CYCLE7.md), median wall time for a one-file body
edit fell from **343 to 221 ms**. For four files edited together it fell
from **902 to 257 ms**. These measurements isolate the engine at `cc43710`
against `53ce918`, before integrating other cycle 8 changes.

## Which rows can affect a lookup?

Every exact or dotted suffix match ends in the requested final segment.
For up to 16 dependent files using dot separators, read candidates for that
segment through the existing symbol name index. Ask for segments during
resolution, including lookups prompted by aliases, type annotations or the
enclosing class. A lexical call can supply a target ID directly. Check it
against the same database transaction.

One SQL pass over symbols still checks for exceptions. A declaration's
simple name might contain dots, or its qualified name could end with a
different spelling, including another language's separator. Group these
exceptions by their actual final segment and merge them with indexed hits.
Only the relevant buckets need Python lookup tables. Full builds, larger
batches and other separators retain the original eager path.

The watch transaction takes the SQLite writer lock before reading old
rows. All lookups expire with reconciliation, including on rollback.
No connection or lookup table survives to block a forced database
replacement. Independently, for up to 16 existing edited files we compare
all symbol and relation columns before reusing a valid stored map. Any
membership change, dependent rewrite or changed graph forces a refresh.
The [tests](../../tests/core/watch/test_incremental_facts.py) include a
second writer, a failed transaction, nonstandard names, a call change
in just the second file and comparison against forced rebuilds.

## Measurements

VS Code base + editor had 1,447 files, 45,087 symbols and 192,639 relations.
Four fresh processes per build ran in A B B A B A A B order, each restoring
a common baseline seed. Each process applied one body edit and its revert,
then four body edits together and their revert. The [replay](burst.py)
times synchronous workers, excluding file writes, polling and verification.
Values pool eight correlated observations per size and build. The host was
shared. Single-file wall observations overlapped and one candidate edit took
614 ms. All eight four-file candidate times were below the fastest baseline.

| Median per batch | One file A → B | Four files A → B |
| --- | ---: | ---: |
| Wall ms | 343 → 221 | 902 → 257 |
| Process CPU ms | 317 → 206 | 706 → 242 |
| Reconciliation CPU ms, inclusive | 277 → 171 | 338 → 166 |
| Build lookup tables CPU ms | 82 → 3 | 81 → 2 |
| Parse dependents and exports CPU ms | 66 → 65 | 80 → 58 |
| Find referring files CPU ms | 45 → 45 | 51 → 36 |
| Map refresh CPU ms | 0 → 0 | 269 → 0 |

Lookup construction excludes SQL. Reconciliation includes the exception
scan and all point queries. Median process high-water RSS through the last
batch fell from 90.3 to 56.2 MB. This includes earlier digest checks.
All 32 graph and loaded-map digests matched the baseline seed. A separate
candidate replay compared each step to a forced rebuild.

Four fresh forced builds ran in A B B A order. Each used a new data
directory. All produced the same ordered graph digest and 228,052,992-byte
database. CPU and wall times varied widely. These data do not establish a
cold-build speed change.

| Cold build | A1 | B1 | B2 | A2 |
| --- | ---: | ---: | ---: | ---: |
| Wall seconds | 10.68 | 9.34 | 16.06 | 18.22 |
| Process CPU seconds | 9.75 | 8.70 | 13.95 | 16.67 |
| Peak RSS MB | 173.1 | 169.2 | 169.3 | 169.5 |

## Reproduce

Use the [cycle 5 environment](CYCLE5.md#reproduce) from the repository root.
This run used Python 3.14.4 and SQLite 3.50.4 on macOS, where maximum RSS
is in bytes. Use assertions and a local VS Code clone.

```sh
d=$(mktemp -d)
mkdir "$d/A" "$d/B" "$d/vscode"
git archive 53ce918 src | tar -xf - -C "$d/A"
git archive cc43710 src | tar -xf - -C "$d/B"
pin=3677fc95d0132b38fd8e8b64b8946d4709499eca
git -C "$VSCODE_REPO" archive "$pin" src/vs/base src/vs/editor | tar -xf - -C "$d/vscode"
root="$d/vscode/src/vs"
for arm in A B B A; do
  PYTHONPATH="$d/$arm/src" python -m research.engine.cycle5 "$root" base/browser/animatedValue.ts --forced-only
done
PYTHONPATH="$d/A/src" python -m research.engine.burst "$root" "$d/seed.db"
for arm in A B B A B A A B; do
  PYTHONPATH="$d/$arm/src" python -m research.engine.burst "$root" "$d/seed.db"
done
PYTHONPATH="$d/B/src" python -m research.engine.burst "$root" "$d/seed.db" --verify
```

Compare every `graph` and `repo_map` pair to the seed. Next measure the
remaining SQL pass and referring-file lookup on a full checkout, including
large files and mixed separators. Check the crossover for the 16-file
cutoffs before expanding them.

## Integrated comparison

We repeated the same burst replay on the 1,447-file VS Code subset with
cycle 7 (`53ce918`) and cycle 8 (runtime at `ed7231a`). Use separate
seeds for the two writer contracts. The new [TypeScript resolution
rules](../navigation/TYPESCRIPT8.md) change the baseline graph. All 32
timed steps matched their own seed for graph and repository map. A separate
cycle 8 run with `--verify` matched a fresh build after each of four steps.

| Median per batch | One file A → B | Four files A → B |
| --- | ---: | ---: |
| Wall, ms | 192.8 → 119.5 | 365.1 → 131.5 |
| CPU, ms | 184.2 → 116.1 | 355.8 → 126.2 |
| Process peak RSS, decimal MB | 89.6 → 57.1 | 90.4 → 57.5 |

These samples cover edits and reverts that preserve the graph. The 38%
and 64% time reductions apply to synchronous watch processing on this
workload. The isolated and integrated runs had different host load.

Four forced index builds in fresh processes and empty data directories
used the same files. We timed `index_workspace(root, force=True)`, excluding
digest checks. Each graph and map matched its corresponding seed.

| Order | Wall, s | CPU, s | Peak RSS, decimal MB |
| --- | ---: | ---: | ---: |
| A1 | 8.79 | 8.23 | 171.9 |
| B1 | 11.92 | 11.17 | 168.5 |
| B2 | 12.11 | 11.53 | 170.8 |
| A2 | 18.95 | 17.12 | 168.1 |

The baseline wall times differ by more than a factor of two. This sample
cannot establish a cold-build speed change. Repeat on a quiet machine.
