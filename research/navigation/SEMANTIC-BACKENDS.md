# Types at the use site and the cost of language support

Independent study, 2026-12-14. Production baseline v0.8.0 (`99a123c`).
The research checkout at `235d87a` has the same production sources.

**Keep the structural index and choose the backend per capability.**
The [native backend follow-up](NATIVE-BACKENDS.md) tested a direct Rust
SCIP export on twenty crates and Roslyn on a two-file compilation.
For a selected use, compare the native API or a local language server
against the cheaper option of following an existing factory handle to
its return declaration.

The current tools can locate a method with help from a type that the agent
never sees as a type. They can also show the source of a call whose target
remains ambiguous. In a replay of Synapse itself, **11 of 20** selected
project methods had an exact link in SQLite. **Eight** of those links
reached a default inspection. The nine other sites all followed factories.
At seven, an existing trusted factory link led to an explicit return annotation.

## What reaches an agent

Consider two classes with a method called `ping` and this Python factory.

```python
def make() -> Alpha:
    return Alpha()
```

| Expression | Stored method resolution | Evidence in a default inspection |
| --- | --- | --- |
| `x = Alpha()` then `x.ping()` | exact | Method handle and declaration line. The constructor is visible in source. |
| `make().ping()` | exact | Method handle and declaration line. The factory has its own handle. |
| `x = make()` then `x.ping()` | ambiguous | A scoped link to `make` and a null handle for `x.ping`. |
| `x = identity(make())` then `x.ping()` | ambiguous | The source shows both calls. The agent still has to work out the type. |

All four results had complete payloads and zero omitted relations.
In the third case the actual two site rows were `[0,23,"scoped","medium","invocation"]`
and `[0,24,"ambiguous","low","invocation"]`. The latter proves call syntax.
The null endpoint leaves the identity open.

