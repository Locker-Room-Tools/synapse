# Cycle 49 · C# calls against Roslyn

On the `f1c16fb` baseline across four production libraries, **2,337 of 2,344 trusted invocations**
matched the physical site and both declaration starts (99.70% precision).
This covered **2,337 of 4,646** eligible sites (50.3%), including
**1,083 of 2,778** across files (39.0%). All seven differences were
conditional attributes shifting the caller start. Every target matched.
Construction has a separate failure. Dapper's `new Identity(...)` points
to a property.

| Library | Files | Trusted | Strict hits / eligible | Cross-file hits / eligible | Controls |
| --- | ---: | ---: | ---: | ---: | ---: |
| Dapper | 51 | 391 | 384 / 643 | 99 / 174 | 1,231 |
| MediatR | 40 | 86 | 86 / 129 | 8 / 23 | 416 |
| FastMember | 7 | 12 | 12 / 24 | 0 / 5 | 161 |
| Scriban | 171 | 1,855 | 1,855 / 3,850 | 976 / 2,576 | 1,687 |
| Total | 269 | 2,344 | 2,337 / 4,646 | 1,083 / 2,778 | 3,495 |

## What counts

The [checker](roslyn49.cs) compiles all C# files under each library
directory with the .NET 11 runtime references. All four compilations
had zero errors. This is a fixed semantic environment. It omits target
project builds, multi-targeting, signing, packaging and generated
project metadata. The SDK regex generator supplies Dapper's partial
implementations. Only input trees contribute sites. MediatR uses its
published contracts assembly. FastMember has no .NET 11 target.

Start from Roslyn invocation syntax. Require a simple name or a final
member name, including generic and conditional access. Use the nearest
method, local function, constructor or property declaration as the
lexical caller. Skip anonymous functions and other unnamed or unsupported
owners. Use Roslyn's selected original declaration, undoing extension
reduction and generic instantiation. Interface declarations count as
static targets. These counts say nothing about runtime dispatch or DI.

The [join](roslyn49.py) forces a fresh index over each **whole archive**,
so tests and other projects can compete. Restrict only the caller file
to the compiler's input set. Join on relative path, one-based physical
line and UTF-8 byte column of the called identifier, and usage kind.
Require both endpoints to agree on relative path, zero-based UTF-8 byte
offset of the declaration start, symbol kind and name. Include any BOM.
Reject duplicate keys and surface unmatched trusted predictions in a
reverse pass. Only `exact` and `scoped` count as trusted.

Of 8,556 invocation expressions, 36 lacked a usable identifier and 379
had no eligible owner, including 65 trusted rows excluded from precision.
Controls comprise 2,967 external bindings, 388 `nameof` and 140 delegate
invocations. **No control was trusted.** No trusted invocation was left
unjoined. Exact rows matched 570/570 and scoped rows 1,767/1,774.
The seven caller offsets differ by 143 bytes at Dapper
`SqlMapper.IDataReader.cs:90,118` and `SqlMapper.cs:3369`. Synapse
starts at `#if DEBUG` above an optional attribute. Roslyn starts at the
first active attribute. Keep these discrepancies in the strict score.

| Static target | Strict hits | Caller offset differs | Ambiguous | Unresolved | Missing |
| --- | ---: | ---: | ---: | ---: | ---: |
| Method | 2,293 | 7 | 1,530 | 426 | 0 |
| Interface | 44 | 0 | 71 | 1 | 0 |
| Reduced extension | 0 | 0 | 61 | 175 | 1 |
| Local function | 0 | 0 | 18 | 19 | 0 |

MediatR's `Mediator.cs:148:23` reaches `INotificationPublisher.Publish`.
At `Pipeline/RequestPostProcessorBehavior.cs:26:29`, Roslyn selects
`IRequestPostProcessor<TRequest,TResponse>.Process` and Synapse abstains
as ambiguous. Next test generic receiver binding with competing interfaces.
Scriban accounts for most eligible calls, including 193 reduced extensions.
Check extension scope and shadowing on additional libraries before promotion.

## Construction needs a different score

Roslyn found 1,805 explicit or target-typed creation expressions. Exclude
25 without a named site and 240 without an eligible caller (191 trusted).
Of **916** calls to explicit source constructors, just **two** matched the
constructor declaration. **764** reached the correct type declaration,
one reached a property, 93 were ambiguous and 56 lacked a creation row.
Across files, 612/731 found the type and zero found the constructor.
A class or struct endpoint cannot establish which overload was selected.

