# 0.9 cycle 50 · Python package evidence

**Keep the [cycle 49 module check](NATIVE-0.9-49.md).** Pyright's
references and file dependencies can agree across two relative imports
that call different functions at runtime. The two idna calls remain
unverified. This cycle changed no shipping code.

## Two idna calls

The [driver](native50.py) ran the installed adapter against prepared
idna 3.18 and queried the same Pyright worker after its ordinary batch.
A separate CPython profile recorded the caller and target lines for
both branches of `_convert_one("example", mode, False)`.

| Call in cli.py | CPython target | Pyright definition and outgoing call | Published |
| --- | --- | --- | --- |
| 85 · decode | core.py:582 | core.py:582 | Withheld |
| 87 · encode | core.py:510 | core.py:510 | Withheld |

Document highlights linked each call to the name imported on line 12
by `from . import IDNAError, decode, encode`. Neither the dot nor the
position immediately after it returned a module definition. Both
reference sets included `idna/__init__.py`. The CLI dependency report
listed three local files for cli.py, namely that initializer, core.py
and package_data.py. It did not attribute a file to a particular import.

## Counterexample

The parent package exports `core.pick`. The child exports `core.other`
through `bridge.via` under the same name, `pick`. The client imports
one additional value from each package in both runs. Only the relative
prefix of the tested import changes. Padding keeps the name and call
coordinates identical.

A child `__init__.pyi` re-exports the parent's target. CPython continues
to load the child source. Pyright selects the stub when importing from
the child.

| Binding in pkg/sub/client.py | Pyright without stub | Pyright with stub | CPython in both runs |
| --- | --- | --- | --- |
| `from . import pick` | core.other | core.pick | core.other → 22 |
| `from .. import pick` | core.pick | core.pick | core.pick → 11 |

With the stub, the driver compared the exact normalized definition
and outgoing target, reference ranges, document highlights and ordered
local dependency list. All matched. Both the parent source and child
stub appeared in both reference sets. The parent reference would
support a false path for the first binding. The installed adapter
withheld the site in all four cases.

Keeping only the tested import in a scratch copy made the CLI list
just the child stub or just the parent source, respectively. That
experiment changes the analyzed document. We need evidence for the
binding in the original snapshot before promoting either path. This
result covers the queried interfaces of Pyright 1.1.414. It leaves
open whether another analyzer interface can expose that link directly.

## Installed controls

- The idna batch retained 54 direct calls out of 175 candidates, with
  121 unavailable. Cycle 46 had 56 direct calls. All 19 labelled sites
  and 14 positive pairs remained verified. Both sibling controls missed.
- The [Python replay](native33.py) passed eight generations, cold idna,
  cancellation, peer isolation and restart. The [method replay](native35.py)
  retained four runtime witnesses and passed three generations. The
  [external package replay](native49.py) passed six active generations,
  including stub changes, package replacement, removal and local recovery.
- All 158 comparison rows from the [five-language replay](native34.py)
  matched cycle 49 byte for byte. These covered 146 ordered cases, two
  depth limits and ten batch and site summaries. The totals stayed at
  131/136 verified pairs, 75/136 structural pairs and 215/221 labelled
  sites. A miss does not establish absence.
- Two runs of native50 produced identical output. Ruff and strict mypy
  passed for the driver. The focused suites passed 77 tests with one
  AnyIO pytest deprecation warning.

## TSX probe

With TypeScript 6.0.3, strict checking and `jsx: "preserve"`, the
[installed selector](../../src/synapse/core/watch/project.py) accepted
a two-file project where `view.ts` imports and calls `leaf` from leaf.ts.
Renaming the caller to view.tsx alone disabled selection.

Given the same files directly, the [helper](../../backends/typescript/calls.cjs)
bound `view → leaf` in both forms. Replacing the return expression with
`<Card value={leaf()} />` and declaring a local function component
yielded exactly one call, still to leaf. This checks compiler output
only. [Cycle 51](../NEXT.md#09-cycle-51--tsx-call-evidence) will test
capture, handles and publication through the server.

## Reproduction

Use the [cycle 49 environment and wheel](NATIVE-0.9-49.md#reproduction),
the same offline caches and the cycle 46 Roslyn helper. Keep the exports
and `replay_cycle` function from that setup. Run on trusted fixtures only.
The probe executes their Python code in isolated CPython 3.14.4 on macOS.

```sh
b="$PWD/.ai/cycle50"
mkdir -p "$b"
export SYNAPSE_DATA_DIR="$b/data" NODE_COMPILE_CACHE="$b/node-cache"
export CARGO_TARGET_DIR="$b/full-target"
py="$PWD/.ai/cycle49/venv/bin/python"
"$py" -I research/navigation/native50.py "$PWD/.ai"
replay_cycle 35 "$PWD/.ai" "$py"
replay_cycle 33 "$py" "$(command -v node)" "$PWD/.ai/cycle32/tools/node_modules/pyright" \
  "$PWD/.ai/cycle33/real/idna"
replay_cycle 49 "$PWD/.ai"
replay_cycle 34 "$PWD/.ai" "$py" "$PWD/.ai/cycle46/csharp/out/bin/RoslynProject/release"
.venv/bin/python -m pytest -q tests/core/semantics/test_pyright.py \
  tests/core/watch/test_project.py tests/core/watch/test_semantic.py \
  tests/core/navigation/test_backend_path.py
```
