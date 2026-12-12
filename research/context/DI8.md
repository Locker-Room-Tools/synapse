# Cycle 8 · Navigating service registrations

On the frozen VS Code subset the opt-in [DI mode](../../docs/tools.md#finding-typescript-service-implementations)
returned **833 of 883** compiler-labeled bindings (94.3%). Every returned
tuple matched, counting duplicates. The tuple contains the token declaration,
the start of the registration call and the implementation declaration, each by
file and one-based line. The compiler records the call separately because the
second argument can start on a different line.

| Status | Token queries |
| --- | ---: |
| found | 585 |
| not-found | 20 |
| unsupported-token | 9 |

The median core query took 24.3 ms across 614 token declarations, including
misses, on an already indexed subset. A concurrent run with both test suites
took 44.9 ms at the median. These are local observations. The runtime reads
symbol rows via the file ID index and checks candidate imports before parsing.
It has no compiler dependency and adds no persistent registration edges.

## Example and limits

A stdio session used orient, DI and ordinary inspect to open both classes
for the token at `src/vs/platform/commands/common/commands.ts:15`.

| Registration | Class | Declaration line in the same file |
| --- | --- | ---: |
| `src/vs/editor/standalone/browser/standaloneServices.ts:1167` | StandaloneCommandService | 299 |
| `src/vs/workbench/services/commands/common/commandService.ts:113` | CommandService | 15 |

The response also reported a limit and `payload_complete=false`. The two
classes say nothing about which implementation runs in a particular process.
The probe deliberately skips unsupported bindings such as descriptors,
casts, re-exports and decorated classes. A same-name interface must match
the token's type argument. See the [negative cases](../../tests/core/navigation/test_registrations.py).

This is a positive inventory selected with knowledge of the answers.
The denominator covers the [cycle 7 audit](DI.md#cycle-7--implementation-targets)
and excludes registrations outside its scan. Additional files can introduce
conflicting paths and consume the bounded scan. This result cannot estimate
precision on arbitrary workspaces or exhaustive recall in VS Code.

## Reproduce

Use the pinned checkout and rebuild the cycle 7 `--targets` manifest with
the current [checker](di_checker.cts) to include `callSite`. Set `ROOT` to
the checkout. Copy the following subset into a fresh directory, preserving
relative paths. The original run used 1,125 files and indexed 50,535 symbols.

```sh
export ROOT
python - <<'PY'
import json, os, shutil
from pathlib import Path

root = Path(os.environ["ROOT"]).resolve()
dest = Path(".ai/eight/di")
dest.mkdir(parents=True)
files = set()
for row in json.loads(Path(".ai/di/targets.json").read_text())["rows"]:
    for site in [row["key"], row["classSite"], *row["service"].split(" -> ")]:
        files.add(site.split(":")[0])
for f in (root / "src").rglob("*.ts"):
    if b"registerSingleton" in f.read_bytes() or "instantiation/common/" in str(f):
        files.add(str(f.relative_to(root)))
for path in sorted(files):
    source = (root / path).resolve()
    target = dest / source.relative_to(root)
    target.parent.mkdir(exist_ok=True, parents=True)
    shutil.copyfile(source, target)
PY
export SYNAPSE_NO_IGNORE_BOOTSTRAP=1
python -m synapse index .ai/eight/di --force
python -m research.context.registrations8 .ai/eight/di .ai/di/targets.json
```

The [audit](registrations8.py) fails if the observed multiset contains
any unexpected binding. Count missing bindings separately when changing
the supported shapes or limits.
