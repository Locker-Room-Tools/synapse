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
