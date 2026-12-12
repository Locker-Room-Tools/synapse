# Cycle 4 · Directed call paths

Use `synapse_inspect(symbols=[start, end], mode="path")` for two known
symbols. The directed search follows only indexed call usage kinds with
`exact` or `scoped` resolution. Each hop retains the source location,
usage, confidence and resolution. A path describes static evidence.
It cannot establish runtime execution or rule out other paths.

## Bounds

The [cycle 3 pilot](CYCLE3.md) loaded the whole filtered graph. Production
uses a single read snapshot and breadth-first queries on
`idx_relations_from_symbol_id`. It allows five hops and 64 symbols,
reserving room for the destination. Each expanded caller reads at most
128 raw relations plus a sentinel to detect truncation. A 64-row cap
missed four direct and two additional multi-hop pairs on this corpus.
The response reports `coverage.exhaustive=false` and any `limits_hit`.

## Reproduction

Use the Python grammar and a disposable data directory. From the integration
checkout with the development environment active, run

```sh
export SYNAPSE_NO_IGNORE_BOOTSTRAP=1
root=$(mktemp -d)
git archive b6ee279 | tar -x -C "$root"
python -m synapse index "$root"
python -m research.navigation.path_replay "$root"
```

[The replay](path_replay.py) backs up the index, enumerates reachable
ordered pairs using the offline Python graph under `src/`, then calls the
production inspection API for each pair. The reference shares the same
extracted relations. It measures traversal fidelity, leaving extraction
accuracy and unrelated pairs outside this comparison.

| Reference distance | Pairs | Found | Depth limited |
| --- | ---: | ---: | ---: |
| One hop | 660 | 660 | 0 |
| Multiple hops | 819 | 759 | 60 |

All 1,419 returned paths matched the reference shortest distance.
All 2,703 hops had matching stored evidence. One warm pass on a shared
host measured 0.66 ms median and 2.85 ms p95 per core inspection, excluding
MCP transport and readiness. Wider graphs can hit the symbol or raw row
limit sooner. These observations cannot guarantee a shortest path there.
