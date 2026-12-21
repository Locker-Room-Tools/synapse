# 0.9 cycle 89 · Offline Node tool upgrades

**Keep TypeScript and Pyright independently selectable on one Node
installation.** The [installed replay](native89.py) interrupted each
update before the pointer switch. A new server for the other family
still verified its call. All 15 checks after edits returned current
source and a fresh generation in the original session. No shipped
code, project grant or MCP parameter changed.

## What was staged

| Host directory | Files | Required before activation |
| --- | ---: | --- |
| `managed/typescript` | 141 | TypeScript 6.0.3 and the worktree driver verified render → blue at line 7 of render.tsx. |
| `managed/python` | 5,423 | Pyright 1.1.414 verified Start → Leaf at line 3 of probe.py. |

The [cycle 88 updater](host88.py) now uses the destination family
for its private test installation. Each package has its own reference
inventory, v1, v2 and active file. For each attempt it compares paths,
modes and file digests, then probes a complete copy on a generated
project outside the target checkout. The probe runs the installed CLI
with an explicit grant limited to the fixture. The same Node and Python
executables served all states. A local reference tree stands in for
independently approved release artifacts.

Removing `typescript/lib/typescript.js` or
`dist/pyright-langserver.js` rejected the candidate before its probe.
Neither active file changed. In each subsequent valid attempt the
updater exited after publishing v2 and before replacing active.
Both pointers retained their inodes and selections. The retry
revalidated the package and reused the staged file inode. The
[offline tests](test_native89.py) also exercise both failure orders
without compiler caches.

## Live sessions

Each save changed the arithmetic around the existing call in both
projects. Counts include only sessions already open before the save.

| State at save | TSX verified | Python verified | Untrusted source |
| --- | ---: | ---: | ---: |
| TypeScript interrupted, both on v1 | 1/1 | 1/1 | 2/2 |
| Pyright interrupted, TypeScript on v2 | 2/2 | 1/1 | 2/2 |
| Both on v2 | 2/2 | 2/2 | 2/2 |
| Both rolled back to v1 | 3/3 | 3/3 | 2/2 |

The interruptions allowed fresh Pyright v1 and TypeScript v2 sessions
respectively. After rolling back TypeScript alone, a fresh Python
session still selected Pyright v2. Both families verified the final
edit again after a normal restart without observation. The two
untrusted sessions read current source throughout, kept structural
path scope and launched no observed tools. All sessions listed
only orient and inspect. Six trusted and four untrusted doctor checks
agreed with their respective handshakes.

The [observer](host63.py) left selection to the installed server.
[Launch checks](native63.py) matched the resolved Node executable,
working directory, driver and compiler paths or Pyright entry points.
Observed Python temporary directories were under the session scratch
root and gone when verified evidence returned. The Node compile cache
was outside the packages. All four final file inventories matched
their references. These checks do not trace every filesystem write.

## Scope and next step

v1 and v2 held identical approved bytes. The experiment covers
replacement and rollback with one updater per private store.
Compiler version changes, mixed project roots, concurrent writers,
automatic cleanup, Linux and Windows remain open. Keep the
[TypeScript version comparison](../ROADMAP.md#typescript-version-comparison)
separate. [Cycle 90](NATIVE-0.9-90.md) validated Roslyn with its
MSBuild host and measured project writes separately.

## Reproduction

Use macOS arm64, Node 26.13.0, Python 3.14.4, the cached packages
from cycles 31 and 32, Python dependencies, grammars and tokenizer.
Keep assertions enabled. The installed wheel matched cycle 88 at SHA-256
`5823ad1f772f92ac7e1f36ac8022a8f0d50d72f47a252abaa0f98a0921499787`.
The TypeScript driver SHA-256 was
`0e8294af23945d13502e2d7738aa635947a388e6dbb0628933377a6f66140242`.

```sh
(
  set -eu
  umask 077
  b=$(mktemp -d /private/tmp/node89.XXXXXX)
  logs="$b"
  export SYNAPSE_NO_IGNORE_BOOTSTRAP=1 SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
  export NODE_COMPILE_CACHE="$b/node-cache" REPLAY_OBSERVE_ONLY=1
  unset SYNAPSE_TRUSTED_WORKSPACE
  uv build --offline --wheel --out-dir "$b/dist"
  uv venv --offline --python .venv/bin/python "$b/venv"
  py="$b/venv/bin/python"
  uv pip install --offline --python "$py" "$b"/dist/*.whl watchfiles
  shasum -a 256 "$b"/dist/*.whl backends/typescript/calls.cjs
  mkdir -p "$b/approved/typescript"
  cp -R .ai/cycle31/tools/node_modules/typescript "$b/approved/typescript/"
  cp backends/typescript/calls.cjs "$b/approved/typescript/typescript/"
  cp -R .ai/cycle32/tools/node_modules/pyright "$b/approved/python"
  cp -R "$b/approved" "$b/artifact"
  "$py" --version
  node --version
  uv run --offline --no-sync --with tiktoken==0.14.0 python -u \
    -m research.navigation.native89 "$b" > "$logs/final.log" 2> "$logs/server.log"
  grep -E '^(typescript|python|edit|preserved|rejected|doctor)' "$logs/final.log"
)
.venv/bin/python -m pytest -q research/navigation/test_native89.py tests/core/semantics/test_pyright.py tests/core/semantics/test_typescript.py tests/core/watch/test_typescript.py research/navigation/test_native88.py research/navigation/test_native61.py tests/core/semantics/test_rust_scip.py research/navigation/test_native86.py research/navigation/test_native60.py research/navigation/test_native85.py research/navigation/test_native84.py research/navigation/test_native63.py tests/cli/test_doctor.py tests/core/watch/test_project.py tests/core/watch/test_semantic.py tests/core/semantics/test_go.py tests/core/navigation/test_backend_path.py tests/mcp/test_server.py
```

All 260 focused tests passed with the existing AnyIO pytest deprecation
warning. Ruff and strict mypy passed on the research changes, source
and tests.
