# Cycle 66 · Inspecting a pair on request

Based on `b2f84a5`. Keep `mode="compact"` as an explicit option for two
endpoints. Leave automatic fallback, candidate lines and orientation
packing outside the default response. The two experiments below use
different tasks and baselines. Their savings cannot be added.

## Engine replay

The core skips hierarchy lookups and peer enrichment before returning
the ordinary budgeted one-hop evidence. It retains source verification,
continuations, stored relation labels, missing selectors and coverage.
No additional tool, path search or session state is involved.

The default two-tool schema measured 790 → 795 estimated tokens with
Python 3.12 and 760 → 764 with Python 3.14. The managed skill measured
1,098 → 1,089. These are the repository's character-based checks,
separate from the o200k_base reply measurements below.

| Input | Pairs | Ordinary reply tokens | Compact reply tokens | Saving | Median paired CPU reduction |
| --- | ---: | ---: | ---: | ---: | ---: |
| Go | 59 | 86,471 | 79,490 | 8.07% | 9.26% |
| Rust | 2,420 | 4,672,028 | 3,024,055 | 35.27% | 21.67% |
| C# | 4,370 | 9,350,365 | 6,410,118 | 31.45% | 29.69% |
| All | 6,849 | 14,108,864 | 9,513,663 | **32.57%** | **27.25%** |

