# Cycle 59 · A readable site can still suggest the wrong path

**Keep weak leads offline.** The [cycle 57 excerpt](CONTEXT57.md) preserves
`not-found` and labels the site unverified. It was readable for all 550
single-declaration proposals, including all ten unsupported proposals. It
was also readable for all 79 such proposals on alternative destinations.
Showing a particular line can imply relevance even when the response makes
no claim about the target. This replay measures that exposure. Whether
agents infer an incorrect binding still requires a blind comparison.

## Challenge the first proposal

[Replay](controls59.py) the 6,849 [cycle 56 path misses](MISSES56.md).
For each of 1,445 distinct project starts, try every mapped destination
in that project's frozen question set. Exclude the start's file, destinations
reachable within three compiler hops and destinations reachable at **any**
depth in the eligible indexed graph. This leaves 315,044 distinct controls.
Longer compiler routes and missing compiler labels remain possible.

Each row adds one filter to the previous one. Apply them to the first
[original proposal](leads56.py) without searching for another match.
Compiler data supplies tasks, endpoint mapping, exclusions and scoring.
Only the index supplies the lead and filters.

| Cumulative filter | Misses with lead | Supported route | Control hits | Distinct control sites |
| --- | ---: | ---: | ---: | ---: |
| Broad name match | 2,346 | 1,658 | 4,720 | 2,246 |
| One indexed declaration | 550 | 540 | 79 | 19 |
| Indexed call from candidate to destination | 342 | 342 | 24 | 9 |
| Weak site has invocation usage | 271 | 271 | 14 | 4 |
| Caller and candidate share a file | 54 | 54 | 0 | 0 |

A site counts once per project, caller, candidate and physical position.
Check the weak step separately against the compiler caller, target and
line. Its support agreed with whole-route support on every proposal.
Unsupported includes unmapped declarations and missing labels. The
controls were selected for a stress test, so their frequency does not
estimate real-world error rates.

A single indexed declaration differs from the stored `unique-name`
resolution. Of the 550 proposals, 438 were unresolved C# invocations
(436 supported) and 112 were neutral Rust or Go references marked
`unique-name` (104 supported). Preserve that distinction.

## Counterexamples

All ten unsupported proposals guessed the last hop. Requiring an indexed
call after the guess removes them from the original sample. Yet in Scriban
the call to `CheckErrors` at `src/Scriban/Template.cs:235` leads to
`string.Join` at line 293. The selector suggests `ArrayFunctions.Join`
in `src/Scriban/Functions/ArrayFunctions.cs:464`, which has a further
indexed call at line 481. The receiver contradicts the proposed binding
despite evidence on both sides.

The same-file filter survived only 17 distinct sites across 46 Dapper
and eight Scriban questions. A [two-file test](test_controls59.py)
defeats it. In one file `A.Start` uses `string.Join` and `B.Join` calls
`C.End` in the other file. The index supplies an exact suffix and one
local declaration named `Join`. The guess passes every filter. Running
the fixture locally on .NET 10 with inputs `x` and `y` printed `x-y`.
The unrelated method returns `unrelated`.

For a blind test, show only the verified source line with its file, byte
column and unverified status. Keep candidate and route fields out of the
agent response. Include unrelated destinations and measure incorrect
claims alongside follow-up calls.

## Reproduce

Use the [frozen inputs and diagnostics](MISSES56.md#reproduce) for every
project, with the original source bytes. Replace the diagnostic analysis
command with

```sh
PYTHONHASHSEED=0 python -m research.navigation.controls59 csharp "$root" "$sites" .ai/trace
```

Use `rust` and `go` for the other projects. Sum `misses` and `controls`
on the per-start records. Remaining records are proposals. Group each by
every entry in `policies` and split by `control`. Compare `site_supported`
and `supported` and count non-null `excerpt` fields. The full diagnostic
record includes compiler labels and candidate details for scoring. Only
`excerpt` is the proposed one-line payload.
