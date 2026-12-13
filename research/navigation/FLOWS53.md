# Cycle 53 · Which graph changes help a client reach its destination?

The [cycle 52 client](FLOWS52.md#protocol) now runs on compiler-derived
questions in Go, C# and Rust. Freeze the same compiler inputs on both
arms. Select every cross-file pair at shortest distance two or three,
then check each returned path against the compiler. Compare cycle 52
(`5f50f92`) with writer 41. The client can retry orientation, inspect a
path and inspect both endpoints when the path query fails.

## Results

| Input | Questions | Verified paths | Calls | Reply tokens |
| --- | ---: | ---: | ---: | ---: |
| Go | 1,164 | 979 → 1,091 | 2,515 → 2,403 | 1,189,618 → 1,063,750 |
| C# | 9,423 | 2,948 → 2,958 | 25,618 → 25,608 | 21,622,947 → 21,605,671 |
| Rust | 2,446 | 12 → 12 | 7,694 → 7,692 | 6,813,134 → 6,820,802 |

Each row compares the two revisions on identical ordered questions.
Token counts use `o200k_base` on response strings alone. Two
endpoint names and an oracle for recognizing their handles are given
to the client. A missing declaration can cost zero calls, while a
missing handle can cost three. A path with an unverified hop earns
no credit. Costs therefore need to be read alongside outcome counts.
There is no model reasoning, manual file reading or prompt cost in
these totals. The workloads have very different project weights.

### Go

[Field resolution](../engine/GO53.md) added **112 paths** in Chi.
The bounded client now verifies 151/189 there. All 979 previous
paths survived, including 277/312 on Cobra and 663/663 on pflag.
Chi used 416 calls and 216,330 reply tokens, down from 528 and
342,190. Across the three inputs, calls fell 4.5% and reply tokens
fell 10.6%. The previous single-edge simulation predicted 101
reachable pairs for `mx.tree.InsertRoute` alone. This run measures
the entire field rule.

### Rust

[Named calls](../engine/RUST53.md) added 32 local sites. The same
four base64, seven memchr and one matchit questions succeeded on
both revisions. Seven questions lacked an endpoint or a visible
handle. Another 2,427 returned no path. Hashbrown alone contributed
1,206 questions. Three crates had no eligible pairs. The gains in
local call coverage have yet to translate into new cross-file paths
in this replay.

### C#

All ten gains came from [Scriban](../engine/CS53.md), which rose
from 2,274 to 2,284 of 7,061. The replay has twelve unverified
responses. Keep these out of the verified total. A different evidence
contract would be needed to evaluate them.

- Six Scriban paths use an `ObjectToString` call inside a lambda at
  `Functions/IncludeJoinFunction.cs:45` or `ScribanAsync.generated.cs:713`.
  The compiler export has no caller on those lines. Calls with a known
  owner occur later in each method.
- Five Scriban paths use construction on the way to `ScriptObject.cs:257`.
  The first hops are at `ScribanAsync.generated.cs:134,208`,
  `Template.cs:158,215` and `TemplateContext.Helpers.cs:270`. This
  benchmark checks invocation edges only.

In Dapper the path from `DynamicParameters.AddParameters` through
`SqlMapper.PackListParameters` to `GetStringBuilder` is unverified.
The second site at `SqlMapper.cs:2320` is inside a lambda. The Roslyn
manifest matches the target and supplies no caller there. A client
that only checked the target would have credited this path.

## Choosing the next experiment

The [gap counter](gaps53.py) considers routes of up to three edges
through compiler calls. Exclude pairs already connected by trusted
compiler matches within that distance. For each remaining question
count each single missing edge once, even if several routes use it.
Different repairs may help the same question. The figures below
measure potential reachability before orientation, search and budget
limits. They cannot be added.

| Project | Missing call | Potential pairs |
| --- | --- | ---: |
| Dapper | `SqlMapper.cs:1912`, `GetCacheInfo` → `CreateParamInfoGenerator` | 94 |
| Scriban | `Parser.cs:246`, `element.AddTrivias` | 54 |
| memchr | `src/arch/generic/memchr.rs:1135`, `found.distance` | 15 |

Dapper's target is ambiguous. The static overloads at lines 2580
and 2589 take three and four arguments. Roslyn selects the latter.
Before trusting a candidate, test whether every alternative can be
ruled out structurally, including optional and named arguments, params
arrays, generic signatures and edits across partial declarations.
For Rust, start with explicit imported constructors and typed field
receivers. The memchr example involves trait resolution.

## Reproduce

Follow the [Go instructions](FLOWS52.md#protocol) with `--all`.
Generate one `--sites` JSONL per input using the existing
[Roslyn](../engine/ROSLYN49.md#reproduce) and
[rustc](../engine/RUST50.md#reproduce) environments. Use identical
source bytes and compiler configuration for both arms. Set `source`
to the arm's package source directory. Use the current research code
for both. C# also accepts the raw Roslyn JSONL for replay.

```sh
PYTHONHASHSEED=0 PYTHONPATH="$source:$PWD" \
  uv run --offline --frozen --extra dev --extra events --with tiktoken==0.14.0 \
  python -m research.navigation.flows53 "$language" "$root" "$sites" --all
python -m research.navigation.gaps53 "$language" "$root" "$sites"
```

[Replay](flows53.py) takes `rust` or `csharp` and defaults to 32
questions per project. It reads only compiler declarations and sites
for task selection. Roslyn uses exact physical starts, names and
kinds for invocations. Constructors can own a call, but object creation
sites do not supply edges. Rust checks end offsets, names and kinds
before accepting an exact start or a [validated prefix](../engine/rust50.py).
All languages check the file and line of each hop. The gap counter
also accepts `go` and needs joined `--sites` from the revision under test.
