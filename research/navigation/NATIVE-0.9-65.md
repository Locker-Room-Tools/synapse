# 0.9 cycle 65 · Mixed workspace boundaries

Use separate, explicitly trusted sessions for individual projects.
The parent can navigate all three fixtures structurally. It cannot
provide one verified graph across them. In particular, a real call in
a nested Go module and a missing call in the outer module produced
**byte-identical path responses** from the outer session.

## Nested Go module

Both modules contain a direct `Start → Leaf` call on line 3. With
`GOWORK=off`, running `go list -f '{{.Dir}}' ./...` independently in
each module returned only its own directory. The outer structural
index could still find both pairs of symbols and read the edited
inner source.

| Request | Outer session | Inner session |
|---|---|---|
| Outer Start → outer Leaf | Verified on line 3 | Outside the fixture root |
| Outer Leaf → outer Start | No path found | Outside the fixture root |
| Inner Start → inner Leaf | No path found | Verified on line 3 |
| Outer Start → inner Leaf | No path found | Outside the fixture root |

The same outcomes held after editing only the inner caller. In each
outer generation the second and third rows returned identical JSON
with `status="not-found"`, `scope="verified-backend-calls"` and
`exhaustive=false`. Neither response exposed nodes, hops or source.
The scope describes the graph searched. It does not tell the agent
whether both endpoints belonged to that build.

The [watcher](../../src/synapse/core/watch/project.py) captures
nested Go inputs. The edit changed the outer generation and the
trace recorded another description and export for the outer module.
Keep conservative invalidation until we can account for dependencies.
[Cycle 66](NATIVE-0.9-66.md) tested membership from the selected
build before considering routing.

## Siblings and trust

The [replay](native65.py) ran twelve stdio sessions per pass using
the [cycle 64 wheel](NATIVE-0.9-64.md). Every handshake exposed only
`synapse_orient` and `synapse_inspect`. The table counts launches
observed by the [passive audit hook](host63.py) in the second pass.

| Startup case | Sessions | Observed helper commands |
|---|---:|---|
| Parent without a manifest | 1 | None |
| Go root granted its parent or sibling, or alias granted literally | 3 | None |
| Go and Python manifests together at startup | 1 | None |
| Separate Go siblings | 2 | One probe and two description/export pairs each |
| Separate Python sibling | 1 | One version probe and two language server launches |
| Linked Go root with canonical grant | 1 | One probe and two description/export pairs |
| Restart with only go.mod | 1 | One probe and one description/export pair |
| Outer and nested Go modules | 2 | One probe and two description/export pairs each |

The two Go siblings and Python project share the same symbol names.
File-scoped orientation returned six distinct parent handles. Before
and after edits the parent found all three local paths and none of
the six directed cross-project pairs. Both a child override on the
parent and a sibling override on a trusted child used structural
coverage. The grant stayed with the configured canonical root.

All three project sessions ran alongside the parent. Initially and
after each of three sequential saves, all three returned the expected
provider, handles, call site and current source. Only the edited
project changed generation at each step. These twelve checks show
isolation for the fixtures. The parent would need explicit routing
and independent authorization to offer equivalent verified paths.

## Two manifests in one directory

A Go session opened through a symlink with a canonical grant verified
Go and served the Python path structurally. Adding pyrightconfig.json
alone made the next Go path unavailable. Editing Go still refreshed
structural source while the verified path remained unavailable.
Removing the second manifest restored the path with fresh source and
a new generation.

Starting with both manifests kept both local paths structural and
found neither cross-language path. Removing the Python manifest
and editing Go refreshed source without enabling a provider in that
session. Restarting selected Go. Keep startup selection explicit.
A path request cannot decide which of two projects the host trusts.

## Reproduction

Run on macOS arm64 with the installed [cycle 64 environment](NATIVE-0.9-64.md#reproduction),
the cached cycle 33 Go helper, cycle 32 Pyright package and local
Go and Python grammars. This run used Python 3.14.4, Go 1.26.2,
Node 26.13.0 and Pyright 1.1.414. Keep assertions enabled.

```sh
(
  set -eu
  umask 077
  b="$PWD/.ai/cycle65"
  mkdir -p "$b"
  py="$PWD/.ai/cycle64/venv/bin/python"
  export SYNAPSE_NO_IGNORE_BOOTSTRAP=1 SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
  export GOTOOLCHAIN=local GOWORK=off GOPROXY=off GOSUMDB=off
  export NODE_COMPILE_CACHE="$b/node-cache"
  for mode in installed traced; do
    set -- "$PWD/.ai" "$py"
    if [ "$mode" = traced ]; then set -- "$@" --trace; fi
    uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m research.navigation.native65 "$@" > "$b/$mode.log" 2>&1 || { tail -42 "$b/$mode.log"; exit 1; }
    grep -v '^Processing request' "$b/$mode.log"
  done
)
```

The ordinary pass invokes the installed CLI directly. The second
pass adds logging without replacing the selector. Both passed.
The hook observes the server's helper commands only. The fixtures
do not establish behavior for linked dependencies, Go workspaces,
other language families, Windows or real monorepos. No routing,
trust, storage or public API changes were made in this cycle.
