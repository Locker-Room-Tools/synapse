# Cycle 72 · Inspection cost on mixed tasks and large batches

**Keep the budget optimization.** Compared with cycle 71 (`7eb6582`),
eight-symbol batches used 47.23% less CPU on the timed sample. All 23,695
replies matched byte for byte. Savings depend on budget pressure.

**Keep the handle dictionary offline.** It reduced ordinary historical
inspection replies by 2.40%. Agents have yet to demonstrate that they can
choose the right handle for a follow-up from this format.

## Mixed tasks

Four independent `gpt-6.2-sol` high sessions solved the same [eight new
questions](trial72.py). Each saw the question, real server instructions
and schemas. They chose search terms, modes and batch sizes. The first
evidence call had to be orient. At most six evidence calls per question
were allowed. Sessions a and b alternated arms, c and d reversed the
assignment. RC5 (`75b50ef`) and cycle 71 used the same frozen indexes.
The primary comparison includes all attempts.

An independent `gpt-6.1-terra` xhigh judge scored shuffled facts using
the [key](TRIAL72_KEY.md). The runner checked ordered physical locations
separately. All attempts passed both checks. All 32 attempts included
at least one voluntary batch. These questions require multiple citations
and often involve declarations in the same file. They favor batching.

| Both blocks | RC5 | Shared lists |
| --- | ---: | ---: |
| Facts and locations | 16/16 | 16/16 |
| Evidence calls | 38 | 41 |
| Orient / inspect / read | 18 / 19 / 1 | 18 / 23 / 0 |
| Multi-symbol inspections | 17 | 19 |
| Inspections with shared lists / references | 0 / 0 | 17 / 22 |
| Invalid requests | 0 | 0 |
| Request tokens | 1,750 | 1,905 |
| Setup reply tokens | 22,628 | 22,916 |
| Evidence reply tokens | 42,710 | 43,810 |
| Submitted answer tokens | 1,333 | 1,363 |
| **Visible exchange** | **68,421** | **69,994** |

**2.30% more tokens** with shared lists in live runs. The first block
cost 4.85% more and the second cost 0.25% less. Four sessions on eight
questions cannot establish that the format changes verification behavior.

| Question | RC5 | Shared lists | Evidence calls |
| --- | ---: | ---: | ---: |
| Click cleanup | 9,612 | 8,932 | 4 → 5 |
| pflag array updates | 6,428 | 6,330 | 4 → 4 |
| Serilog stack restoration | 8,985 | 11,114 | 4 → 6 |
| Rust base64 encoding | 8,108 | 8,361 | 4 → 4 |
| HTTPX shutdown | 7,635 | 7,152 | 4 → 4 |
| Go nullable UUID | 8,323 | 7,245 | 7 → 6 |
| NodaTime tick conversion | 8,663 | 10,772 | 5 → 6 |
| dotenv rewrite | 10,667 | 10,088 | 6 → 6 |

On Serilog all four sessions first inspected PushProperty, Push and
Dispose. Both shared-list sessions additionally verified the bookmark
constructor and GetOrCreateEnricherStack. On NodaTime one shared-list
session followed the overloads into both FromNanoseconds implementations
and a constant. One session on each arm repeated orient with narrower
terms. On dotenv every session continued past the initial 40-line window
of rewrite to see the file replacement. A shorter first reply alone
cannot eliminate those calls.

### Fixed actions

Replay both servers on all 32 setups and 79 evidence calls. The candidate
reproduced its recorded replies exactly after the CPU change. Expanding
lists and restoring the original estimate recovered every RC5 evidence
reply byte for byte. Of 42 inspections, 31 reused a list. The reduction
of 6,220 tokens exceeded 576 extra schema tokens (18 per setup).
Combined **replies** fell 134,923 → 129,279 (**4.18%**). Keeping only
the RC5 agents' actions saves 2,785 tokens and keeping only the other
arm's actions saves 2,859. These estimates hold the follow-ups fixed.
The live experiment includes their actual cost.

## Engine replay

For each sibling drop, the length of a one-row siblings object bounds
the largest possible decrease in the fresh JSON. That bound includes
the key and brackets even for the final row. Names use the same JSON
escaping as the real response. Counters can only grow and these rows
carry no file table entries. Skip reassembly only while the remaining
excess is strictly positive even after subtracting the bound. A step
without a bound forces a new check after removal. Keep the final exact
check, source selection, class peers and shared-list projection unchanged.

