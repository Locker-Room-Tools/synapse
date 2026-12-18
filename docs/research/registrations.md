---
title: Module-level registration evidence
---
# Module-level registration evidence

A same-file Tree-sitter scan recovered the multiline TypeScript
`registerSingleton(ICommandService, CommandService, …)` expression after a
class with 60 methods. Inspecting the class through the existing index returned no
incoming site at that registration. The same probe recovered three analogous
C#, Python, and Go expressions. Its output records the observed argument
spelling and source location under `same-file-spelling`.

[Prototype](../../research/registrations.py) ·
[Fixtures and measurement](../../research/test_registrations.py)

## Scope

| Language | Module-level shape | Selected declaration and argument role |
| --- | --- | --- |
| TypeScript | Direct expression calling bare `registerSingleton` | Class named by the second positional argument |
| C# | Top-level invocation of member `AddSingleton`, `AddScoped`, or `AddTransient` with two type arguments and zero value arguments | Class named by the second type argument |
| Python | Direct expression calling `binder.bind` with a `to=` keyword | Class named by the keyword value |
| Go | Package-level variable initializer calling `fx.Provide` | Function named by a positional provider argument |

The probe takes a selected Synapse symbol and the bytes of its declaration
file from the same source revision. It uses the installed grammar and requires
a single module-level declaration of the expected kind and spelling at the
symbol's byte span. A site contains the original expression, file, line range,
and the argument's 1-based line and byte column. The scan reports a status
when it cannot examine the file. It accepts up to 256 KiB of valid UTF-8 input
without tree parse errors, returns up to four expressions of at most 240 bytes
each, and reports total and omitted matches. The test corpus includes long
expressions, syntax errors, nested lookalikes, comments and strings, a shifted
selection, and duplicate declarations.

The spelling check does not resolve imports, aliases, rebinding, type
identity, or the registry function's identity. A dedicated Python test rebinds
the class name before the call and still yields a spelling observation. The
prototype makes no claim that the original class is passed or registered at
runtime. It writes no relations and adds nothing to callers or callees. Calls
in another file, namespace or function, factory arguments, and reflection are
outside the experiment's scope.

## Measurement

The tests create four temporary indexes from synthetic source and inspect the
selected declaration through `inspect_symbols` with its normal budget. Each
fixture has one expected expression and nearby decoys. The baseline count is
incoming sites on the expected expression's lines. The expression column
checks for the full text in the baseline's selected source slice. The probe
column counts returned expressions and includes the compact JSON estimate for
the standalone result. Timings are local medians of 100 warm scans per
fixture, including source parsing and query matching. They exclude indexing,
MCP transport, and serialization.

| Language | File bytes | Baseline incoming sites | Baseline expression | Baseline tokens | Probe expressions | Probe tokens | Warm scan |
| --- | ---: | --- | --- | ---: | ---: | ---: | ---: |
| TypeScript | 1,393 | 0 | absent | 650 | 1 | 78 | 415.6 µs |
| C# | 226 | 1 `refs_in` site with `type-argument` | absent | 277 | 1 | 71 | 87.3 µs |
| Python | 218 | 0 | absent | 212 | 1 | 71 | 51.5 µs |
| Go | 218 | 0 | absent | 229 | 1 | 67 | 56.8 µs |

A separate 262,104-byte TypeScript fixture with 5,824 matching expressions
returned four and reported 5,820 omissions. Its response was estimated at
196 tokens and the median of five scans was 57.3 ms. The output cap bounds
response size, while computing the exact omission count still requires finding
all matches. The small synthetic fixtures establish feasibility for these
shapes. They give no estimate of real-repository recall or precision.

From the worktree root with the four grammars already installed:

```sh
.venv/bin/python -m pytest -q -s research/test_registrations.py
.venv/bin/ruff check research/registrations.py research/test_registrations.py
MYPYPATH=src .venv/bin/mypy --strict --explicit-package-bases research/registrations.py research/test_registrations.py
```

## Next gate

Evaluate a manually labeled local TypeScript corpus with genuine
registrations, lookalike callees, rebinding, cross-file imports, and crowded
inspection payloads. Compare the direct scan with an index-time collection of
argument sites and source windows verified against the indexed content hash.
Measure recall and candidate precision, warm inspection latency at the
95th percentile, and whether the default budget preserves baseline evidence.
Keep candidate sites separate from stored relations unless a resolver can
independently establish the declaration binding.

## VS Code sample

On the [pinned VS Code archive](large-lookup.md), 442 files under `src/**/*.ts`
contained the literal bytes `registerSingleton(`. We parsed those files and ran
the probe for each class. Of 616 class selections, 11 were outside its supported
scope and one exceeded its source limit. Deduplicating by file, line and argument
byte column gave 320 observed sites across 295 files, including `CommandService`
at `src/vs/workbench/services/commands/common/commandService.ts:113`.
This sample excludes alternate spellings and files without a local class.
Counts measure spelling matches. They cannot establish binding identity or recall.

### Independent TypeScript binding check

We repeated the scan at the same VS Code commit and recovered the same 320
expressions, paths, lines and class names. A TypeScript 6.0.3 compiler program
loaded the 295 matching files and `src/vs/platform/instantiation/common/extensions.ts`
with bundler module resolution, `noResolve`, `noLib` and no ambient type packages.
We checked two bindings per site without executing VS Code.

1. Locate the second argument at the recorded UTF-8 byte column converted to a
   UTF-16 offset. Check that the identifier belongs to the expected call. Its
   symbol's value declaration must be a top-level class in that file with the
   selected name and start line.
2. Follow the callee's import alias and compare its symbol with the symbol of
   the `registerSingleton` implementation in the platform module.

Both checks passed at **320 of 320** sites. This measures agreement on the
returned sample only. It excludes unsupported declarations, missing sites
and other repositories. A nested call with a shadowing parameter produced no
candidate, as expected for a top-level query. A local, unrelated function
named `registerSingleton` did produce a candidate. The class check passed
there, but the callee check rejected it. The standalone probe therefore stays
outside the MCP surface. Checking only the class would admit false positives.
