# C# receiver proof · cycle 12

The [pre-0.8 audit](POLYGLOT.md) found 260 wrong exact or scoped invocation
targets in Scriban. With receiver and overload checks the same join finds zero.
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
| Scoped | 113 | 258 | 1,277 | 0 |
| Total eligible by resolution | 327 | 260 | 1,736 | 0 |
| Self-calls included above | 1 | 161 | 14 | 0 |

The other sites comprise 1,930 ambiguous calls, 1,284 unresolved calls
and one position mismatch. In `Functions/LiquidBuiltinsFunctions.cs` a
CR CR LF sequence puts `this.Import` at 163:22 in Roslyn and 162:22 in
the index. The invocation is present and ambiguous. Keep the strict
coordinate join. All 253 generic calls and 39 non-generic member bindings
now join. Four and one respectively have a trusted target.

The fixed 64-symbol sample still finds 50 selected handles in the top
matches. Combined reply cost went from 100,639 to 100,166 o200k_base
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

Receiver checks alone left one wrong edge at `Visit(child)` in
`Syntax/Statements/ScriptFunction.cs:325`. Roslyn selects an inherited
overload for `ScriptNode`. The current class overrides the overload for
`ScriptReturnStatement`. Both have one argument. When the direct base
exposes competing declarations, the index now requires simple argument
bindings matching the override's parameter types for an implicit or
explicit self call. This leaves `Visit(child)` ambiguous and keeps the
typed `Visit(node)` in `Syntax/ScriptFormatter.cs:377`. Adding and removing
a base overload in watch mode agrees with a full rebuild in the regression
test. Predefined types such as `string` remain opaque in this guard.
Extension methods, indirect bases, generic owner identity, partial types
and dynamic receivers remain incomplete.

## Second compiler check

FastMember at the [pinned revision](../benchmarks/projects.tsv) supplies
a separate check on the seven files under `FastMember/`. Run the same
compiler probe on that directory. There were 195 named invocation sites
including five delegates. On the other 190, the baseline matched four
targets and disagreed on three. The new index matches 16 including the
original four, with zero disagreements, 14 ambiguous and 160 unresolved.
