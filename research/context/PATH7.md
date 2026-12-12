# Cycle 7 · Caller excerpts on fixed routes

Use `mode="path", focus="source"` when an explanation needs the caller's
conditions or arguments. On POSIX, each hop can reference a shared `src`
window by zero-based index. Its `column` counts UTF-8 bytes from one.
`omitted` counts caller lines before and after the requested window.
The reader checks the indexed hash, byte location and spelling before
showing up to five lines on either side within the caller. Overlapping
ranges share text. Check `source_rejected`, `coverage.source_omitted`
and `payload_complete`. A bounded excerpt can miss a decisive guard.

## Replay

The [fixed two-hop cases](../benchmarks/CHAINS.md) require both call
locations. The [runner](path_source.py) compares orientation plus a plain
route, a route with excerpts, and a plain route followed by a line request
for each returned call. All three include misses. Counts cover compact
argument JSON and tool replies using o200k_base, excluding agent reasoning,
instructions, transport and answers.

| Corpus | Verified routes | Checked site lines | Plain | With excerpts | Separate windows |
| --- | ---: | ---: | ---: | ---: | ---: |
| Synapse | 28/32 | 56 | 21,186 | 27,904 | 32,636 |
| VS Code base | 32/32 | 64 | 22,114 | 30,510 | 35,683 |
| Total tokens | 60/64 | 120 | 43,300 | 58,414 | 68,319 |

Excerpts cost 14.5% less than separate lookups and 34.9% more than plain
routes. Plain and focused requests took 128 calls each, separate windows
248. The source checks compare each excerpt against disk and each separate
window's target line against disk. The ordinary window has a four-line
radius. These arms expose different amounts of surrounding source. This
replay measures retrieval cost when every verified route needs both sites.
Keep plain path as the default. Measure how often agents need further
evidence for guards beyond these windows.

Use the indexed roots and environment from the
[chain replay](../benchmarks/CHAINS.md#reproduce) with engine `5fade6e`.

```sh
uv run --offline --frozen --extra dev --with tiktoken==0.14.0 python -m research.context.path_source py "$d/py"
uv run --offline --frozen --extra dev --with tiktoken==0.14.0 python -m research.context.path_source ts "$d/ts/src/vs/base"
```

The integrated lexical resolver retained all 60 routes and 120 site
checks. Its totals were 43,304 plain, 58,418 focused and 68,323 with
separate line lookups. [Repeated agent sessions](../benchmarks/TRIAL7.md)
measure how often callers actually chose to continue reading.
