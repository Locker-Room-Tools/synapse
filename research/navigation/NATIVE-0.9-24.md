# 0.9 cycle 24 · Explicit backend paths through MCP

The existing `synapse_orient` and `synapse_inspect` tools served verified
Go and Rust paths to an MCP client. The [replay](native24.py) used two
FastMCP instances and initialized SDK client sessions over in-memory
streams. One instance borrowed an explicitly scoped semantic workspace.
The second served ordinary structural results for the same project.

## Contract

The caller creates a `SemanticWorkspace` with a root, a path language,
a provider and its input callback. It owns the watch context. The
[registration](../../src/synapse/mcp/server.py) binds the inspection
method to that instance. Attaching a different workspace to a registered
server is rejected. No tool parameter, repository file or normal server
startup activates a provider.

The [core path reader](../../src/synapse/core/navigation/call_path.py)
resolves handles or stable IDs in one SQLite read transaction. The
language check includes an optional intermediate symbol. A matching
request uses only the captured provider generation. A different root or
unrelated language retains structural behavior. Mixed selectors involving
the selected language receive an unavailable result. The explicit core
replay entry point continues to require provider evidence.

The serialized default tool definitions matched the pre-change capture
byte for byte. The two clients received identical tool lists and
orientation results. Each call returned one text item with no duplicate
structured content. The limits remain 3,200 characters for orientation
and 9,600 for inspection.

## Real paths

The driver selected handles from orientation by name, file and line.
It requested each route directly and again with the intermediate handle.
Both requests used source focus. Each reply carried the expected handles,
source excerpts, backend invocation sites, provider version and current
generation. No search limit was hit.

| Fixture | Verified route | Caller positions, 1-based byte columns | JSON characters, direct / via |
| --- | --- | --- | ---: |
| [Go packages](NATIVE-0.9-19.md) | main → direct → Blue.Run | main.go 8:23, main.go 5:50 | 1,067 / 1,067 |
| [Rust features](NATIVE-0.9-23.md) | run → choose → fast::value | client/src/lib.rs 1:31, engine/src/lib.rs 7:13 | 1,186 / 1,186 |

The Go method follows a factory result after a non-ASCII comment. The
Rust dependency selects the accelerated module through a forwarded
feature. These are selected integration checks. Character counts exclude
the MCP envelope and model interaction.

## Isolation and freshness

- While the producer was held before analysis, path inspection returned
  `unavailable`. Both orientation and source reads completed.
- The [FastMCP handler tests](../../tests/mcp/test_backend_path.py)
  covered another root, Python in a Rust workspace, a mixed-language
  intermediate handle and an inactive hop. The structural server found
  that route. The scoped server returned a miss with the exclusion.
- A build change during traversal discarded the path, nodes and excerpts
  with `stale`. The next generation returned a verified path. Calls before
  and after the provider's watch context returned `unavailable`.
- Closing the scoped client left the provider generation and shared
  watcher PID intact. The second client reproduced its earlier structural
  response. Only one producer job ran per fixture. Leaving the caller's
  watch context withdrew semantic evidence while the structural watcher
  was still running. The driver stopped its own disposable watchers.

The [Rust feature control](NATIVE-0.9-23.md), [Go dependency control](NATIVE-0.9-20.md)
and [Roslyn import control](NATIVE-0.9-22.md) passed. All eight fixed
Rust files matched cycle 16, including 88 original positives. All six
Go result files matched [cycle 21](NATIVE-0.9-21.md).

## Reproduction

Use the trusted local analyzer, decoder, offline caches, grammars and
events extra from [cycle 23](NATIVE-0.9-23.md#reproduction) and
[cycle 20](NATIVE-0.9-20.md#reproduction). Run from the worktree root.

```sh
b="$PWD/.ai/cycle24"
d="$PWD/.ai/cycle09"
mkdir -p "$b/go"
export CARGO_HOME="$d/cargo" CARGO_NET_OFFLINE=true CARGO_TARGET_DIR="$b/target"
export CARGO_BUILD_JOBS=4 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
export RUSTUP_TOOLCHAIN=stable
export DYLD_LIBRARY_PATH="$(rustc --print sysroot)/lib"
export GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off GONOPROXY=none GOVCS='*:off'
export GOWORK=off GOENV=off GOPACKAGESDRIVER=off CGO_ENABLED=0 GOFLAGS=
(cd backends/go && go build -mod=readonly -o "$b/go/go-evidence" .)
.venv/bin/python -m pytest -q tests/mcp tests/core/navigation/test_backend_path.py
.venv/bin/python -m research.navigation.native24 "$b/go/go-evidence" \
  "$d/bin/rust-analyzer" "$(command -v node)" "$d/batch"
```

This control used explicit absolute workspace paths on macOS arm64.
Subprocess stdio, independent process shutdown, native Windows and
user-facing activation remain open. The unchanged tool description
still documents ordinary structural paths. Revisit guidance before
exposing provider activation to users.
