# Cycle 54 · Paths through overloads, imported structs and type assertions

The same [13,033 ordered questions](FLOWS53.md) gained **161 verified
paths**. Each new success was previously a miss. All 4,061 earlier
successes survived. Every returned chain needs a known caller, target,
file and line for every edge. The twelve unverified answers from
[cycle 53](FLOWS53.md#c) still receive no credit.

| Input | Questions | Verified paths | Calls | Reply tokens |
| --- | ---: | ---: | ---: | ---: |
| Go | 1,164 | 1,091 → 1,093 | 2,403 → 2,401 | 1,063,750 → 1,061,834 |
| C# | 9,423 | 2,958 → 3,110 | 25,608 → 25,456 | 21,605,671 → 21,256,657 |
| Rust | 2,446 | 12 → 19 | 7,692 → 7,660 | 6,820,802 → 6,815,460 |
| Total | 13,033 | 4,061 → 4,222 | 35,703 → 35,517 | 29,490,223 → 29,133,951 |

The client used 186 fewer calls (−0.52%) and 356,272 fewer response
tokens (−1.21%, `o200k_base`). The totals weight each question equally.
C# accounts for most questions. Known endpoint names and an oracle
for handle recognition make the task easier than independent discovery.
No model prompts, manual reads or answer synthesis are included.

## Results by project

- **[C#](../engine/CS54.md).** Dapper rose from 663 to 757 of 2,314,
  exactly matching the previous estimate. All 94 new paths passed
  through `CreateParamInfoGenerator` at `SqlMapper.cs:1912`. Scriban
  went from 2,284 to 2,341 of 7,061. Of the 57 new answers, 56
  passed through `AddTrivias` at `Parser.cs:246`. The previous
  simulation counted 54 at a three-edge cutoff. The actual client
  permits up to five edges and uses the combined rules.
  MediatR rose from 11 to 12 of 37. Requiring a direct caller
  prevented a shorter, unverifiable lambda route from displacing
  the verified answer. FastMember stayed at zero of eleven.
- **[Rust](../engine/RUST54.md).** Memchr improved from 7 to 14 of
  545. Base64 retained four paths and matchit one. The other nine
  crates gained no paths. The 1,206 hashbrown tasks still have no
  verified answer. Further work needs sound receiver evidence.
- **[Go](../engine/GO54.md).** Chi reached 152/189 and Cobra 278/312.
  Each gained one answer. Pflag retained all 663. Twenty-four new
  trusted sites translate to two additional endpoint pairs.

## Next candidates

Use the [gap counter](gaps53.py) on the updated compiler joins.
Dapper's `ReadRowAsyncImpl` and `ReadRow` in the two GridReader files
call `GetCacheInfo` at lines 205 and 216. Adding these two pairs to
a temporary graph connects **196** additional questions in at most
three steps. Investigate lexical lookup from nested types into an
enclosing partial static class. Require controls for shadowing, inherited
names, accessibility and invalidation when a nearer declaration appears.

In Scriban, `LogError` at `Parser.Statements.cs:621` and
`Parser.Expressions.cs:1095` scores 43 and 40 possible repairs
separately. Together they connect only 49 extra pairs. To reproduce,
build adjacency from invocation `call-hit` records. Count eligible
pairs reachable in one to three steps before and after inserting both
compiler edges. No speculative edge enters the index.

## Reproduce

Follow the [cycle 53 instructions](FLOWS53.md#reproduce) with
`--all`, reusing the frozen compiler inputs from cycle 53 (`60550da`).
Use writer 42 for the new arm. Join by project and ordered endpoint pair.
Count verified outcomes, all calls and all response tokens, including
unsuccessful questions. To attribute the gains, inspect the hop files
and lines on the newly verified questions. For Scriban, run alternate
ordered questions in two isolated processes and interleave results.
The last caller guard changed only MediatR's joined calls. We replayed
the other three C# projects after that guard and checked that Scriban's
normalized files, symbols and relations matched the previously replayed
writer 42 index. All 57 new Scriban paths were also individually
replayed on the final resolver.
