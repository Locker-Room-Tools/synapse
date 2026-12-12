# Pre-0.8 audit of C#, Rust, C and Go

Compare `v0.7.0` (`36e710a`) and `checkpoint/optimization-cycle-11`
(`80866b9`) before changing extraction. **Prioritize C# path precision**.
The new path search can report a wrong route via an old scoped edge.
Keep the existing call-kind restrictions for the other three languages
until there is evidence for both the use and the target.

## Regression check

Each root contains only the indicated extension, recursively, retaining
relative paths. All 845 files indexed. In each root the sorted contents
of both the symbols and relations tables hashed identically across builds.

| Local source | Files | Tree-sitter trees with errors | Top matches, both builds | Reply tokens 0.7 → cycle 11 |
| --- | ---: | ---: | ---: | ---: |
| Scriban 7.0.3 NuGet, src/Scriban, .cs | 173 | 159 | 50/64 | 100,638 → 100,639 |
| Tokio 1.54.1 crate, src, .rs | 380 | 0 | 55/64 | 97,650 → 97,652 |
| curl-sys 0.4.91+curl-8.22.0, curl/lib, .c | 197 | 93 | 64/64 | 87,825 → 87,826 |
| Go 1.26.2, src/encoding/json, .go | 95 | 1 | 58/64 | 94,525 → 94,526 |

Take the first 64 functions or methods per root by SHA-256 of stable ID.
Orient on the bare name and count the chosen handle anywhere in `matches`.
Independently inspect that stable ID even if orientation missed it. No
returned location was lost or added across all 256 pairs, including
multiplicity by endpoint, direction, file, line, resolution, confidence
and usage. All source texts preserved their prefix. Four gained a final
newline. Count compact reply strings in o200k_base, excluding requests.
These probes cover default responses. They do not measure solver quality,
multi-step task cost or all supported syntax.

Tree-sitter errors indicate recovery somewhere in a file. Preprocessor
branches and inactive code matter here. Roslyn compiled Scriban with zero
errors under the flags below. Treat syntax counts as leads, particularly
in C. Only the C# comparison uses a compiler to check individual targets.

## C# · Wrong confident routes

At `Functions/ArrayFunctions.cs:226`, `ArrayFunctions.Any` calls
`arguments.Add(null)` on a ScriptArray. Path mode returned a one-hop
`scoped` route to `ArrayFunctions.Add` at line 43. Roslyn bound the call
to `ScriptArray<T>.Add`. At `Functions/RegexFunctions.cs:44`, a call to
`Regex.Escape` points back to the wrapper. An unresolved receiver can
fall through to same-name member lookup on the enclosing type.

The [Roslyn inventory](compilers/Program.cs) collected 5,043 statically
bound invocations whose expression has a simple or member name. Exclude
92 delegate invocations because a field can be the right lexical reference
while the compiler reports the delegate's Invoke method. Join by relative
path, one-based line and UTF-8 byte column of the callee. Check whether
the original method declaration falls in the returned method or local
function span in the same file. An external method cannot agree with a
local declaration. This checks declaration location, not virtual dispatch.

| On the 4,951 remaining sites | Current matches | Current mismatches | Probe matches | Probe mismatches |
| --- | ---: | ---: | ---: | ---: |
| exact | 214 | 2 | 214 | 2 |
| scoped | 113 | 258 | 101 | 2 |
| Total eligible for paths by resolution | 327 | 260 | 315 | 4 |
| Self-edges only, included above | 1 | 161 | 0 | 1 |

The current index also had 1,970 unique-name, 1,597 ambiguous and 504
unresolved calls. Another 293 lacked an invocation at the callee position,
including 253 generic names and 39 non-generic member bindings such as
conditional access. The 260 disagreements apply to the **587 joined
exact/scoped sites**, not to the whole project or every C# repository.

An isolated copy of `c_sharp/references.scm` replaced the member invocation
pattern with the two patterns below, leaving the ordinary member read alone.

```scheme
((invocation_expression
  function: (member_access_expression
    expression: _ @dispatch.external
    name: (identifier) @reference.invocation))
  (#not-eq? @dispatch.external "this"))
(invocation_expression
  function: (member_access_expression
    expression: "this"
    name: (identifier) @reference.invocation))
```