The 624 remaining named sites with owners comprised 548 external bindings,
72 source types without an explicit constructor endpoint, and four
unbound sites. Of these only 47 were trusted, all correct type endpoints.
Across all active named sites with eligible owners, 813/814 trusted
construction rows matched either the type or constructor. Four more
trusted rows appeared only in inactive `SCRIBAN_NO_SYSTEM_TEXT_JSON`
branches at Scriban `Functions/ObjectFunctions.cs:552,585`, two per line.

At Dapper `SqlMapper.GridReader.cs:55:32`, Roslyn binds the constructor
at `SqlMapper.Identity.cs:121` on the type declared at line 90.
Synapse reports the scoped property at `SqlMapper.GridReader.cs:48`.
This reduced file reproduces the collision even with an implicit constructor.

```csharp
class Identity { }
class Grid {
    Identity Identity => null;
    Identity Create() => new Identity();
}
```

At line 4, column 30 the scoped target is the property at byte 36.
The class starts at byte zero. Restrict construction targets to compatible
declarations and retest competing types, overloads and conditional branches.
The [compiled controls](test_roslyn49.py) also exercise same-line overloads,
a BOM, CRLF, a multibyte character, a line directive, an interface,
inactive code, duplicate sites, shifted coordinates and compiler errors.

## Integrated writer 37

The [regression test](../../tests/core/indexing/test_resolution_languages.py)
first reproduced the scoped property target. The C# registry now rejects
value declarations at creation sites. The reduced fixture and Dapper
`SqlMapper.GridReader.cs:55:32` both yield `unresolved`. The resolver
does not guess which overload was called. Replaying all four compiler
manifests preserved the invocation results. Among active creation sites
with eligible owners, all 813 remaining trusted targets matched a type
or constructor. The four inactive Scriban rows remain outside that count.

## Reproduce

2026-12-13, baseline `f1c16fb`, macOS arm64, .NET SDK 11.0.100,
runtime 11.0.0, Python 3.14.4, tree-sitter 0.27.0, tree-sitter-c-sharp
0.24.0. Two runs gave identical category counts. Use clean disposable
archive roots with the following Git revisions, read from tar comments.

| Variable | Repository | Revision |
| --- | --- | --- |
| dapper | DapperLib/Dapper | `050288cf5c186af282848fbe760322c25de9a9ae` |
| mediatr | jbogard/MediatR | `1fad4c7a35c8dd4e733a0f8d43e28eddc1aa5f5b` |
| fast | mgravell/fast-member | `e7423b71d98fc0dd1d3a6eebf425fd987d5da56e` |
| scriban | scriban/scriban | `b11a804be2d464c821bbc763e1994057105005f1` |

Run from Synapse with locked dev and events extras. Set `DOTNET_ROOT`
to the SDK installation. MediatR needs the listed packages already
cached locally. Build only the checker using the existing
[SDK project](../navigation/compilers/Audit.csproj) in a temporary
directory with an empty local restore source. Pass only the trusted
SDK generator. Add `--sites` to print individual comparisons as JSONL.

```sh
export SYNAPSE_DATA_DIR="$(mktemp -d)"
generator="$DOTNET_ROOT/packs/Microsoft.NETCore.App.Ref/11.0.0/analyzers/dotnet/cs"
python -m research.engine.roslyn49 "$dapper" Dapper \
  --regex-generator "$generator/System.Text.RegularExpressions.Generator.dll"
python -m research.engine.roslyn49 "$fast" FastMember
python -m research.engine.roslyn49 "$scriban" src/Scriban --define SCRIBAN_PUBLIC
packages="$HOME/.nuget/packages"
set -- --reference "$packages/mediatr.contracts/2.0.1/lib/netstandard2.0/MediatR.Contracts.dll"
for name in abstractions jsonwebtokens logging tokens; do
  for dll in "$packages/microsoft.identitymodel.$name/8.14.0/lib/net9.0/"*.dll; do
    set -- "$@" --reference "$dll"
  done
done
python -m research.engine.roslyn49 "$mediatr" src/MediatR "$@"
python -m pytest -q research/engine/test_roslyn49.py
```
