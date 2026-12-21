# 0.9 cycle 35 · Python method callers

The installed server recovered all four Python losses from the
[five-language replay](NATIVE-0.9-34.md). It found 14/14 labelled
Python calls and 130/136 across the five prepared roots. The remaining
structural advantage is one C# constructor pair. Five TypeScript member
pairs stay outside both graphs.

## Contract

The [Pyright adapter](../../src/synapse/core/semantics/pyright.py)
now collects direct name calls inside ordinary methods of top-level
classes. It records which declarations are methods so the expanded
owner set cannot expand the target set. A target must still be a
unique module function with an implementation. No receiver lookup or
import resolution runs in Synapse.

The initial Pyright 1.1.414 probe matched the caller selection, call
range and target selection at all four sites. The [runtime control](native35.py)
then ran the trusted idna 3.18 package in isolated CPython 3.14.4.
A profiler recorded calls from idna.codec directly into idna.core.
Declaration and caller frame lines agreed with the [frozen manifest](coverage34.tsv).
The installed path replay separately checked each call column and both
handles. Only the research control executes package code.

| Caller in codec.py | Physical call | Destination in core.py |
| --- | --- | --- |
| Codec.encode at 18 | 25:16 | encode at 510 |
| Codec.decode at 27 | 34:16 | decode at 582 |
| IncrementalEncoder._buffer_encode at 49 | 71:27 | alabel at 377 |
| IncrementalDecoder._buffer_decode at 92 | 117:27 | ulabel at 411 |

The Python batch grew from 52 to 56 bound sites. The provider also
reported 119 unavailable sites, up from 107. A method can contain
calls with no unique supported destination. None of those sites
supplies a verified edge.

## Controls

- The [unit tests](../../tests/core/semantics/test_pyright.py) supply
  ambiguous and mismatched owners and a method as the proposed target.
  Each case withholds the edge. Additional checks exclude decorated
  methods and classes, nested bodies, lambdas, generators, async
  methods, defaults and receiver calls.
- The [installed fixture](native35.py) calls an imported run from
  Client.run. Editing only a re-export redirected the call from blue
  to green. CPython returned 1 and then 2. A parameter shadowing run
  returned 3 throughout. Each of three generations excluded the other
  destination and calls attributed to the shadowed, nested, decorated
  and receiver cases. The initial fixture lookup used the decorator
  line and was corrected to the indexed declaration line.
- Breaking the import gave twelve unavailable replies without nodes,
  hops or source. An ordinary peer still read Client.run. Restoring
  the re-export recovered blue in a fresh generation.
- The [previous Python controls](NATIVE-0.9-33.md) passed, including
  eight fixture generations, a shifted idna call, stub changes,
  cancellation and restart. One concurrent idna run observed source
  after 137 ms and a verified path after 1,459.5 ms. This single
  observation cannot establish a latency change.
- The [paired replay](native34.py) changed only the four method rows
  among 136 positives and ten exclusions. Structural paths held at
  75/136. Verified paths gained 56 pairs over structural paths and
  lost one. All ten exclusions stayed out. The negative search from
  Codec.encode to core.decode now reached the depth limit. That
  result leaves longer paths unresolved.

Only two of the five original layouts selected an analyzer. The
prepared layouts, host trust, two tools and structural fallback are
unchanged. This small, selected sample measures direct calls.

## Reproduction

Use the trusted artifacts and offline environment from
[cycle 34](NATIVE-0.9-34.md#reproduction), including matching worktree
and wheel interpreters. The optional second argument to the paired
replay selects the new wheel while retaining the pinned project inputs.
The diagnostic producer uses worktree sources, so keep them aligned
with the selected wheel.

```sh
umask 077
b="$PWD/.ai/cycle35"
export CARGO_TARGET_DIR="$b/target"
uv build --offline --wheel --out-dir "$b/dist"
uv venv --offline --python .venv/bin/python "$b/venv"
py="$b/venv/bin/python"
uv pip install --offline --python "$py" "$b"/dist/*.whl watchfiles
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native35 "$PWD/.ai"
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native34 "$PWD/.ai" "$py"
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native33 \
  "$py" "$(command -v node)" "$PWD/.ai/cycle32/tools/node_modules/pyright" "$PWD/.ai/cycle33/real/idna"
.venv/bin/python -m pytest -q tests/core/semantics/test_pyright.py
```

Ruff and strict mypy passed. The full tests and research/navigation
run passed 3,208 tests with 20 skips and one AnyIO pytest deprecation
warning.

## Decision

[Cycle 36](../NEXT.md#09-cycle-36--c-constructor-calls) will check
whether Roslyn can identify the exact constructor and the index can
bind it independently of the enclosing class. Keep conditional C#
signatures and TypeScript receiver evidence as separate questions.
