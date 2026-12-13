# Cycle 57 · Which missing calls would answer the most questions?

Start with **cross-file C# calls inside partial types**. An offline rule
picked six calls in Dapper. Roslyn confirmed all six. They recovered
99 verified answers in a replay of all 2,314 Dapper questions. The
largest remaining opportunity is overload resolution in Scriban.

## Count the questions once

Take the 3,198 [cycle 56](MISSES56.md) failed path requests with exactly
one missing edge on some compiler route of at most three hops. Enumerate
all such routes against the rebuilt RC3 index. Each present hop needs a
matching caller, target and compiler line among the exact or scoped calls.
Group the absent hops by physical caller and target. Every endpoint of
the resulting 884 pairs mapped to an indexed declaration.

| Language | Questions | Missing pairs | Distinct targets | Pair/line witnesses | Question/pair links | Questions with alternatives |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| C# | 2,785 | 646 | 203 | 870 | 3,157 | 202 |
| Rust | 358 | 218 | 104 | 236 | 370 | 12 |
| Go | 55 | 20 | 17 | 31 | 61 | 5 |
| Total | 3,198 | 884 | 324 | 1,137 | 3,588 | 219 |

Different call lines can witness the same edge. Repeated calls on one
line count once for that pair. Different routes through one missing edge
earn it one vote per question. For 2,979 questions only one repair would
work. The other 219 have 2–23 alternatives each. Adding edge counts
would overstate the opportunity by 390 questions. In chi, for example,
the four questions helped by `Profiler → Mux.Get` are already among the
five helped by `Profiler → Mux.Handle`.

## Where to investigate

These are **ceilings** before bounded search. Group by physical target
and union question IDs across callers. The example line is a compiler
witness in the caller, even when Synapse stores only a neutral reference.

| Project | Compiler target | Example call | Missing pairs | Distinct questions |
| --- | --- | --- | ---: | ---: |
| Scriban | `ScriptPrinter.Write(ScriptNode?)` | `ScriptNestedExpression.cs:97` | 46 | 453 |
| Scriban | `TemplateContext.ToObject` (three arguments) | `DynamicCustomFunction.cs:257` | 14 | 204 |
| Dapper | `SqlMapper.QueryAsync` at line 422 | `SqlMapper.Async.cs:299` | 6 | 96 |
| Scriban | `ScriptFunctionCall.Call` at line 172 | `ScriptFunctionCall.cs:136` | 6 | 88 |
| Dapper | `SqlMapper.ReadRow` | `SqlMapper.Async.cs:501` | 1 | 77 |
| bytes | `BufMut::put_slice` | `bytes_mut.rs:1498` | 33 | 33 |
| hashbrown | `RawTable::insert` | `map.rs:4792` | 5 | 20 |
| memchr | `Pointer::distance` | `arch/generic/memchr.rs:1135` | 1 | 15 |
| chi | `Middlewares.Handler` | `mux.go:444` | 1 | 16 |
| Cobra | `Command.execute` | `command.go:1148` | 1 | 7 |

- **C#** — after partial types, try typed receivers and explicit argument
  counts for `context.ToObject`. Its generic sibling takes two arguments.
  The two largest Scriban clusters are disjoint (657 questions). The
  bigger one is harder. `Write` also accepts a string or a script string
  slice, so arity alone cannot select the node overload.
- **Rust** — test typed field chains such as `self.table.table.insert` in
  hashbrown. Keep trait dispatch separate. The 33 calls to `put_slice`
  average just one question each, while a single `found.distance`
  accounts for 15 in memchr.
- **Go** — first test a proven package function's explicit result type.
  In chi, `Chain` returns `Middlewares` (`chain.go:6`). The index already
  resolves `Chain` at line 444 but leaves the subsequent `Handler`
  ambiguous. Require a single result and reject shadowed functions.

## C# replay

Scan weak indexed invocations in methods across all four projects.
Keep a method if its qualified owner and called name identify exactly
one indexed method and it lives in another file. Skip names immediately
preceded on that line by a dot or colon after trimming whitespace.
Selection reads only the index and source. Compare caller and target
file/byte offsets plus invocation line and byte column against raw Roslyn
sites. All six proposals were in Dapper.

- `SqlMapper.Async.cs` lines 460 and 1039 call `GetValue`. Line 501 calls
  `ReadRow`, which alone accounts for 77 potential answers. The nested
  `GridReader.ReadRow` belongs to a different owner.
- `SqlMapper.GridReader.Async.cs` lines 215, 235 and 273 call `ConvertTo`.

Mark only these six relations scoped in a disposable index. Reuse the
[original replay](flows52.py) with its forced rebuild bypassed, including
orientation, retry, bounded path search and compiler verification.
Exactly 99 disconnected one-gap requests became verified successes.
No other status changed. The fixed client spent 224,038 fewer reply
tokens across Dapper. This measures the replay policy only.

**Keep the rule offline.** The line check can miss multiline receivers
and local shadows. Qualified text cannot prove partial type identity
across assemblies or conditional builds. Six calls in one project are
too few for a precision estimate. Next test unrelated same-name owners,
shadowing, partial declarations and edits that add an overload, then
replay independent projects with compiler labels.

## Reproduce

Use the [cycle 56](MISSES56.md#reproduce) compiler inputs and JSONL output
of `misses56` for each language. Use the **raw** Roslyn file per project
for C#. With cached grammars and dependencies, repeat for each root.

```sh
mkdir -p .ai/data
SYNAPSE_DATA_DIR="$PWD/.ai/data" PYTHONHASHSEED=0 \
  uv run --offline --frozen --extra dev --extra events --with tiktoken==0.14.0 \
  python -m research.navigation.gaps57 "$language" "$root" "$sites" "$trace" >> .ai/gaps57.jsonl
```

[The audit](gaps57.py) checks task order against the compiler graph and
requires every selected question to have at least one repair. Each output
row covers one root. For a target, union `edges[].hits` across matching
edges within that row. IDs are zero-based positions among that root's
one-gap questions in trace order. Count `lines` for witnesses and the sum
of individual hit-list lengths for links. Only projects with proposed
changes get a second navigation replay.
