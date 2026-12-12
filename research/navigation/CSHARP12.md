# C# receiver proof · cycle 12

The [pre-0.8 audit](POLYGLOT.md) found 260 wrong exact or scoped invocation
targets in Scriban. With receiver checks the same compiler join finds one.
Every one of the 327 previously matching sites still agrees with Roslyn.
The check compares original declaration locations. It does not predict
virtual dispatch or measure recall on other projects.

## Frozen comparison

Use the C# reproduction in [POLYGLOT.md](POLYGLOT.md#reproduce) with
`900d9f7` as the baseline and this branch as the second arm. Use separate
storage per arm, force both indexes, and pass the same Roslyn manifest
to both runs of `research.navigation.polyglot`. The 173 Scriban 7.0.3 files
produce 4,285 declarations in both builds. Of 5,043 compiler sites, exclude
92 delegate invocations from the following counts. None of those 92
produced a trusted method edge in the new index.

| Resolution on 4,951 sites | Baseline matches | Baseline disagreements | Cycle 12 matches | Cycle 12 disagreements |
| --- | ---: | ---: | ---: | ---: |
| Exact | 214 | 2 | 459 | 0 |
| Scoped | 113 | 258 | 1,277 | 1 |
| Total eligible by resolution | 327 | 260 | 1,736 | 1 |
| Self-calls included above | 1 | 161 | 14 | 0 |

The other sites comprise 1,929 ambiguous calls, 1,284 unresolved calls
and one position mismatch. In `Functions/LiquidBuiltinsFunctions.cs` a
CR CR LF sequence puts `this.Import` at 163:22 in Roslyn and 162:22 in
the index. The invocation is present and ambiguous. Keep the strict
coordinate join. All 253 generic calls and 39 non-generic member bindings
now join. Four and one respectively have a trusted target.

The fixed 64-symbol sample still finds 50 selected handles in the top
matches. Combined reply cost went from 100,639 to 100,190 o200k_base
tokens. No source prefix was lost. The bounded replies dropped 114 site
tuples and added 105, counting resolution, confidence and use in the
tuple. This sample measures the visible replies. The compiler comparison
above checks stored invocation targets separately.

## Resolution rules and limits

- Direct calls and explicit `this` select a single method on the enclosing
  type regardless of other types with the same method name. A local
  binding blocks bare lookup. Unproven receivers never fall through to
  lookup on the enclosing type or to a workspace-wide name match.
- A declared type, a direct cast or construction, or a static dotted
  receiver can select one qualified method. `base` requires a named
  direct class distinct from the current owner. This preserves the
  cast-backed recursive `Clone` in `Runtime/ScriptObject.cs:440`, the ten
  `base.InvokeImpl` calls and the constructed array's `AddRange` lost by
  the earlier query experiment.
- Check simple first-line signatures for conflicting argument and
  explicit generic parameter counts. A count cannot choose between
  overloads. Complex parameters, defaults and incomplete signatures
  limit this guard. Watch updates invalidate unchanged callers on
  C# method signature changes even if the stable ID stays the same.
- Both `arguments.Add` in `Functions/ArrayFunctions.cs:226` and
  `Regex.Escape` in `Functions/RegexFunctions.cs:44` are now ambiguous.
  Path mode from `ArrayFunctions.Any` to `ArrayFunctions.Add` returned
  `not-found` with no limit hit on this index.

The remaining disagreement is `Visit(child)` at
`Syntax/Statements/ScriptFunction.cs:325`. The resolver selects the
override on `FindRetVisitor` accepting a `ScriptReturnStatement`. Roslyn
chooses the inherited overload accepting a `ScriptNode`. Both have one
argument. The next experiment should test inherited overload conflicts
against typed and untyped arguments, including the correct `Visit(node)`
in `Syntax/ScriptFormatter.cs:377`. Extension method lookup, generic
owner identity, partial types and dynamic receivers remain incomplete.
