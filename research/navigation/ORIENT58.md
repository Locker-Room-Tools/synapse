# Cycle 58 · When a second orientation earns its cost

Keep the existing MCP defaults. Test a targeted exact lookup when the
caller can supply two symbol names, with an optional file per name.
In this [offline comparison](orient58.py) the first lookup can use
names alone. Request a file only for a still-missing handle. This
retained every previously visible pair, added 39 verified paths and
reduced **all reply tokens by 9.44%**. When both paths were known at
the start, one lookup cut all reply tokens by 23.99%.

## Denominators and controls

Use the full [cycle 56 replay](MISSES56.md). Of 13,033 pairs across 19
projects, 19 have an unindexed endpoint and get zero calls in all arms.
The remaining 13,014 yield requests in 16 projects. The client already
knows the endpoint names, which handles it needs and the correct file for
a retry. The compiler verifies paths after retrieval. The selector never
sees a compiler label or byte offset.

The original 3,112 tasks needing clarification used 3,469 extra calls.
The 1,380 tasks still missing a handle spent 1,502,226 reply tokens on
retries. Of the 1,732 that recovered both handles, 141 got verified
paths, one got an unverified path and 1,590 reached a path miss.
Measuring only the 1,380 failures would overstate the case for removing
the retry. This is a decision by the benchmark client. The MCP handler
does not automatically issue a second orientation.

| Policy | Retries | Orient tokens | Missing pairs | Verified paths | All calls | All reply tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original | 3,469 | 11,784,516 | 1,380 | 4,773 | 34,966 | 28,003,835 |
| First reply only | 0 | 9,504,134 | 3,112 | 4,632 | 28,175 | 22,481,019 |
| Include weak candidates | 2,570 | 11,294,281 | 1,126 | 4,774 | 34,574 | 28,134,924 |
| Also skip clustered names | 2,569 | 11,293,233 | 1,127 | 4,774 | 34,571 | 28,132,158 |
| Original then compact retry | 3,469 | 11,701,496 | 748 | 4,812 | 36,191 | 29,227,478 |
| Exact names only | 0 | 6,177,835 | 1,805 | 4,733 | 30,688 | 21,763,637 |
| Exact names then file if needed | 1,870 | 7,833,231 | 748 | 4,812 | 34,592 | 25,359,213 |
| Both files known up front | 0 | 3,812,401 | 778 | 4,812 | 32,662 | 21,285,548 |

The two recommended experiments reduced reply tokens in each of the 16
projects with calls. Each retained the same 12 unverified paths as the
original. Both gave the client every previously verified path. Exact
names alone lost 66 such paths and added 26. The file retry matters.

## Why some smaller policies lose

- Considering weak rows as candidates saved 899 retries. It also exposed
  253 additional pairs without a verified route. Following each miss with
  the usual inspection raised overall cost by 0.47%. Keep candidate
  visibility separate from confidence in the target.
- Skipping a file retry when all visible homonyms already shared that
  file saved only one more call and lost a handle pair in hashbrown.
  A partial reply cannot prove that the file has no other declarations.
- Compact retries alone recovered 632 pairs but left the expensive first
  response untouched. Another 593 path misses triggered fallback. They
  explain why optimizing only the retry can increase total context.

## Scope of the prototype

The exact page groups literal case-sensitive non-import declarations by
name or by (file, name). Each group exposes its indexed total. Compare
it to returned rows for truncation. Round-robin rows carry the handle,
line, short owner and, when needed, the file path. The limit is 3,200
JSON characters. Candidates are sorted by line and handle. The experiment
preloads the index and caches projections, charging the full response
per use. It measures no server speed.

The client checks handle visibility against a known answer and retries
only missing endpoints. It cannot measure a model's ability to select
among overloads, guess an unknown name, discover a file or interpret
metadata omitted by this smaller format. An agent needing manual reads
could erase the gain. Keep fuzzy and path discovery available. Test
selection and request count blind before adding a tool parameter or
changing the managed instruction. A candidate instruction for a separate
ablation is “Check weak candidates for a matching file and declaration.
Refine once when a new identifier or narrower path can distinguish them.”

## Reproduce

Use the [frozen inputs and diagnostics](MISSES56.md#reproduce). Append
`--orient` to each `research.navigation.misses56` invocation, one per
project. Sum each arm's `orient`, `retry_tokens`, `retries`, `calls` and
`tokens`. Compare status transitions per ordered pair. The runner checks
the baseline orientation costs and visibility, reuses the recorded
downstream costs when both handles were originally visible and executes
the path request and usual fallback for newly exposed pairs. All totals
use `o200k_base` on response strings alone, excluding requests and IPC.
