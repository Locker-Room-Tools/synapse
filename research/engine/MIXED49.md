# Cycle 49 · Language boundaries and broad edits

Combining unrelated source trees changed the resolution of **7,410 of
97,722 sites** with writer 36. With writer 37, all 97,722 sites matched
their separate language builds. This measures interference between source
trees. The [Go](GO49.md) and [C#](ROSLYN49.md) comparisons separately
check actual targets against compilers.

## Mixed workspace

The [replay](mixed49.py) builds five temporary roots with distinct
subdirectories. It then moves the same source directories into one
workspace, preserving all relative paths. For each writer, compare the
mixed and separate builds on source language, file, line, byte column,
spelling and usage kind. Require the same sites. Compare the resolution,
target symbol ID and target language at each site.

| Language | Input | Files | Symbols | Sites |
| --- | --- | ---: | ---: | ---: |
| Python | Click and pytest internals | 96 | 5,663 | 10,751 |
| C# | Dapper and MediatR | 325 | 7,074 | 30,243 |
| Go | Gin and Cobra | 135 | 4,203 | 15,040 |
| Rust | ripgrep and serde_json | 178 | 7,124 | 23,582 |
| TypeScript | VS Code copilot directory | 105 | 5,477 | 18,106 |
| Total | | 839 | 29,541 | 97,722 |

In the old mixed build, 2,526 unresolved references acquired unrelated
foreign `unique-name` hints. None of those hints qualified as a trusted
call. Another 2,913 unresolved references became ambiguous. Of the
previously unique hints, 1,644 became ambiguous and 90 became scoped.
Of the exact matches, 184 became unique hints, 28 became ambiguous and
25 became scoped. The sample combines independent projects on purpose.
It does not estimate the rate in a typical multilingual application.

A [small control](../../tests/core/indexing/test_resolution_languages.py)
shows the stronger failure mode. If the only declaration of `Sink.save`
is in C#, a Python `def run(s: Sink): s.save()` could report an exact
call to it. The new build leaves this unresolved. Adding the Python
class restores the exact local-language match. The test removes it
again and compares both incremental writers with fresh builds.

The registry lists groups that can share candidates. They cover
JavaScript with TypeScript and TSX, C with C++, Objective-C and CUDA,
C# with F#, and Java with Kotlin, Scala and Groovy. Other languages
match within their own language. Tests exercise script-family resolution
and check membership of the other groups. There is no general FFI or
build-system analysis. Same-language projects can still compete, and
a bridge across groups may lose a name-only hint.

## Crowded names and import changes

The [watch replay](dependencies49.py) generates 64 Python callers of
`s.save()` and `dispatch()`, plus 64 TypeScript files using the same
common names. Rename the Python method and restore it. Switch a Python
re-export to a second module and back. Append a newline to all Python
callers in one batch and undo it. Verify every first-pass state against
a forced build including the dependency facts, map and FTS probes.
Assert all 64 calls to `dispatch` reach the intended module in every
state. The tests repeat the sequence below and above the 16-file cutoff.

| Edit and reversal | Additional parses | Median wall ms | Median CPU ms |
| --- | ---: | ---: | ---: |
| Method rename | 128 → 64 | 28.62 → 21.40 | 28.09 → 20.90 |
| Re-export switch | 64 → 64 | 20.05 → 19.84 | 19.56 → 19.42 |
| 64-file batch | 0 → 0 | 29.68 → 28.41 | 29.11 → 27.88 |

Count only parses of files outside the edit list. The timing covers
`WatchWorker.apply_batch` including the counting mock, excluding file
writes and verification. Each row has 20 observations per revision.
Only the rename eliminated dependent parses. Small timing differences
on the other rows are inconclusive. The coarse filter admits all groups
of a mixed edit, so some unnecessary checks remain possible.

## Reproduce

On macOS arm64 with Python 3.14.4, use the locked dev and events extras,
local grammars, [cycle 45 archives](MULTI45.md) and the [pinned VS Code
checkout](MAP45.md). Run from the new checkout. Each invocation uses a
new temporary workspace. Separate the timing run from other CPU-heavy work.

```sh
export PYTHONHASHSEED=0
old=$(mktemp -d)
git archive f1c16fb src | tar -xf - -C "$old"
for source in "$old/src" "$PWD/src"
do
    PYTHONPATH="$source" python -m research.engine.mixed49 "$archives" "$vscode"
done
for source in "$old/src" "$PWD/src" "$PWD/src" "$old/src"
do
    PYTHONPATH="$source" python -m research.engine.dependencies49 --size 64 --repeat 5
done
```

Exclude step zero from timings. During an earlier run alongside several
suites, the same rename had median wall times of 184 and 98 ms. The
additional parse counts were identical in both runs.
