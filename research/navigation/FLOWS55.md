# Cycle 55 · Call paths through nested classes and range variables

The [same 13,033 questions](FLOWS54.md) gained **551 verified
paths**. Each new success replaced a miss. All 4,222 prior successes
survived. The twelve unverified C# paths still receive no credit.

| Input | Questions | Verified paths | Calls | Reply tokens |
| --- | ---: | ---: | ---: | ---: |
| Go | 1,164 | 1,093 → 1,105 | 2,401 → 2,389 | 1,061,834 → 1,044,913 |
| C# | 9,423 | 3,110 → 3,649 | 25,456 → 24,917 | 21,256,657 → 20,143,408 |
| Rust | 2,446 | 19 → 19 | 7,660 → 7,660 | 6,815,460 → 6,815,514 |
| Total | 13,033 | 4,222 → 4,773 | 35,517 → 34,966 | 29,133,951 → 28,003,835 |

Verified coverage rose from 32.4% to 36.6%. The client used 551 fewer
calls (−1.55%) and 1,130,116 fewer response tokens (−3.88%,
`o200k_base`). Questions have known endpoints, C# supplies 72% of
the sample and the client gets help recognizing the correct handles.
These results exclude prompts, synthesis and manual reading.

## Where the savings came from

- **[C#](../engine/CS55.md).** Dapper rose from 757 to 1,214 of 2,314.
  Exactly 98 new routes passed through each of the two predicted
  `GetCacheInfo` sites. Ten more resolved calls helped the combined
  change exceed the two-site estimate. Scriban rose from 2,341 to
  2,423 of 7,061. The resolver covered five `LogError` sites, including
  43 new paths through `Parser.Statements.cs:621`. MediatR retained
  12/37 and FastMember 0/11.
- **[Go](../engine/GO55.md).** Cobra rose from 278 to 290 of 312.
  Chi stayed at 152/189 and pflag at 663/663.
- **[Rust](../engine/RUST55.md).** The two new memchr sites did not
  unlock an additional endpoint pair. The token total rose by 54.

## Reproduce

Follow the [frozen protocol](FLOWS53.md#reproduce) with `--all`.
Join by project and ordered endpoint pair. Count all replies, including
failed attempts. For Scriban, split alternating questions between two
processes and interleave results. Compare `ce0f0c0` with the cycle 55
language changes. The initial replays ran alongside integration.
We checked the final build (`2e99429`) against each language branch on
all 16 roots with questions. File inputs, symbol and relation digests,
map and FTS probes matched. We also replayed all 539 newly verified
C# pairs on the final resolver and checked every hop against Roslyn.

## After RC3

[Single missing hops](gaps53.py) identify candidates for controlled
experiments. Dapper's `SqlMapper.Async.cs:501` passes a `ref` argument
to `ReadRow<T>` (77 pairs). Chi's `mux.go:444` calls a method on
the result of a variadic function (16). Rust hashbrown needs generic
field and method evidence at `src/map.rs:1886,4256` (four each).
These counts can overlap and do not predict bounded search success.