1. [Parsing](../../src/synapse/core/indexing/parser.py#L1764) supplies
   lexical bindings, type names, receiver calls and return annotations.
   [Resolution](../../src/synapse/core/indexing/resolution.py#L234) can use
   an annotation on a direct factory call. A bound local takes a different
   path. C# has a [specialized method check](../../src/synapse/core/indexing/resolution.py#L862).
2. The [persisted reference](../../src/synapse/core/indexing/parser.py#L1891)
   records the target, spelling, usage, confidence, location and resolution.
   It has no field for the static type of an arbitrary expression. The
   [signature extractor](../../src/synapse/core/indexing/parser.py#L369)
   generally takes a first line. Multiline returns may require source.
3. [Inspection](../../src/synapse/core/navigation/inspection.py#L651)
   projects bounded evidence. [Group limits](../../src/synapse/core/navigation/inspection.py#L487),
   the per-group site cap and the serialized budget can hide an existing
   link. A [line window](../../docs/tools.md#opening-a-known-line) gives
   source. In the baseline, `column` selects a Python snippet and requires
   that mode. There is no expression-type request on the default surface.

## Replay on the product

Copied all 101 tracked Python files under `src/synapse` from the baseline
to an isolated source root, preserving the `synapse/` package. Synapse
indexed 2,900 symbols. Pyright 1.1.414 used Python 3.14 and the development
environment. The comparison is between two static tools. A protocol
declaration can differ from a runtime implementation.

**Selection before looking at answers.** For each function, including
nested functions, take assignments directly in its body of the form
`x = call(...)` with a single name target and exactly one AST store to
that name in the function subtree. Select the lexically first later
`x.member(...)` on a single ASCII receiver line, excluding intervening
nested functions, classes and lambdas. The callable on the right can
itself be a member. This sample favors simple local bindings. It includes
repeated factories and excludes many forms of inference.

For each of 166 sites, join the stored invocation by file, line, member
name and one-based UTF-8 byte column of the member. Use the actual stored
caller handle, which differs from the syntactic function name at nine
sites. Inspect one caller at a time with default settings, with
`focus="callees"`, and with `line`. Compare the target handle, resolution
and use line on the wire. Ask Pyright for hover and type definition at
the receiver and definition at the member. Classify destinations by path.

| Pyright method definition | Sites | Synapse exact | Unique-name hints | Ambiguous | Unresolved |
| --- | ---: | ---: | ---: | ---: | ---: |
| One inside the copied project | 20 | 11 | 5 | 4 | 0 |
| Only outside the project | 145 | 0 | 19 | 0 | 126 |
| No destination | 1 | 0 | 0 | 0 | 1 |

- All 11 exact and five hinted internal targets matched Pyright by file
  and declaration line. Each of the 20 internal type locations mapped to
  one indexed class, and each method mapped to one indexed declaration
  by file, line and name. The **11 exact** sites were direct constructions.
  Five involved the same `FileTable` class. These ratios describe this
  selection only.
- Of **24** unique-name hints, **19** pointed inside the project while
  Pyright led outside. Twelve were `exists` calls. For example,
  [`path.exists()`](../../src/synapse/core/config/settings.py#L264)
  received a hint to the [boolean field `ProjectConfig.exists`](../../src/synapse/core/config/settings.py#L209).
  The [fallback](../../src/synapse/core/indexing/resolution.py#L310)
  can choose a sole spelling. The [target-kind guard](../../src/synapse/core/indexing/parser.py#L1859)
  for unlabelled external members does not cover this Python invocation.
  The wire retained `unique-name`. [Traversal](../../src/synapse/core/navigation/traversal.py#L46)
  treats it as heuristic. This is a misleading lead if followed blindly.
- Default inspection exposed **8/11** exact sites and **4/5** internal
  hints. Callee focus raised these to **9/11** and **5/5**. The two
  [large-caller sites](../../src/synapse/core/indexing/references.py#L504)
  at lines 504 and 519 stayed hidden. The default reply reported 115
  outgoing omissions. Independently, the default source slice covered
  **121/166** use lines. The line window showed **166/166**.
- A return annotation or type definition can point to an abstraction.
  For [`backend.start()`](../../src/synapse/core/watch/supervisor.py#L288),
  Pyright found [`WatchBackend.start`](../../src/synapse/core/watch/backend.py#L42)
  on the protocol. Choosing a concrete backend requires separate evidence.

### Recheck the twenty project sites

Paths are relative to `src/synapse`. A visible ambiguous entry has a
null target. The last two columns report whether the site survived.

| File and line | Receiver type from Pyright | Member | Stored | Default | Callees |
| --- | --- | --- | --- | --- | --- |
| cli/main.py 249 | EnsureWorkspaceResult | to_payload | ambiguous | yes | yes |
| core/index/repo_map.py 574 | AreaResolver | resolve | ambiguous | yes | yes |
| core/indexing/crawler.py 67 | IgnoreMatcher | ignores_child | unique-name | yes | yes |
| core/indexing/references.py 504 | ReadProjections | indexed_files_by_path | exact | no | no |
| core/indexing/references.py 519 | ImportFacts | resolution_dependents | exact | no | no |
| core/navigation/inspection.py 710 | FileTable | paths | exact | yes | yes |
| core/navigation/inspection.py 818 | FileTable | paths | exact | yes | yes |
| core/navigation/inspection.py 883 | FileTable | index | exact | no | yes |
| core/navigation/orient.py 596 | FileTable | index | exact | yes | yes |
| core/navigation/orient.py 680 | FileTable | index | exact | yes | yes |
| core/navigation/preview.py 332 | FileTable | index | exact | yes | yes |
| core/watch/backend.py 89 | IgnoreMatcher | ignores_relative_path | unique-name | yes | yes |
| core/watch/daemon.py 228 | WatchLock | acquire | unique-name | no | yes |
| core/watch/reconcile.py 43 | SymbolIndex | read_session | exact | yes | yes |
| core/watch/reconcile.py 176 | SymbolIndex | list_indexed_files | exact | yes | yes |
| core/watch/supervisor.py 288 | WatchBackend | start | ambiguous | no | no |
| core/watch/supervisor.py 277 | WatchLock | acquire | exact | yes | yes |
| mcp/tools.py 127 | EffectiveConfig | layer | unique-name | yes | yes |
| mcp/tools.py 308 | SymbolIndex | get_symbol | ambiguous | yes | yes |
| mcp/tools.py 533 | EffectiveConfig | layer | unique-name | yes | yes |

### Cheaper control and context cost

Among the nine weaker project sites, seven default replies exposed an
exact or scoped link to the factory. Following that link showed a return
annotation matching the receiver type in all seven cases. Two other
factory links were heuristic. Some bindings repeated across the sample.

Starting **after the same caller inspection**, count independent
follow-ups with `o200k_base` on compact JSON replies. Seven default
factory inspections used **8,243 tokens**. Opening each factory at its
declaration line used **1,101** but showed only six returns.
[`ensure_workspace`](../../src/synapse/core/lifecycle.py#L435) started at 435
and the window ended at 439. A second window at 440 cost 189 more,
giving **1,290 tokens in eight calls** for the same seven annotations.
This control uses known handles, no cross-task caching and no model.

Separately, simulate adding one compact type fact to an already requested
use-line window. Use the Pyright class location joined to a Synapse handle.
Include the use coordinates, name, handle, file, declaration line and
provider. Across the twenty internal sites the replies grew from **3,929
to 4,960 tokens**, a median **51 extra** per reply (range 50–53).
The largest became 1,067 characters. All prior windows fit. This measures
a proposed payload, with no new MCP mode implemented. It excludes tool
schemas, instructions, prompts, retries and agent choices. A window with
an explicit type costs more than a plain window. An agent trial must show
whether it avoids enough subsequent work.

## Nine language profiles under a name collision

Each isolated workspace had one file, `Alpha.ping` returning 1,
`Beta.ping` returning 2, a factory returning Alpha and an identity
function. The two method names deliberately defeat name-only lookup.
Use `synapse_orient` for the containing functions and one
`synapse_inspect` per handle, then recheck the use line. Read the stored
site as a control. The MCP tool functions ran locally with normal
readiness and an isolated data directory. No transport time is included.

| Profile | Typed parameter | Local construction | Local factory result | Chained factory | Local identity of factory |
| --- | --- | --- | --- | --- | --- |
| Python | exact | exact | ambiguous | exact | ambiguous |
| C# | exact | exact | ambiguous | ambiguous | ambiguous |
| Go | scoped | scoped | neutral | neutral | neutral |
| TypeScript, TSX, JavaScript | ambiguous | ambiguous | ambiguous | ambiguous | ambiguous |
| Rust, Java, C++ | neutral | neutral | neutral | neutral | neutral |

Here **ambiguous** means invocation with no chosen method, and **neutral**
means an ambiguous reference without a call usage kind. All 45 stored
method sites survived projection. No default or line reply supplied a
dedicated expression-type field. A sixth control in each language
returned the factory local without calling a method. This also lacked
a type field. The source often sufficed to infer a direct construction.

Use native local type inference, including `var`, `auto`, `let` and
`:=`. Use a simple concrete return declaration for the factory except
in JS, which infers its return. JS uses JSDoc on the typed parameter
and identity. Go uses `makeAlpha` and value receivers. Rust uses a unit
struct with an inherent `&self` method. C# and Java use static helper
methods. These examples test specific constructs. They give no estimate
of production recall across languages.

### Existing semantic engines

Using LSP over local stdio, ask for `hover` and `typeDefinition` at
`x` and `definition` at `ping`. In the chained case query the factory
identifier and the member separately. Across seven profiles the servers
located the expected method by file and name position at **35/35**
positive sites. Hover named Alpha at all 35 local or parameter uses
per run, counting the no-method control in place of the chain.
The corresponding class locations matched. Results repeated across
three fresh processes per profile. [Roslyn](https://learn.microsoft.com/en-us/dotnet/csharp/roslyn-sdk/get-started/semantic-analysis)
through the [existing SDK project](compilers/Audit.csproj) and
[javac Trees](https://docs.oracle.com/en/java/javase/25/docs/api/jdk.compiler/com/sun/source/util/Trees.html)
separately recovered Alpha and its method at all five C# and five Java
sites through direct compiler APIs.

| Server and profile | Start to first useful hover, ms | Warm three requests, ms | Process tree RSS, MiB |
| --- | ---: | ---: | ---: |
| Pyright 1.1.414, Python | 349 | 0.30 | 140 |
| typescript-language-server 4.4.1, TypeScript 5.9.3 | 373 | 0.58 | 568 |
| Same, TSX | 356 | 0.58 | 569 |
| Same, JavaScript | 384 | 0.57 | 568 |
| gopls 0.20.0, Go 1.26.2 | 81 | 0.18 | 82 |
| rust-analyzer 1.92.0 | 343 | 0.14 | 146 |
| Apple clangd 21.0.0, C++20 | 30 | 0.24 | 29 |

Apple M4, macOS arm64, Python 3.14.4, Node 26.13.0, tree-sitter 0.27.0,
language pack 1.28.1 and C# grammar 0.24.0. The direct checks used
.NET SDK 11.0.100 and JBR 25.0.4.1. Median of three process starts
after a pilot, with warm filesystem caches. Start includes initialize,
open and retries every 50 ms until the factory local hover named Alpha.
For each process take the median of 16 sequential triples over four
already visited sites. The JS run medians ranged from 0.54 to 6.28 ms.
RSS sums the process and descendants after the queries. It can count
shared pages multiple times. Pyright reached 451 MiB in the product replay.
These small samples cannot predict a monorepo's peak cost.

The Go and Rust fixtures used an isolated module and crate, offline.
Rust build scripts, procedural macros and check on save were disabled.
Clangd used `compile_flags.txt` with C++20 and background indexing off.
TS used a local compiler, a strict project with JS checking and JSX
preservation. [Compile commands](https://clangd.llvm.org/design/compile-commands)
and [Rust project settings](https://rust-analyzer.github.io/book/configuration.html)
are part of the evidence context.

### Controls that affect the design

- **One definition can hide alternatives.** For a conditional Alpha or
  Beta local with the same method shape, Pyright returned both methods.
  The TS server reported both classes in hover and type definition but
  a single Alpha method from definition, also in JS and TSX. Synapse kept
  the site ambiguous. Exposing a jump as a definitive call would discard
  a possible destination.
- **A type location can mean different things.** On the factory name
  in `make().ping()`, Pyright's type definition went to the function,
  rust-analyzer returned no location and gopls went to the result type.
  Hover text is provider-specific. Keep the display text separate from
  a structured location. [LSP hover](https://raw.githubusercontent.com/microsoft/language-server-protocol/gh-pages/_specifications/lsp/3.17/language/hover.md),
  [type definition](https://raw.githubusercontent.com/microsoft/language-server-protocol/gh-pages/_specifications/lsp/3.17/language/typeDefinition.md),
  [definition](https://raw.githubusercontent.com/microsoft/language-server-protocol/gh-pages/_specifications/lsp/3.17/language/definition.md)
  and [gopls semantics](https://go.dev/gopls/features/navigation).
- **The caller hash alone is insufficient.** In two-file Python and TS
  examples, change only an unannotated imported factory from Alpha to
  Beta and back. With explicit document changes both servers followed
  both edits. The caller bytes stayed identical. With an emoji before
  `x.ping()`, Synapse-style one-based line and UTF-8 byte column (4,28)
  became (3,25) in zero-based UTF-16 for Python, and (2,63) became
  (1,60) in TS. [LSP position encodings](https://raw.githubusercontent.com/microsoft/language-server-protocol/gh-pages/_specifications/lsp/3.17/types/position.md).

### Batch indexing with SCIP

Ran [scip-typescript](https://github.com/sourcegraph/scip-typescript)
0.6.2 with TypeScript 6.0.3 on the TS fixture. The 4,279-byte index
had 51 occurrences and 23 symbol records. It linked the five positive
member sites to Alpha and recorded **both** methods at the union site.
The TS versions differ between this run and LSP, so this is an observation
about these outputs, without attributing the difference to the protocol.

A second input used a discriminated union.

```ts
class Alpha { kind = "a" as const; ping() { return 1 } }
class Beta { kind = "b" as const; ping() { return 2 } }
function example(flag: boolean) {
    const x = flag ? new Alpha() : new Beta()
    if (x.kind === "a") {
        const callback = x.ping
        return x.ping()
    }
    return x.ping()
}
```

- Synapse extracted two ambiguous invocations at lines 7 and 9 and
  correctly excluded line 6 from calls.
- SCIP linked lines 6 and 7 to Alpha and line 9 to Beta. All three member
  references had role and syntax kind zero. Local documentation gave
  `Alpha | Beta` with empty occurrence overrides. A symbol-level type
  would miss branch narrowing.
- LSP showed Alpha, Alpha and Beta at the three receiver uses. Both TS
  compilers accepted the fixture.

For a batch experiment, join occurrences to AST usage evidence on the
same source snapshot. Keep multiple targets. [SCIP indexers](https://github.com/scip-code/scip)
offer broad language coverage. The [schema](https://github.com/scip-code/scip/blob/main/scip.proto)
permits occurrence-specific documentation but each producer controls
what it emits.

## Maintenance and migration decision

There are **68 language profiles**, 67 query directories and eight
profiles that [advertise call syntax](../../src/synapse/core/languages/registry.py#L931)
(C, C#, Go, JavaScript, Python, Rust, TypeScript, TSX). Only Python and
C# set `reference_syntax`. Other profiles can still have declarations,
neutral references or specialized call processing. For example,
[Java](../../src/synapse/queries/java/references.scm) and
[C++](../../src/synapse/queries/cpp/references.scm) already match call
expressions with unlabelled captures. The first low-cost improvement
there is to test and label unambiguous syntactic **usage kinds**, while
retaining uncertainty about their targets.

Semantic work spreads across extraction, candidate selection, shadowing,
[dependency invalidation and reconciliation](../../src/synapse/core/indexing/references.py#L685),
watch parity and the [persistence contract](../../src/synapse/core/index/contract.py#L13).
Between v0.7.0 and v0.8.0, eight files under `core/indexing` gained
4,031 lines and lost 309. The files are `go_package`, `local_calls`,
`module_calls`, `parser`, `python_imports`, `references`, `resolution`
and `rust_modules`. The writer contract advanced from 15 to 43 across
the entire product. These are measures of change surface, including
optimizations and other work. They do not measure hours saved by LSP.

The earlier compiler-backed checks also show why one strategy for all
languages would be premature. On their own frozen inputs they matched
[1,217/1,308 Go calls](../engine/GO55.md),
[2,475/4,646 C# invocations](../engine/CS55.md) and
[319/2,502 Rust calls](../engine/RUST55.md). In the
[path replay](FLOWS55.md), Go verified 1,105/1,164 routes and Rust
19/2,446. These are historical workloads with distinct denominators.
A later [Rust receiver experiment](RECEIVERS58.md#evidence-and-counterexample)
found a blanket trait implementation that fooled a proposed structural
rule. Preserve tested high-yield rules. Give the next difficult binding
case to the language engine first.

| Question | Preferred mechanism | Cost that remains in Synapse |
| --- | --- | --- |
| Where is the declaration, source or existing call path? | Current AST, SQLite and bounded projection | Grammar queries, indexing, freshness, budgets |
| What does this expression mean at this use? | Explicit local LSP lookup on a known site | Process lifecycle, configuration, coordinate conversion and freshness |
| Which references across a project are missing? | Trial import of an already built SCIP snapshot | Provenance, matching ranges, multiple targets, staleness and rebuilds |
| Which overload or generic instantiation did a compiler choose? | Direct compiler API when a structured answer is necessary | Dedicated integration, toolchain and build configuration per ecosystem |

[Roslyn](https://learn.microsoft.com/en-us/dotnet/csharp/roslyn-sdk/get-started/semantic-analysis),
[TypeScript's checker](https://github.com/microsoft/TypeScript/wiki/Using-the-Compiler-API)
and [Go type information](https://pkg.go.dev/go/types#Info.TypeOf)
also make useful independent checks for targeted rules. Starting language
servers for every indexed workspace would add the resident processes in
the table before an agent asks a type question. A point lookup alone
cannot supply the materialized graph used by ranking, callers and paths.

### Smallest trial worth running next

1. Replay known-site questions against the original tools, factory
   declaration windows and an **explicit** type request on `synapse_inspect`.
   Start with TypeScript and Python, then add a held-out C++ project to
   check portability. Include short helpers, long callers, missing
   dependencies, aliases, overloads, unions, narrowing and protocol dispatch.
2. Keep the experiment in the core navigation path, with MCP delegating.
   Capture the selected handle, source version and position in a short
   read. Release SQLite before waiting on a server. Use a configured local
   server only on demand. Negotiate capabilities and position encoding,
   scope reuse to a project and configuration, bound idle life and wait
   time, and use the existing source window on timeout or unavailable data.
   Avoid implicit installs, remote lookups and project builds.
3. Recheck source and project generation after the response. Invalidate
   on dependency or configuration changes. Return a bounded, labelled
   display and verified local destination handles when available. Preserve
   multiple locations and explicit unknown, stale and external outcomes.
   Keep the evidence out of trusted call edges, ranking and stored relations
   during the trial. A single jump cannot establish dynamic dispatch.
4. Compare paired agent tasks on correct answers, unsupported claims,
   full input tokens, extra calls, fallback reads, latency and resident
   memory. Include requests that need no types and an unavailable backend.
   Require identical baseline replies outside opt-in use, correct recovery
   after edits and no extra unsupported claims. Promote only on measured
   task benefit. Replacing an existing resolver also requires parity on
   the compiler and watch replays for that language.

The present measurements establish the information gap and feasibility.
They leave autonomous task savings, long-running memory, large-project
latency, installation coverage and net maintenance savings open.
