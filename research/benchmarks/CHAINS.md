# Cycle 5 · Two-hop source evidence

The [runner](chains.py) carries 64 cross-file questions with known witnesses.
It asks which function links two named endpoints and requests both call
locations and resolution. A model can receive the output of `--prompts`
without seeing the labels. The following replay is deterministic.
It scores the evidence exposed to an agent, with no autonomous model,
paid calls, transcript judge, manual file fallbacks or reasoning costs.

## Labels and score

The [Python](py.paths) and [TypeScript](ts.paths) manifests each hold 32
cases. Each line contains the source file and function, first call line,
intermediate file and function, second call line, then destination file
and function. They were fixed before testing the new resolver. Candidates
came from top-level function declarations, direct identifier calls,
same-file names and explicit imports in source, independently of Synapse
relations. The selection used Python AST and TypeScript syntax trees,
excluded direct shortcuts and multiple observed intermediates, favored
distinct starts, and checked the two source lines. The 64 TypeScript
call occurrences include 59 distinct sites. This is a deliberately narrow
positive set. It cannot measure false positives on unrelated symbols.

Both arms run orientation on the two endpoint names, require exact file
and name matches and use the returned handles. The second request uses
either `mode="path"` or ordinary batch inspection of both endpoints.
The scorer requires both file/line witnesses, the labeled intermediate,
invocation usage and `exact` or `scoped` resolution. For the batch the two
groups must share the same intermediate handle. A heuristic match counts
as weak. An unexpected returned chain requires review.

## Results

| Snapshot | Path verified | Batch verified | Batch weak | Path tokens | Batch tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Synapse, cycle 4 | 2/32 | 2/32 | 24 | 16,054 | 81,852 |
| Synapse, cycle 5 | 28/32 | 26/32 | 4 | 21,186 | 82,347 |
| VS Code base, both engines | 0/32 | 0/32 | 20 | 16,208 | 77,700 |

All endpoints were found. Each cell for cost covers 64 tool calls including
orientation, measured with o200k_base on compact JSON arguments and replies.
The two arms include misses. Low token cost for a failed route conveys no
efficiency win. Neither the 25–35% end-to-end target nor model accuracy
can be inferred from this replay.

All four remaining Python misses involve an imported name with
`unique-name` resolution. TypeScript had 52 heuristic and 12 ambiguous
occurrences. All 33 cross-file occurrences have matching relative named
imports with `.js` specifiers and directly exported `.ts` targets.
Twenty routes start with a local call, eleven end with one and only one
uses two imports. An import-only pilot could therefore recover at most
one complete route. Test local binding and imports together, including
parameters shadowing imports, type-only imports and overloads such as
`timeout`, `readdir` and `h`. Do not promote a name match by itself.

## Reproduce

Use the development environment, local grammars and cached tokenizer.
Run from the integration checkout with the pinned VS Code Git objects.
The engine archive is independent of the source corpus.

```sh
export SYNAPSE_NO_IGNORE_BOOTSTRAP=1
d=$(mktemp -d)
mkdir "$d/py" "$d/ts" "$d/previous"
git archive b6ee279 | tar -xf - -C "$d/py"
git archive a018c8e src | tar -xf - -C "$d/previous"
git -C "$VSCODE_REPO" archive 3677fc95d0132b38fd8e8b64b8946d4709499eca src/vs/base | tar -xf - -C "$d/ts"
for engine in "$d/previous/src" "$PWD/src"
do
  export PYTHONPATH="$engine:."
  for lang in py ts
  do
    root="$d/py"
    if [ "$lang" = ts ]; then root="$d/ts/src/vs/base"; fi
    python -m synapse index "$root" --force
    uv run --offline --frozen --extra dev --with tiktoken==0.14.0 python -m research.benchmarks.chains "$lang" "$root"
  done
done
```
