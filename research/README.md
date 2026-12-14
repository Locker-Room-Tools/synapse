# Synapse research

Start with the [0.9.0 handoff](NEXT.md) for the released baseline, open
questions and a self-contained first check. The [roadmap](ROADMAP.md)
preserves decisions across cycles.

The replays here run outside the installed package. The default MCP
profile exposes two tools. The original registration experiment below
predates the [TypeScript DI inspection mode](../docs/tools.md) in 0.8.0.

| Question | Results and limitations |
| --- | --- |
| Which token savings shipped, and how much survived agent follow-ups? | [Token savings by release and experiment](TOKEN_SAVINGS.md) |
| Can two calls recover both caller categories, and how much does the JSON cost? | [Caller and token replay](../docs/research/inspection.md) |
| Can explicit imports and re-exports resolve more Python calls? | [Python import evidence](../docs/research/python-imports.md) |
| Can a file show a registration outside the selected declaration? | [Same-file registrations](../docs/research/registrations.md) |
| How soon can the first declaration be opened while the global graph is unavailable? | [First probe](../docs/research/lazy-lookup.md) and [large repositories](../docs/research/large-lookup.md) |

## Reproduce the early navigation baseline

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
