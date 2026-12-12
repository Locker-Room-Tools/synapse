# Parallel optimization work

Use [the roadmap](ROADMAP.md) for priorities and [the baseline](benchmarks/BASELINE.md)
for comparisons. All three tracks start with the same source as v0.7.0. The
integration branch name is provisional. No publication is scheduled.

| Branch | First assignment | Owned changes |
| --- | --- | --- |
| `perf/engine` | E1 and E2 | Profile inspection and budget enforcement. Keep output stable. Use `research/engine/` for the replay and findings. |
| `perf/context` | C1 | Measure sibling selection, including imports and recovery. Keep the pilot in `research/context/`. |
| `feat/navigation` | N1 | Compare direct line access with continuation windows. Keep the pilot in `research/navigation/`. |
| `integration/0.8.0` | Review and validation | Cross-track replay, shared docs and integration tests. |

Use a separate worktree, virtual environment and absolute `SYNAPSE_DATA_DIR`
per branch. Start commands in the intended worktree. Check `git status -sb`
before editing. In the local setup, source `.ai/env.sh` from the worktree root
to select the environment. Keep machine-specific artifacts under `.ai/`.

Record what changed, how to rerun it, results, limitations and the next decision
in each track's `STATUS.md`. Commit only the files for the track. Hand the commit
ID to the coordinator. Coordinate shared changes to inspection, MCP descriptions,
schema and writer contracts before editing. The coordinator updates the roadmap.
Keep benchmark results from overlapping jobs clearly labeled. Reserve a quiet
run for latency comparisons. Do not mix a semantic change into a speed comparison.
