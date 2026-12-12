# First optimization cycle

The product baseline is `v0.7.0` (`36e710a`). The roadmap commit `f9943b9` adds
documentation only. Replays use the same source snapshot in both arms. Record the
snapshot separately from the commit of the engine running the experiment.

- E1/E2. Start with a local Synapse corpus. Record the Python and SQLite versions,
  sample selection, cold or warm state and stage timings. Compare serialized bytes
  for every request. Include an oversize input, a small response and a batch.
  Keep query plans and call counts alongside timings. Use a larger pinned corpus
  before generalizing.
- C1. Use the same target IDs in both arms. Count tokens with the tokenizer named
  in the report, normalize file indices and compare relation sites, source prefixes,
  visible peers, omitted counts and ability to locate imports. Separate availability
  of evidence from the behavior of an autonomous agent.
- N1. For a known line in a long symbol compare all tool responses needed to get
  there. Test boundary lines, stale hashes, invalid coordinates and a target beyond
  the first source window. Preserve provenance and bounded coverage.

For integrated verification run `uv sync --locked --extra dev` with grammars
installed, followed by the checks below from the integration worktree.

```sh
.venv/bin/ruff check .
.venv/bin/ruff format --check .
MYPYPATH=src .venv/bin/mypy --strict --explicit-package-bases src tests research
.venv/bin/python -m pytest -q --cov=synapse tests research
```