| Warm requests | Count | CPU change | Cycle 71 p95 | Cycle 72 p95 |
| --- | ---: | ---: | ---: | ---: |
| Same file, 3 symbols | 60 | −0.31% | 2.858 ms | 3.059 ms |
| Same file, 5 symbols | 60 | −11.06% | 6.276 ms | 5.060 ms |
| Same file, 8 symbols | 60 | −47.23% | 23.012 ms | 12.993 ms |
| Combined same-file sample | 180 | −34.46% | 17.079 ms | 6.697 ms |
| Historical agent requests | 124 | +0.25% | 2.263 ms | 2.212 ms |
| Container pairs, every 15th | 1,062 | −3.85% | 5.220 ms | 5.000 ms |
| Path fallback, every 10th | 685 | +0.01% | 2.734 ms | 2.613 ms |

The 60 eight-symbol calls removed 1,402 siblings. Full budget
serializations fell 2,167 → 824 (26,374,162 → 9,952,179 characters).
This excludes small per-row bounds and the final sharing projection.
Total CPU includes both. Changes on light workloads are near noise.
Wall times varied with host load, including an increase for triples.

Use the [cycle 71 replay](TRIAL71.md#engine-replay) with sharing on
in both persistent workers. Alternate execution order per request and
pass. Discard one warm pass, then take median total CPU change and
median wall p95 over seven passes for same-file, eleven for agent traces
and five for each sampled pair set. Time only inspect_symbols with
process_time_ns and perf_counter_ns.

For each of eleven frozen roots take the first six qualifying files
ordered by file_path. Require at least eight non-import symbols, then
take the first 3, 5 and 8 ordered by start_line and handle. This yielded
60 files. For every eleventh same-file request starting at zero, repeat
with all six focus values and budgets 500, 999, 1000, 1001, 2400 and
4000. Compare raw strings and check the character cap on all 612 probes,
180 same-file requests, 124 historical inspections, 15,930 direct
container pairs and 6,849 path fallback pairs.

## Handle dictionary

[Offline projection](../navigation/handles72.py) after sibling sharing.
Count only typed handle positions in selected symbols, parent, children,
inline siblings, class peers, resolved groups and source coverage. Count
extra identical declaration rows within a role, using the first four
fields of resolved groups independently of sites. Each repeated handle
goes into one response-local array in first occurrence order. Replace all
its occurrences with zero-based integers. Keep the original reply if
the projection does not reduce characters. Preserve the budget metadata
to isolate the field cost. No new instructions are priced.

| Ordinary inspections | Repeated handles / occurrences | Duplicate declaration rows / rows | Tokens before → after | Saving |
| --- | ---: | ---: | ---: | ---: |
| Historical agents, 124 | 328 / 2,723 | 125 / 2,455 | 182,416 → 178,039 | 2.40% |
| This trial, all 42 actions on shared lists | 261 / 878 | 182 / 770 | 61,921 → 58,322 | 5.81% |
| Container pairs, 15,930 | 74,608 / 400,666 | 12,522 / 355,089 | 30,249,992 → 29,222,089 | 3.40% |
| Path fallback, 6,849 | 6,462 / 218,403 | 1,454 / 202,597 | 14,108,864 → 14,030,545 | 0.56% |
| Same file, 180 | 3,256 / 6,288 | 1,869 / 5,127 | 428,521 → 381,274 | 11.03% |

All 23,125 round trips recovered the original bytes. None increased
token count. The 42 fresh actions produced 164 dictionary entries.
Each of the 44 distinct workspace and handle pairs resolved to the
same handle in a single-symbol follow-up on its frozen index.
Integers stay local to the offline decoder. Production
requests still require full handles or existing supported selectors.
Mechanical restoration cannot establish correct agent selection.

## Reproduce

Use the [cycle 70 inputs](TRIAL70.md#reproduce), Python 3.14 and
tiktoken 0.14.0 with o200k_base. Set RC4_SRC to the absolute **RC5**
src directory for the inherited worker. Use an isolated SYNAPSE_DATA_DIR.
The gateway runs actual MCP tools with workspace readiness bypassed on
frozen indexes. Follow the [Codex protocol](CODEX_AB.md).

```sh
python -m research.benchmarks.trial72 .ai/batch prepare .ai/roots.json
python -m research.benchmarks.trial72 .ai/batch a 1 show
# Complete sessions a through d, then shuffle the facts.
python -m research.benchmarks.trial72 .ai/batch blind
# Have the independent judge write scores.jsonl.
python -m research.benchmarks.trial72 .ai/batch join > .ai/joined
python -m research.navigation.handles72 < ordinary-inspections.jsonl
```

Use one compact inspection reply per input line. Count canonical
requests, replies and submitted answers once. Exclude shell wrappers,
solver instructions, private reasoning, grading and client history
replay. Actual billing was unavailable.
