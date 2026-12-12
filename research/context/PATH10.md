# Cycle 10 · A second call route

Keep this experiment in research. A second route exposed both requested
calls in **6 of 7** deliberately selected branch questions. The first
route alone missed all seven. Ordinary batch inspection exposed all
seven and cost more tokens. On the [64 fixed questions](../benchmarks/CHAINS.md)
the candidate spent 60 extra internal inspections with no benefit.

## Method

The [replay](path10_replay.py) orients on the endpoint names and asks
for a path, with or without caller excerpts. The [candidate](path10.py)
keeps the original route. On success it intersects the start's callees
and destination's callers in one ordinary bounded inspection. It takes
the first shared exact or scoped handle in callee order outside the
original route. It rechecks each edge through the path engine, requiring
a direct call with matching endpoints. It never uses the question or
intermediate label to choose a route.

The second route has its own source array. Excerpts were checked against
disk. A failed check or an oversized combined response keeps the original
payload. A missing alternative leaves the search unresolved. The gateway
uses separate snapshots against immutable roots. Production would need
a bounded single-snapshot implementation. No MCP contract changed.

## Evidence and cost

Each arm uses two visible requests per question including orientation.
Tokens count compact arguments and replies with o200k_base. A hit requires
the labeled intermediate and both file and line witnesses with invocation
usage and exact or scoped resolution. This measures structural evidence,
not whether a solver explained the branch correctly.

| Set | Arm | Hits | Plain tokens | With excerpts | Visible calls | Extra internal inspections per run |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Fixed | Path | 60/64 | 43,304 | 58,418 | 128 | 0 |
| Fixed | Path plus alternative | 60/64 | 43,304 | 58,418 | 128 | 60 |
| Fixed | Ordinary batch | 57/64 | 161,565 | — | 128 | 0 |
| Branch | Path | 0/7 | 4,241 | 5,782 | 14 | 0 |
| Branch | Path plus alternative | 6/7 | 5,713 | 9,103 | 14 | 21 |
| Branch | Ordinary batch | 7/7 | 17,326 | — | 14 | 0 |

All 64 fixed replies stayed byte-identical in each mode. The four misses
skipped enrichment. On the branch set, adding a route raised visible
cost by 34.7% plain and 57.4% with excerpts. Each candidate request there
ran three additional inspections, one batch and two direct paths.
The ordinary batch arm includes its usual symbol source. Counts exclude
hidden responses, model reasoning and follow-ups. No speedup is implied.

## Which branch was visible?

The [four trial questions](../benchmarks/TRIAL10_KEY.md) are the first
four rows. Together they cost 2,626 versus 3,478 plain tokens and 3,440
versus 5,390 with excerpts. These are selected cases with known first-route
misses. They cannot establish prevalence. The maintenance pair reuses
the cycle 8 `py_owner` endpoints. The final row shares endpoints with
`ts_icon`, leaving six distinct pairs.

| Question | First route via | Requested helper and call lines | Second route hit |
| --- | --- | --- | --- |
| py_maint | `_stop_incompatible_writer` | `_install_missing_relation_index` 155, 137 | yes |
| py_list | direct | `_ensure_list` 103, 172 | yes |
| ts_fuzzy | direct | `doScoreItemFuzzyMultiple` 470, 483 | yes |
| ts_icon | `triggerConfettiAnimation` | `triggerFloatingIconsAnimation` 486, 231 | yes |
| py_toml | `_install_structured_config` | `_install_toml_config` 115, 329 | yes |
| ts_grid | `sanitizeGridNodeDescriptor` | `createSerializedNode` 946, 912 | yes |
| ts_rays | `triggerConfettiAnimation` | `triggerRadiantLinesAnimation` 493, 392 | no |

For `ts_rays`, the same endpoint query again returned FloatingIcons.
The switch also supports PulseWave and RadiantLines. Next compare a
short list of shared handles and invocation sites against eager second
route delivery. Measure whether solvers can pick the relevant helper
before requesting source and how often that costs an extra turn.

## Reproduce

Use the [frozen roots](../benchmarks/CHAINS.md#reproduce) for Synapse
`b6ee279` and VS Code `3677fc95d0132b38fd8e8b64b8946d4709499eca`.
Use the cycle 9 engine `b81ec61` for both. The runs used Python 3.14.4,
tree-sitter 0.27.0, tree-sitter-language-pack 1.28.1, Apple M4 and
cached local grammars and tokenizer. Two runs per indexed root yielded
identical JSON.

```sh
export SYNAPSE_NO_IGNORE_BOOTSTRAP=1
for lang in py ts
do
  root="$d/py"
  if [ "$lang" = ts ]; then root="$d/ts/src/vs/base"; fi
  uv run --offline --frozen --extra dev python -m synapse index "$root" --force
  uv run --offline --frozen --extra dev --with tiktoken==0.14.0 python -m research.context.path10_replay "$lang" "$root"
done
uv run --offline --frozen --extra dev python -m pytest research/context/test_path10.py
```
