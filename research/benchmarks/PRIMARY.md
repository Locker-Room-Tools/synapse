# Primary language replay, cycle 12

The [manifest](projects.tsv) pins three development repositories and one
separate control per language. Each input contains up to 48 files of the
selected language, each at most 128 KiB. Selection prefers production
paths and then orders by path digest. The resulting 723 files are slices
of 16 repositories. Imports and build configurations may be incomplete.
Use this check for index integrity and navigation regressions. Use the
[C# compiler check](../navigation/CSHARP12.md) and
[Go compiler check](../navigation/OWNERS12.md) for target accuracy.

## Results

Compare the runtime at `900d9f7` with `235a2fb` using the same harness.
Both passed SQLite integrity and foreign key checks and returned the
expected name, handle and path on all 256 inspections. Each run samples
up to 16 non-import declarations per repository, preferring functions
and methods. Changes to extracted declarations moved 14 of those slots.
Pair the other 242 by repository, file, line, name and kind. No previous
bare-name orientation hit was lost. No paired source text got shorter.

| Language | Files | Paired | Orientation hits both runs | Tokens before → after | Visible sites before → after |
| --- | ---: | ---: | ---: | ---: | ---: |
| C# | 159 | 64 | 56 | 84,153 → 84,070 | 423 → 415 |
| C | 192 | 58 | 58 | 62,532 → 59,788 | 252 → 252 |
| Go | 180 | 59 | 59 | 65,191 → 53,240 | 308 → 307 |
| Rust | 192 | 61 | 59 | 72,988 → 74,607 | 292 → 289 |

Tokens cover one orient and one inspect per paired declaration with
`o200k_base`. Equal counts do not guarantee identical content. The
Rust cost increased by 2.2%. Sites can move between groups or disappear
as proofs change. No latency or end-to-end task claim follows from this run.

## Reproduction

Use an editable dev environment with the four grammars installed.
The first command explicitly downloads the pinned source archives.
Reusing a verified directory skips downloads. The second runs offline
with a cached tokenizer and temporary indexes. Keep inputs outside the
indexed source tree. No project code is executed.

```sh
d=$(mktemp -d)
python -m research.benchmarks.corpus "$d/inputs" --suite core
uv run --offline --frozen --extra dev --with tiktoken==0.14.0 \
  python -m research.benchmarks.matrix "$d/inputs" --suite core > "$d/core.jsonl"
```

Repeat with `holdout` after choosing the implementation. Use `all` for
a combined replay. For the baseline, export the earlier runtime from
Git and prepend it to the module search path before running the same
matrix command with a separate output file.

```sh
git archive 900d9f7 src | tar -x -C "$d"
export PYTHONPATH="$d/src:$PWD"
```

Check the revision and digest for each paired repository. Join
`observations` by `(repo, key)` before comparing `found`, `tokens`,
`source_chars` and `sites`. Treat duplicate keys as ambiguous.
