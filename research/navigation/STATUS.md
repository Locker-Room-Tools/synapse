# N1 · Opening a known use line

## Acceptance criteria

Start with a known caller handle and a one-based absolute use line. A relation's
site identifies the use. Its endpoint identifies the declaration. Exclude the
common discovery step from both paths and count every subsequent request.

- **Sequential** — request the caller via `inspect_symbols` with its public default
  budget. Follow only the returned `next` tokens until the response contains the
  use. Check for gaps, overlaps and progress. Bound the walk and report failure
  if the target is unreachable.
- **Direct** — open a bounded source window including the use. Verify the bytes
  against the indexed content hash with `read_verified_source_window`. Stay
  within the symbol and the wire size cap. Report the file, handle, inclusive
  span and exact lines omitted on each side. Never imply complete coverage from
  a partial window.
- **Parity** — compare the exact target line in both results against the expected
  call. Include a use in the head, a distant use requiring multiple continuations,
  both symbol boundaries and overlapping windows. Check that omitted context
  can be recovered. Reject invalid line numbers, stale bytes and missing files
  without emitting misleading source.
- **Measurement** — record requests and response characters separately. Distinguish
  source-only projections from full inspections. Do not infer agent accuracy,
  token savings or latency from these counts.

## Real examples

On Synapse `c82a8ab`, the incoming sites of `enforce_budget` in
`src/synapse/core/navigation/` give the following checks. Each is a scoped,
medium-confidence invocation. The sequential spans came from standalone
inspections of the callers followed by their actual continuations.

| Caller | File | Use | Head | Continuation |
| --- | --- | ---: | --- | --- |
| `_inspect_in_session` | `inspection.py` | 774 | 589–628 | 629–777 |
| `orient_workspace` | `orient.py` | 638 | 418–457 | 458–638 |
| `preview_orientation` | `preview.py` | 383 | 305–344 | 345–383 |

## Reproduction

Run from the checkout root in the project's development environment.

```sh
python -m research.navigation.pilot
python -m pytest -q research/navigation
```

The synthetic case uses a temporary SQLite index and a generated Python function
at lines 4–604. No parser or existing workspace is needed. The two targets
exercise a head hit (8) and a distant use (580).

To replay the three observed sites, use a checkout with the same navigation
sources and an existing Synapse index under the exported `SYNAPSE_DATA_DIR`.
These handles and use lines are pinned to the source revision above. The
command prints the caller and the four numeric columns from the results table.

```sh
python - <<'PY'
import json
import os
from pathlib import Path
from research.navigation.pilot import open_direct, open_sequential
from synapse.core.index import SymbolIndex

root = Path.cwd()
cache = Path(os.environ["SYNAPSE_DATA_DIR"]) / "workspaces"
metadata, = (p for p in cache.glob("*/metadata.json")
             if json.loads(p.read_text())["path"] == str(root))
index = SymbolIndex(metadata.with_name("index.sqlite"))
targets = {"s_1ldKlSBovgErMInaI5W-rA": 774, "s_d5wIKe2S4vKV_bG9jkhL4Q": 638,
           "s_dBPHutTI9K_yGu8TDfYvYg": 383}
with index.read_session() as reads:
    symbols = reads.get_symbols_by_handles(list(targets))
    hashes = reads.content_hashes_by_path([s.file_path for s in symbols.values()])
for handle, line in targets.items():
    symbol = symbols[handle]
    seq = open_sequential(index, root, symbol, line)
    wire = open_direct(root, symbol, hashes[symbol.file_path], line)
    direct = json.loads(wire)
    assert direct["text"].split("\n")[line - direct["lines"][0]] == seq.line
    assert "enforce_budget(" in seq.line
    print(symbol.name, seq.requests, 1, seq.response_chars, len(wire))
PY
```

Run on 2026-12-12, Apple M4, Python 3.14.4, tree-sitter 0.27.0,
tree-sitter-language-pack 1.28.1. Counts per paired run, confirmed on replay. The Synapse index
was warm. Other tracks ran concurrently. No timing comparison was attempted.

## Results and decision

Each direct request returned the exact expected line in a window of up to four
lines on either side, clipped to the symbol. Sequential requests include the
initial inspection and all continuations through the target.

| Target | Sequential requests | Direct requests | Sequential characters | Direct characters |
| --- | ---: | ---: | ---: | ---: |
| Synthetic, line 8 | 1 | 1 | 1,517 | 262 |
| Synthetic, line 580 | 4 | 1 | 13,018 | 282 |
| `_inspect_in_session` | 2 | 1 | 13,276 | 468 |
| `orient_workspace` | 2 | 1 | 15,767 | 477 |
| `preview_orientation` | 2 | 1 | 7,684 | 495 |

Keep this as an offline candidate. Direct access saved one request for each
observed Synapse use and three for the distant synthetic use. It saved none for
the head hit. The response sizes measure different evidence. Direct access omits
the graph and returns only source, identity and coverage. Sequential inspection
also returns structural evidence. Direct access assumes the symbol and indexed
hash are already resolved. Its single request is simulated. It adds no MCP API.

The tests cover overlapping windows, recovery of omitted lines, symbol edges,
invalid positions, missing and changed files, and refusal of oversized windows.
The pilot checks a fixed hash. A live API would also need to preserve the
original site's provenance across reindexing. These line windows may split a
block. A follow-up should compare block-aware windows on tasks requiring the
guard or argument as well as the call, counting any extra recovery requests.

## Cycle 2 · Direct inspection in the current snapshot

The integration branch now accepts a known line and one containing symbol
in `synapse_inspect`. The current file must match the indexed hash. If a
caller moved during a reindex, refresh the site before requesting its new
line. A bare coordinate cannot authenticate the original site. Windows
still use a radius of four and can split a block.

[known_sites.py](known_sites.py) exercises the actual core paths introduced
in `d69a74c` and corrected in `56691cb`. It reads a backup of an existing
index and compares the target line from both responses with the file.
Use the frozen roots and tooling in [the engine report](../engine/SQL.md).
Run from the integration worktree with the data directory belonging to
each indexed workspace.

```sh
python -m research.navigation.known_sites "$WORKSPACE"
```

For each workspace, sample 16 caller functions or methods in each stratum
from stable ID order with seed 822. Select the last resolved exact or scoped
invocation in the first 40 lines or beyond them, respectively. A caller can
qualify in both strata. Count all sequential requests until the line is
visible, including the first inspection. The direct path includes the
window request. Both paths start with a known handle and absolute line.

| Workspace and stratum | Sequential calls | Direct calls | Sequential characters | Direct characters |
| --- | ---: | ---: | ---: | ---: |
| Synapse head | 16 | 16 | 51,994 | 10,910 |
| Synapse distant | 32 | 16 | 108,550 | 10,917 |
| VS Code base head | 16 | 16 | 52,685 | 9,318 |
| VS Code base distant | 32 | 16 | 118,474 | 10,966 |

All 64 targets matched on 2026-12-12. The 96 to 64 request reduction
depends on this balanced sample. Direct responses omit graph evidence.
This replay measures line access only. It excludes discovery, agent
reasoning, extra requests for enclosing guards and full task costs.

The first run exposed an omitted blank row at the end of a head window
in `_collect_bridges`. The fix preserves blank rows and follows parser
LF coordinates even when Unicode separators occur in literals. Against
v0.7.0 the broader 310-case inspection replay changed two responses, both
restoring the final blank row in the same `WatchLock` slice. One token
estimate rose by one. The other 308 responses were byte-identical.
