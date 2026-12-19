# Synapse research

Start with the [0.9.0 handoff](NEXT.md) for the released baseline, open
questions and a self-contained first check. The [roadmap](ROADMAP.md)
preserves decisions across cycles.

The replays here run outside the installed package. The default MCP
profile exposes two tools. The original registration experiment below
predates the [TypeScript DI inspection mode](../docs/tools.md) in 0.8.0.

| Question | Results and limitations |
| --- | --- |
| How is Synapse migrating to [existing language backends](../docs/architecture.md#semantic-backend-architecture)? | [Cycle 63 remaining tool families](navigation/NATIVE-0.9-63.md), [cycle 62 installed family selection](navigation/NATIVE-0.9-62.md), [cycle 61 independent tool activation](navigation/NATIVE-0.9-61.md), [cycle 60 versioned tool activation](navigation/NATIVE-0.9-60.md), [cycle 59 tool identity at launch](navigation/NATIVE-0.9-59.md), [cycle 58 live tool replacement](navigation/NATIVE-0.9-58.md), [cycle 57 host tool discovery](navigation/NATIVE-0.9-57.md), [cycle 56 host provisioning and idle eviction](navigation/NATIVE-0.9-56.md), [cycle 55 installed readiness and TypeScript timing](navigation/NATIVE-0.9-55.md), [cycle 54 TypeScript discovery](navigation/NATIVE-0.9-54.md), [cycle 53 TypeScript worker lifetime](navigation/NATIVE-0.9-53.md), [cycle 52 TypeScript Language Service](navigation/NATIVE-0.9-52.md), [cycle 51 TSX call evidence](navigation/NATIVE-0.9-51.md), [cycle 50 Python package evidence](navigation/NATIVE-0.9-50.md), [cycle 49 Python import evidence](navigation/NATIVE-0.9-49.md), [cycle 48 Python environment selection](navigation/NATIVE-0.9-48.md), [cycle 47 C# target framework selection](navigation/NATIVE-0.9-47.md), [cycle 46 C# conditional signatures](navigation/NATIVE-0.9-46.md), [cycle 45 Rust trait evidence](navigation/NATIVE-0.9-45.md), [cycle 44 Rust toolchain coverage](navigation/NATIVE-0.9-44.md), [cycle 43 Rust call sites](navigation/NATIVE-0.9-43.md), [cycle 42 installed TypeScript discovery](navigation/NATIVE-0.9-42.md), [cycle 41 TypeScript discovery](navigation/NATIVE-0.9-41.md), [cycle 40 TypeScript membership](navigation/NATIVE-0.9-40.md), [cycle 39 TypeScript compiler inputs](navigation/NATIVE-0.9-39.md), [cycle 38 TypeScript dependencies](navigation/NATIVE-0.9-38.md), [cycle 37 TypeScript member calls](navigation/NATIVE-0.9-37.md), [cycle 36 C# constructor calls](navigation/NATIVE-0.9-36.md), [cycle 35 Python method callers](navigation/NATIVE-0.9-35.md), [cycle 34 coverage across five languages](navigation/NATIVE-0.9-34.md), [cycle 33 installed Python projects](navigation/NATIVE-0.9-33.md), [cycle 32 Python call evidence](navigation/NATIVE-0.9-32.md), [cycle 31 installed TypeScript projects](navigation/NATIVE-0.9-31.md), [cycle 30 TypeScript compiler calls](navigation/NATIVE-0.9-30.md), [cycle 29 installed C# projects](navigation/NATIVE-0.9-29.md), [cycle 28 Roslyn project calls](navigation/NATIVE-0.9-28.md), [cycle 27 trusted Rust workspaces](navigation/NATIVE-0.9-27.md), [cycle 26 installed server on trusted Go modules](navigation/NATIVE-0.9-26.md), [cycle 25 stdio lifecycle](navigation/NATIVE-0.9-25.md), [cycle 24 MCP backend paths](navigation/NATIVE-0.9-24.md), [cycle 23 Rust workspace features](navigation/NATIVE-0.9-23.md), [cycle 22 Roslyn imports](navigation/NATIVE-0.9-22.md), [cycle 21 Go path replay](navigation/NATIVE-0.9-21.md), [cycle 20 Go dependencies](navigation/NATIVE-0.9-20.md), [cycle 19 Go packages](navigation/NATIVE-0.9-19.md), [cycle 18 Roslyn projects](navigation/NATIVE-0.9-18.md), [cycle 17 Roslyn points](navigation/NATIVE-0.9-17.md), [cycle 16 Rust refresh](navigation/NATIVE-0.9-16.md), [cycle 15 Rust producer](navigation/NATIVE-0.9-15.md), [cycle 14 live path inspection](navigation/NATIVE-0.9-14.md), [cycle 13 Rust path replay](navigation/NATIVE-0.9-13.md), [cycle 12 active Rust calls](navigation/NATIVE-0.9-12.md), [cycle 11 background refresh](navigation/NATIVE-0.9-11.md), [cycle 10 contract and Rust integration](navigation/NATIVE-0.9-10.md), [cycle 9 paths, agent answers and edit recovery](navigation/NATIVE-0.9-09.md), [Rust SCIP and direct Roslyn](navigation/NATIVE-BACKENDS.md), [type evidence reaching agents](navigation/SEMANTIC-BACKENDS.md) |
| How expensive are warm calls and how soon do edits appear? | [v0.8.0 handler profile and shared watcher comparison](engine/PROFILE-0.9-06.md) |
| Which instructions reach agents and help them choose navigation modes? | [Agent Guidance & API Adoption](AGENT_GUIDANCE.md), [delivery](GUIDANCE-0.9-04.md), [mode choice](benchmarks/GUIDANCE05.md), [stopping](benchmarks/GUIDANCE07.md) and [compact constraints](benchmarks/GUIDANCE08.md) |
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
