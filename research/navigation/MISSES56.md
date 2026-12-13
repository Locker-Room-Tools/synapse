# Cycle 56 · Why a navigation question fails

[RC3](https://github.com/Locker-Room-Tools/synapse/releases/tag/v0.8.0rc3)
reproduced the [cycle 55](FLOWS55.md) project, ordered endpoints, status,
call count and reply tokens on all 13,033 questions. The added diagnostics
split the cost of each reply and preserve the original failed path payload.
Totals are 34,966 calls and 28,003,835 reply tokens (`o200k_base`).

## First failed stage

| Outcome | Questions | Calls | Tokens |
| --- | ---: | ---: | ---: |
| Compiler-verified path | 4,773 | 9,690 | 4,100,936 |
| No matching indexed declaration for an endpoint | 19 | 0 | 0 |
| Orientation omitted a needed handle even after retry | 1,380 | 2,956 | 3,008,203 |
| No directed route in the eligible indexed graph | 6,845 | 22,283 | 20,867,605 |
| Shortest indexed route exceeds five hops | 4 | 12 | 11,327 |
| Route within five hops lost to bounded search | 0 | 0 | 0 |
| Returned path failed compiler verification | 12 | 25 | 15,764 |

**All 8,260 unsuccessful questions are accounted for.** Run an uncapped
directed breadth-first search over the entire frozen index, retaining
reference sites with exact or scoped resolution, a call usage and a line
inside the caller in the same file. Include symbols even if the compiler
cannot map them. A route in this graph can still fail compiler validation.
380 failed requests reported search limits. None had an eligible route
within five hops. Increasing the node or fanout budgets alone cannot
recover these answers.

For each of the 6,849 path misses, minimize missing edges over *all*
compiler routes of up to three hops. An edge needs matching physical
caller, target and at least one call line in common. A missing endpoint
or line also breaks that edge. Exactly one edge is missing for 3,198
questions, two for 2,741 and three for 910. Prioritize individual sites
that unlock many routes, then replay through the bounded client.

Every orientation failure hid the **start** handle. The missing symbol
had 14–151 declarations sharing its name in its file, including itself.
For diagnosis only, inject both expected handles and run the real path
query. Just 39/1,380 yielded a verified route, all in Scriban. More
precise selection could still help agents read those declarations.

## Where the tokens went

The 6,849 unsuccessful path calls cost 548,615 tokens. The fixed client
then spent **14,108,864 tokens (50.38% of the entire replay)** reading
both endpoints through ordinary inspection. These replies contain useful
evidence that the mechanical scorer cannot interpret. Removing the retry
would lower the bill by construction. Test whether a targeted hint can
replace it in a real task before claiming savings.

## Name-only leads

[The offline prototype](leads56.py) keeps `status=not-found` and marks
the result non-exhaustive. It examines up to six direct callees of the
start and six direct callers of the end. Consider up to 128 weak sites
per candidate caller. Select the first matching name with one indexed
call on at least one side. Show the site's file, line, byte column,
candidate, stored confidence and resolution. A neutral reference remains
neutral. The compiler participates only in evaluation. Preloading the
whole graph is an offline convenience and cannot establish handler cost.

Check every hop, including the guess, with the original physical endpoint
and line verifier. The stricter policy keeps a lead only if its spelling
occurs on a single indexed declaration. Both policies use the same initial
selection. Counts weight questions, so a site can contribute repeatedly.

| Policy | Proposed | Supported | Unsupported | Extra tokens for standalone hints |
| --- | ---: | ---: | ---: | ---: |
| First matching name | 2,346 | 1,658 | 688 | 366,010 |
| Single indexed declaration | 550 | 540 | 10 | 86,102 |

The stricter set contains 318 distinct caller, candidate and physical-site
combinations. C# accounts for 436/438 supported suggestions, Rust 88/94
and Go 16/18. These are selected positive tasks known to have compiler
paths. On 2,193 same-name destination controls the broad policy still
suggested 389 leads. The strict policy suggested none. On 6,841 random
destination controls it suggested four, versus 122 for the broad policy.
Controls keep the start and choose another file's endpoint outside all
known compiler paths up to three hops. They cannot exclude longer paths
or incomplete compiler data.

**Keep this offline.** The ten unsupported suggestions and four random
control hits rule out promoting a name match into a trusted edge. The
strict hints would cost 86,102 additional tokens if agents always used
the usual fallback. If all 550 replaced it, the arithmetic ceiling would
be 1,033,226 fewer tokens (3.69%). Neither scenario measures agent behavior.
Next test a small source excerpt at the weak site without suggesting the
candidate as a destination. Score task accuracy, false claims and total
follow-up cost blind.

## Reproduce

Use the [frozen cycle 53 inputs](FLOWS53.md#reproduce) and the original
compiler files, with `tiktoken==0.14.0` and `PYTHONHASHSEED=0`. Keep raw
outputs in an ignored directory. For example, on one C# root use

```sh
python -m research.navigation.flows53 csharp "$root" "$sites" --all --diagnostics > .ai/trace
python -m research.navigation.misses56 csharp "$root" "$sites" .ai/trace > .ai/results
```

Repeat with `rust` and its compiler sites. For Go, run
`python -m research.navigation.flows52 "$roots" "$sites_dir" --all --diagnostics`
and supply the resulting trace to `misses56 go` once per project using
the associated `.sites` file. Whole-project traces are required. If
sharded, restore the original task order before scoring. The audit checks
the writer contract, task order and per-reply token sums. Use unchanged
source archives for both passes. The writer number does not certify
identical source bytes.
