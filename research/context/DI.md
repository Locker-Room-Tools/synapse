# Cycle 6 · VS Code singleton declaration audit

On VS Code `3677fc95d0132b38fd8e8b64b8946d4709499eca`, the [spelling
probe](../registrations.py) returned 320 sites. TypeScript 6.0.3 independently
confirmed all three value bindings at every site. Keep this research-only.
Two labeled lookalikes passed the spelling probe.

| Compiler check on returned sites | Passed |
| --- | ---: |
| Registrar resolves to the overloaded platform function in `instantiation/common/extensions.ts` | 320/320 |
| Second identifier resolves to the selected top-level class by file, name and line range | 320/320 |
| First identifier resolves to a constant from platform `createDecorator` with a literal key | 320/320 |

314 tokens used the factory directly, five passed through one canonical
`refineServiceDecorator` and one through two. Two direct tokens required a
re-export of `IPathService`. A value binding does not establish type compatibility,
runtime execution or a unique implementation. For example, both
`commandService.ts:113` and `standaloneServices.ts:1167` reference the token
at `src/vs/platform/commands/common/commands.ts:15` but supply different classes.

## Denominators and controls

The literal filter matched 442 files under `src/**/*.ts`. Of 628 class selections,
616 were scanned, 11 were outside scope and one exceeded 256 KiB. No output
sites were capped. The compiler independently counted 883 top-level bare
identifier calls bound to the registrar with at least two arguments. Of these,
321 had a same-file class identifier. The probe found **320/321 (99.7%)**.
The miss was `voiceSessionController.ts:7612` at 358,685 file bytes. The other
562 calls lacked a confirmed same-file class, including seven with unverified
service tokens. Overall candidate coverage was 320/883 (36.2%) in this inventory.

The compiler program included 1,235 TypeScript files matching registrar,
factory, refinement or named re-export text. The all-source program exceeded
Node's default heap. Bundler resolution used only these roots with no libraries,
ambient packages or dependency loading. Files outside this filter, nested or
qualified calls, unresolved imports and runtime rebinding limit recall claims.
The checker joins by second-argument line and UTF-8 byte column. Missing joins
or duplicate candidates fail the run.

The [six labeled cases](test_di.py) include two genuine local matches, an
aliased registrar and an imported implementation missed by the probe, plus a
local registrar and a fake factory that the probe accepted. The compiler
rejected each lookalike on its own binding. Spelling precision was 2/4 on
these deliberately adversarial controls. Keep the 320/320 archive agreement
separate. Neither sample estimates general precision. Next, label the 562
remaining calls by imported class, descriptor and other shape before proposing
any index or navigation change.

## Reproduce offline

Use the [pinned source tree](../../docs/research/large-lookup.md), the installed
TypeScript grammar, Node 26 and an existing TypeScript 6.0.3 package directory
with its compiler CLI. Set `ROOT` and `TS` to the respective absolute paths.
No VS Code code runs.

```sh
mkdir -p .ai/di/node_modules
ln -s "$TS" .ai/di/node_modules/typescript
cp research/context/di_checker.cts .ai/di/
node "$TS/bin/tsc" --strict --module node16 --target es2022 .ai/di/di_checker.cts
export DI_CHECKER=.ai/di/di_checker.cjs
python -m pytest -q research/context/test_di.py
python -m research.context.di "$ROOT" > .ai/di/sites.json
node "$DI_CHECKER" "$ROOT" .ai/di/sites.json > .ai/di/rows.json
python - <<'PY'
import json
from collections import Counter
with open(".ai/di/rows.json") as source:
    data = json.load(source)
keys = ("candidate", "registrar", "implementation", "service")
print(data["compiler"], data["files"])
print(Counter(tuple(bool(row[k]) for k in keys) for row in data["rows"]))
PY
```

## Cycle 7 · Implementation targets

The optional `--targets` pass expanded the compiler roots from 1,235 to
1,465 files by following named relative imports used as registration
arguments. All 883 registration coordinates from the previous filtered
inventory survived. All had a canonical registrar, service token declaration
and implementation site under the expanded rules.

| Implementation expression | Observed sites |
| --- | ---: |
| Imported class identifier | 548 |
| Local class identifier | 321 |
| Canonical SyncDescriptor with a class argument | 10 |
| Inline class | 3 |
| Type assertion on a local class identifier | 1 |

The first pass joined 876 sites. Six more used a service factory whose key
was a constant initialized with a string literal. One passed a class through
a double type assertion in `agentHostService.ts:152`. Type assertions preserve
the expression's value. This audit cannot verify interface compatibility.

After following refinements, 614 underlying service declarations led to
754 distinct class sites. Of the 614, 483 pointed to one class, 124 to two,
five to three and two to four. Grouping by literal alone instead gives 613
groups. The key `themeService` occurs at both
`editor/standalone/common/standaloneTheme.ts:11` and
`platform/theme/common/themeService.ts:17` under `src/vs`. A navigation
result should retain the registration site, original service declaration,
base token and all observed classes. A single statically selected runtime
implementation would be misleading.

This is an inventory of top-level calls in a filtered compiler program.
The compiler also supplied the labels. The counts measure how many of
those calls can be joined, without providing an independent precision
estimate or an inventory of every registration in the repository.
The 15 synthetic cases include six negative controls for registrar and
factory lookalikes, a mutable key, a type-only class import, an unrelated
descriptor and an abstract class. All six were rejected. Dynamic binding,
cross-package resolution and transitive type-only exports remain outside
the audit. Keep this probe separate from persisted edges and MCP.

After the offline setup above, run the expanded pass on the same manifest.

```sh
node "$DI_CHECKER" "$ROOT" .ai/di/sites.json --targets > .ai/di/targets.json
python - <<'PY'
import json
from collections import Counter, defaultdict
from pathlib import Path
rows = json.loads(Path(".ai/di/targets.json").read_text())["rows"]
print(Counter((row["shape"], row["confirmed"]) for row in rows))
groups = defaultdict(set)
for row in rows:
    if row["confirmed"]:
        groups[row["service"].split(" -> ")[-1]].add(row["classSite"])
print(len(groups), Counter(map(len, groups.values())))
PY
```
