# 0.9 cycle 36 · C# constructor calls

The installed server followed ParsePropertyToken to the TextToken
constructor in Serilog 4.2.0. All ten labelled creation sites bound to
that constructor. This closes the last [cycle 35](NATIVE-0.9-35.md)
loss on the fixed direct-pair sample. Verified paths now cover 131/136
pairs, including all 75 structural hits.

## Admission

The [project helper](../../backends/roslyn-project/CallFact.cs) accepts
explicit object creation inside ordinary methods. Roslyn supplies the
enclosing symbol, creation operation and selected overload. The type
name must end in a simple identifier at a physical source position.
The selected source constructor must have one explicit declaration
with a block or expression body. Existing build, diagnostic, source
name and range checks still apply. A compiler error withholds the
generation. Target-typed new, implicit and primary constructors and
dynamic construction provide no direct edge in these controls.

The first structural probe returned the class handle at both overloaded
sites. Its resolution was scoped for Token and exact for Demo.Token.
The [binder](../../src/synapse/core/semantics/evidence.py) would have
treated the selected constructor as a conflicting destination. The
indexed class and the constructor represent compatible evidence only
when the unique object-creation row identifies that constructor's own
container. A row identifying the constructor directly is also valid.
An unresolved site still needs independent compiler evidence.

Binding requires an exact owner and physical site. It preserves
`use="object-creation"` for constructors. The [binding test](../../tests/core/semantics/test_roslyn.py)
rejects a type as the direct constructor target and a conflicting
same-name constructor from another namespace. No new resolver,
persistent relation, tool or project selection rule was introduced.

## Compiled and installed controls

The [fixture](native36.py) fixes the source, constructor declaration
lines and expected outputs. An independent SDK build executes a separate
copy. Switching only Choice.Value from string to System.Uri changes the
first marker from 11 to 22. The qualified creation keeps returning 11.
Replacing the argument with null gives CS0121. An unknown identifier
gives CS0103.

The installed wheel and external helper followed five generations.

| Change | Make selects | Known selects |
| --- | --- | --- |
| Initial | Token(string) | Token(string) |
| Change only the argument type | Token(System.Uri) | Token(string) |
| Repair ambiguous construction | Token(System.Uri) | Token(string) |
| Repair unknown identifier | Token(System.Uri) | Token(string) |
| Revert the type | Token(string) | Token(string) |

- Both sites matched the exact constructor handles and physical UTF-8
  positions, Program.cs line 5 column 43 and line 6 column 38. The file
  contains a BOM, CRLF, a line directive and a non-ASCII comment.
- Each generation excluded twelve pairs covering the class itself,
  wrong overloads, target-typed new, implicit and primary constructors
  and a dynamic argument. The ordinary client's structural response
  remained unchanged across all five checks.
- During each broken edit, 25 consecutive probes withheld the path
  and excerpts while the structural peer read the edited method.
  Restoring the source published a new generation.
- The [explicit Roslyn replay](NATIVE-0.9-28.md) retained its compiler
  outputs and clean parity. The [installed project controls](NATIVE-0.9-29.md)
  passed, including edits to imports and project membership, missing
  restore assets, process cancellation and restart.

## Fixed comparison

Use the [cycle 34 scoring rules](NATIVE-0.9-34.md#paired-mcp-results)
and [ordered manifest](coverage34.tsv). The [replay](native34.py)
now accepts a rebuilt Roslyn helper directory and counts bound sites
by label in the separate producer diagnostic. A single correct direct
hop earns one pair, even when the same caller makes several calls.

| Prepared project | Structural pairs | Verified pairs | Bound labelled sites |
| --- | ---: | ---: | ---: |
| uuid | 44/48 | 48/48 | 51/51 |
| matchit | 4/46 | 46/46 | 76/82 |
| Serilog | 11/14 | 14/14 | 23/23 |
| sourcemap-codec | 2/14 | 9/14 | 40/46 |
| idna | 14/14 | 14/14 | 19/19 |
| Total | 75/136 | 131/136 | 209/221 |

Two runs agreed on all 146 case rows. Only the Serilog constructor
row changed from cycle 35. Both arms still returned no path on the
ten exclusions. Three verified negative searches reached the depth
limit, so longer routes remain unresolved. The Serilog batch grew from
503 to 581 candidates and from 490 to 568 bound sites. The same 13
invalid bindings under conditional signatures remain outside the
manifest.

Six Rust sites lacked an exact bound match even though another site
covered each pair. The cause remains open. Six TypeScript sites account
for the five remaining missed pairs. Only two original project layouts
selected a provider in cycle 34. These prepared-root results do not
justify removing the structural fallback.

## Reproduction

Use the [offline corpus and environment](NATIVE-0.9-34.md#reproduction),
the SDK and cached packages from [cycle 29](NATIVE-0.9-29.md#reproduce),
and only trusted inputs. The fixture builds and runs local C# code.
The run used .NET SDK 11.0.100 and Python 3.14.4.

```sh
umask 077
b="$PWD/.ai/cycle36"
export CARGO_TARGET_DIR="$b/target"
mkdir -p "$b/csharp/offline"
dotnet build backends/roslyn-project -c Release --artifacts-path "$b/csharp/out" \
  --source "$b/csharp/offline" -warnaserror
helper="$b/csharp/out/bin/RoslynProject/release"
uv build --offline --wheel --out-dir "$b/dist"
uv venv --offline --python .venv/bin/python "$b/venv"
py="$b/venv/bin/python"
uv pip install --offline --python "$py" "$b"/dist/*.whl watchfiles
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native36 "$b"
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native34 "$PWD/.ai" "$py" "$helper"
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native28 \
  "$(command -v dotnet)" "$helper/RoslynProject.dll"
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native29 \
  "$py" "$(command -v dotnet)" "$helper/RoslynProject.dll" "$PWD/.ai/cycle05/roots/serilog-4.2.0"
```

The helper built with zero warnings. Ruff and strict mypy passed.
The full tests and research/navigation run passed 3,209 tests
with 20 skips and one AnyIO pytest deprecation warning.

## Decision

[Cycle 37](../NEXT.md#09-cycle-37--typescript-member-calls) will compare
TypeScript receiver evidence with execution controls. Distinguish a
selected declaration from the body that can run at a polymorphic site.
