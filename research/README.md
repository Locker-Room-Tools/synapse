# Navigation experiments

These experiments run outside the installed package. The default MCP interface, request
budgets and site dictionaries are unchanged. Only two changes affect normal use. Inspection
can preserve both test and non-test callers at a tie, and Python bare calls inside method
bodies no longer use the containing class to break a tie.

| Question | Results and limitations |
| --- | --- |
| Can two calls recover both caller categories, and how much does the JSON cost? | [Caller and token replay](../docs/research/inspection.md) |
| Can explicit imports and re-exports resolve more Python calls? | [Python import evidence](../docs/research/python-imports.md) |
| Can a file show a registration outside the selected declaration? | [Same-file registrations](../docs/research/registrations.md) |
| How soon can the first declaration be opened while the global graph is unavailable? | [Lazy source lookup](../docs/research/lazy-lookup.md) |

## Reproduce the baseline

Run from the repository root in a development environment with the required grammars
already installed. Use a fresh directory for each snapshot. The examples below use
`.ai/corpus` for the archive. Keep the baseline index built by the archived code
for comparing inspection on identical stored edges.

```sh
mkdir -p .ai
mkdir .ai/corpus
git archive b6ee279 | tar -xf - -C .ai/corpus
PYTHONPATH=.ai/corpus/src .venv/bin/python -m synapse index .ai/corpus
.venv/bin/python -m pytest -q research
MYPYPATH=src .venv/bin/mypy --strict --explicit-package-bases src tests research
```

The Python and inspection replays use that index. The registration fixtures and the
lazy comparison create temporary indexes. The lazy reader requires POSIX file
descriptors. The optional tokenizer is used only by the inspection replay.
