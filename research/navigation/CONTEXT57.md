# Cycle 57 · Recovering a hidden handle and showing weak sites

## Choosing a retry

Across the [cycle 56 failures](MISSES56.md), 1,380 questions lost the
start handle even after a retry in its file. They cover 314 distinct
starts. Replace that retry offline and score whether the expected handle
is visible anywhere in the response. Assume a known file in both arms.

| Retry | Questions with start visible | Distinct starts visible | Of 39 with a verifiable route if both handles known | Retry tokens |
| --- | ---: | ---: | ---: | ---: |
| Original scoped request | 0 | 0 | 0 | 1,415,502 |
| Scoped orientation with known qualified name | 652 | 186 | 39 | 967,506 |
| First compact page with short name | 367 | 82 | 26 | 1,435,126 |

Only the qualified arm has the indexed qualified name as an input. An
agent might lack that information. The compact arm filters indexed
non-imports by exact name and file. It returns handles, line numbers
and up to 64 signature characters in source order with an omitted count
under 3,200 JSON characters. The first page can miss later declarations.
Neither experiment measures the ability to select the right row.

The union covers 816 questions. For Dapper's eight hidden QueryAsync
starts the compact page covered all 136 questions and the qualified
retry covered none. **None of those 136 has a verified indexed path**
even with both handles supplied. Fix the graph before adding an
automatic second retry. A scoped qualified name is already usable
with the existing tool when known.

## Evidence at a weak site

Keep the same 550 single-declaration leads from [cycle 56](MISSES56.md#name-only-leads).
Check the caller handle, bounds, indexed file digest and spelling at
the one-based byte column. Return a standalone non-exhaustive
`not-found` payload with an unverified site, file, coordinates and
source, capped at 960 JSON characters. Do not assert a target or path.

| Standalone payload | Available | Total o200k_base | Median | Maximum |
| --- | ---: | ---: | ---: | ---: |
| Previous candidate hint | 550 | 86,102 | — | — |
| Site line | 550 | 33,536 | 62 | 91 |
| Site with at most one line on either side | 550 | 41,922 | 75 | 114 |

All ten previously unsupported candidate bindings still have readable
sites. A valid excerpt cannot prove a binding. These hints cost extra
if the user still needs both fallback inspections (1,119,328 tokens
across the 550 tasks). Test false claims and follow-up calls blind
before changing the MCP response.

## Reproduce

Follow the [original replay](MISSES56.md#reproduce) for every pinned
project and append `--context` to each `misses56` invocation.
Aggregate `qualified`, `compact` and their intersections with
`oracle_found` per question. Deduplicate starts by project and first
physical endpoint. Sum `prior_retry`, `retry_tokens` and `compact_tokens`
only for retries. Each `excerpt_0` or `excerpt_1` value prices one
standalone hint. Repeated inputs are cached for replay and charged per
question. This experiment measures payloads only.