Replay the [cycle 59 inputs](../engine/INSPECT59.md#reproduce) with
Python 3.14.4. Compare the same two handles with default and compact
InspectRequest against one read-only index. All ordinary replies matched
the cycle 59 SHA-256. Both arms stayed within 9,600 characters. Comparing
[coordinates](../navigation/fallback59.py) separately per pair for source
ranges and relation or hypothesis pointers found zero losses. Compact
added 523 pointer coordinates across C# requests. This checks visible
locations. It does not evaluate the semantics of an inferred route.

Time only inspect_symbols with process_time_ns. Alternate the first arm
per pair and reverse it per pass. The four CPU totals in seconds were
8.255 → 5.949, 8.473 → 6.124, 12.866 → 9.420 and 15.435 → 11.377.
Use the median of within-pass changes. Concurrent jobs affected absolute
times. Go was faster in two passes and slower in two. Its sample is too
small for a reliable speed claim. Count o200k_base tokens in a separate pass.

## Independent candidate check

Freeze [cycle 65 rules](../navigation/hints65.py) before selecting any
new cases. Use [Roslyn](../engine/roslyn49.cs) call locations and
[all two- and three-hop pairs](../navigation/flows52.py) across files.
The [audit](../navigation/holdout66.py) checks membership on any recorded
route for the pair. It reports only misses for mapped endpoints.

| Project | Pairs | Misses | Original leads | Outside routes | Strict leads | Outside routes after filtering |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| FluentValidation 11.11.0 | 313 | 295 | 73 | 0 | 0 | 0 |
| NodaTime 3.2.2 | 2,368 | 1,683 | 344 | 54 | 11 | 0 |
| Serilog 4.2.0 | 512 | 454 | 94 | 9 | 15 | 0 |
| All | 3,193 | 2,432 | 511 | 63 | 26 | 0 |

All endpoints mapped. The 26 retained leads cover just **seven distinct
file and line combinations**. All 15 Serilog leads share line 48 in
JsonValueFormatter.cs. Three NodaTime pairs have an endpoint with
multiple indexed method or constructor declarations sharing its qualified
name. A physical line cannot prove the binding of an overload. Keep this
feature experimental given its 1.07% reach across misses.

## Agent comparison after a miss

Select [six questions](trial66.py) with six different retained lines,
five from NodaTime and one from Serilog. Each starts at the same point
after an unsuccessful search. The initial result is the actual full or
compact inspection of both endpoints. Marked adds the frozen candidate to
compact in the evaluation gateway only. Full recovery remained available.

| Arm | First replies | Requests | All replies | Answers | Visible total | Calls | Manual reads | Correct sites | Behavior |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Full | 12,086 | 446 | 32,365 | 578 | 33,389 | 23 | 4 | 6/6 | 6/6 |
| Compact | 9,153 | 386 | 26,720 | 585 | 27,691 | 20 | 3 | 6/6 | 6/6 |
| Marked | 9,472 | 441 | 27,787 | 601 | 28,829 | 21 | 5 | 6/6 | 5/6 |

| Task | Full | Compact | Marked |
| --- | ---: | ---: | ---: |
| Scalar visitor | 6,247 | 4,437 | 4,557 |
| Time provider | 4,741 | 4,156 | 4,299 |
| UTC ticks | 6,339 | 3,413 | 4,863 |
| Annual month limit | 5,709 | 5,250 | 4,055 |
| Day count | 5,597 | 6,224 | 6,773 |
| Hour 24 | 4,756 | 4,211 | 4,282 |

Compact saved **17.07%** against full including follow-ups. No agent
requested the full recovery action. Adding the candidate cost **4.11%
more** than compact. Only the month-limit task got cheaper. On Serilog
the marked answer described the ScalarValue test and dispatch to the
JSON override correctly. The blind judge required the name VisitScalarValue
and rejected the explanation. Keep the recorded grade. This omission
differs in severity from citing a false line or the wrong overload. Even
accepting the answer would leave the extra cost and call.

## Orientation against the default

[Mixed flows](lookup66.py) combine all six cycle 63 tasks and the three
additional cycle 64 lookups. Compare the default object format with
packed rows and optional qualified names on same-file collisions as one
candidate. [Cycle 65](TRIAL65.md#qualified-orientation-on-new-projects)
isolated the contribution from qualified names on other tasks.

| Arm | First replies | Requests | All replies | Answers | Visible total | Calls | Both targets first | Extra selections | Correct |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Default | 8,298 | 531 | 28,230 | 624 | 29,385 | 21 | 8/9 | 5 | 9/9 |
| Qualified | 7,062 | 472 | 24,820 | 621 | 25,913 | 20 | 9/9 | 3 | 9/9 |

Visible tokens fell **11.82%** and decreased on all nine tasks. The
AsciiString task avoided a second inspect and accounted for 2,433 of
3,472 saved tokens. Excluding it leaves **4.38%** savings. With the
[inline candidate](TRIAL65.md#packing-inside-the-search-budget), five
passes of 20 repetitions per question increased median paired core CPU
by **4.41%**. All 900 decoded results matched the originals. The index
lookup used for qualification in the gateway was outside the timed code.
Test additional ambiguous and ordinary workloads before changing orient.

## Reproduce

Use the [Codex protocol](CODEX_AB.md) with tiktoken 0.14.0, separate
fresh indexes and the [behavior key](TRIAL66_KEY.md). Run the trial62
through trial66 and orient62 tests first. Keep generated data under .ai.

For orientation use the [cycle 63](TRIAL63.md) and [cycle 64](TRIAL64.md)
roots. The solver gateway loaded src from the baseline revision.
Use the same display and commands as cycle 65 lookups for sessions a/b.
For the three-way trial use the integrated source, sessions a/b/c and
the cycle 64 rotation with full, compact and marked. Allow one show and
up to six follow-ups including full recovery before one answer.

For the Roslyn run use the release archives from FluentValidation/FluentValidation
(tag 11.11.0), nodatime/nodatime (3.2.2) and serilog/serilog (v4.2.0).
Use the archive root as the working directory. Normalize Era.cs from
Windows-1252 to UTF-8. Add ImplicitUsings.cs under src/Serilog with the
SDK global imports for System, IO, Linq, Collections.Generic, Net.Http,
Threading and Threading.Tasks. Run the SDK 11 audit with Source set to
src/FluentValidation, src/NodaTime or src/Serilog and empty References
and Defines. This tests that compilation configuration only. All three
compiled without errors. Keep the resulting sites files. Set
SYNAPSE_NO_IGNORE_BOOTSTRAP=1. Use root directory names from TASKS in
a JSON map to absolute paths. Example commands follow.

```sh
python -m research.benchmarks.lookup66 .ai/lookups prepare .ai/roots.json
python -m research.navigation.holdout66 "$root" "$sites" > ".ai/$name.fixtures"
python -m research.benchmarks.trial66 .ai/path prepare .ai/holdroots .ai/*.fixtures
```

Five isolated GPT-6.2 Sol High solvers alternated arms by task. Two
separate GPT-6.1 Terra xhigh judges scored shuffled explanations before
joining arm labels. Check locations independently against the requested
expressions or ordered compiler witnesses. All 105 evidence calls replayed
exactly with zero request errors. Visible tokens count canonical actions,
gateway replies with question wrappers and submitted answers. They exclude
instructions, preceding path queries, shell framing, private reasoning and
judging. Total billed input was unavailable. The prepared tasks cannot
estimate the frequency of these workflows in normal use.