This turned the wrong Add edge into an ambiguous reference. It lost 12
previously matching targets, including the cast-backed recursive Clone
at `Runtime/ScriptObject.cs:440`. Keep the probe out of production.
Recover receiver evidence first and test static calls, base dispatch,
casts, overloads, delegates, conditional access and generic calls.

A second issue concerns direct calls. For a class Hub declaring Sink
and Start, `Start() { Sink(); }` produced a unique-name invocation with
no path. Adding an unrelated Other.Sink changed the same edge to scoped
and made the path visible. Test lexical proof independently of the size
of the global name bucket. Never admit all unique-name edges to paths.

## Other languages · Separate syntax from target proof

All three registries advertise an empty `call_usage_kinds`. Even a direct
Start → Sink fixture returns a neutral outgoing reference. The path
search requires a call kind plus exact or scoped resolution. Merely
relabeling existing rows would expose false bindings.

- **C.** curl contained 9,320 indexed struct symbols, including 2,246
  named Curl_easy. A separate syntax query counted 9,144 named struct
  specifiers with no body. Some may be forward declarations. The production
  query also requires a function declarator directly under the definition,
  missing pointer wrappers. An isolated query requiring a field list on
  struct definitions and accepting one pointer around a function declarator
  reduced struct rows to 174 and increased function rows from 3,605 to
  3,901. Keep the existing recovered-if exclusion. Check declarations
  in headers, macros, forward tags and nested pointer returns before
  adopting either change. No current references here were exact or scoped.
- **Go.** All 46 MarshalJSON methods shared one qualified name. At
  `encode.go:595`, builtin len was scoped to a field of an unrelated
  encode method at line 855. The [Go checker](compilers/go_calls.go)
  confirmed the builtin. Across just eight active library files it
  classified 183 builtin uses, 75 conversions and 798 other calls,
  including 105 bare calls to package functions. Start with that last
  group, checking shadows and package identity. The broader 95-file
  index includes tests and mutually exclusive build configurations.
- **Rust.** The 180 new methods used only ten distinct qualified names.
  In `io/stdio_common.rs:152`, Vec::new points back to LoggingMockWriter::new
  as a scoped neutral reference. A separate query found 156 generic
  function call expressions and six default trait methods. Model impl
  owners and qualification before using these targets. Keep macros and
  struct expressions distinct from calls.

## Reproduce

Use the local dependency sources listed above, one fresh directory per
language under ROOT, named csharp, rust, c and go. The compilers are
optional benchmark tools. No workspace code is executed by the index.
For the compiler checks use a trusted copy of the bundled projects,
.NET SDK 11.0.100 and Go 1.26.2. Run from the integration root with the
development environment activated and grammars installed.

```sh
d=$(mktemp -d)
cp -R research/navigation/compilers "$d/check"
dotnet restore "$d/check/Audit.csproj" --source "$d/check"
dotnet build "$d/check/Audit.csproj" --no-restore
dotnet "$d/check/bin/Debug/net11.0/Audit.dll" "$ROOT/csharp" > "$d/calls.jsonl"
GOPROXY=off GOTOOLCHAIN=local go run "$d/check/go_calls.go"
export SYNAPSE_NO_IGNORE_BOOTSTRAP=1
for arm in base current; do
  rev=36e710a
  if [ "$arm" = current ]; then rev=80866b9; fi
  mkdir "$d/$arm"
  git archive "$rev" src | tar -xf - -C "$d/$arm"
  export PYTHONPATH="$d/$arm/src:$PWD" SYNAPSE_DATA_DIR="$d/$arm/storage"
  for lang in csharp rust c go; do
    set --
    if [ "$lang" = csharp ]; then set -- --roslyn "$d/calls.jsonl"; fi
    if [ "$arm" = current ]; then set -- "$@" --against "$d/base/$lang.json"; fi
    python -m synapse index "$ROOT/$lang" --force
    uv run --offline --frozen --extra dev --with tiktoken==0.14.0 \
      python -m research.navigation.polyglot "$ROOT/$lang" "$@" > "$d/$arm/$lang.json"
  done
done
```

Use a fresh archive and storage directory for query experiments.
Keep reports local because the samples contain source text.
