---
title: Language support
description: Check which languages Synapse 0.9.6 can index, where it recognizes calls, and which trusted builds can verify a path.
---
# Language support

Synapse 0.9.6 recognizes **68 languages and syntax variants**. Eight identify
call sites structurally. The CLI can select five verifier families in a
trusted build. For example, JavaScript supports structural calls, but the
TypeScript verifier accepts only TypeScript and TSX.

## Structural navigation

C# ships with its parser. Run `synapse grammars install` for the other
grammars. Indexing never downloads them. Check the [file detection tests](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/languages/test_registry.py#L41-L153)
for extensions and special cases such as Angular component templates.

| Languages | What can appear in callers and callees | Evidence |
| --- | --- | --- |
| C#, JavaScript, TypeScript, TSX | Invocations and object creation | [C# tests](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/navigation/test_call_semantics.py#L98-L145), [JS and TS tests](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/navigation/test_call_semantics.py#L294-L336), [TSX registry](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/languages/registry.py#L483-L490) |
| C, Go, Python, Rust | Invocations only | [C](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/languages/registry.py#L292-L298), [Go](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/languages/registry.py#L377-L384), [Python](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/languages/registry.py#L425-L433), [Rust](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/languages/registry.py#L444-L452) |
| All other 60 [registry entries](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/languages/registry.py#L277-L506), including C++, Java, Kotlin, PHP, Ruby and Swift | No call kinds. Captured references stay in `refs_in` and `refs_out`. | [Default call kinds](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/languages/registry.py#L126-L136), [reference query test](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/languages/test_queries.py#L56-L59) |

Reference extraction is partial throughout. A call expression can have an
unknown target. Structural `synapse_inspect(mode="path")` follows only
[exact or scoped calls](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/navigation/test_call_path.py#L70-L86).
Check `coverage.scope` for `indexed-exact-scoped-calls` and
`coverage.limits_hit` for search limits. A missing path leaves reachability open.

## Opening source

For any indexed declaration, take its handle from `synapse_orient` and pass
it to `synapse_inspect` with `focus="source"`. To read a known use, pass
the containing symbol alone with `line` and omit focus. Check
[`window_rejected` and omitted lines](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/navigation/test_inspect_line_window.py#L40-L107).
The window shows the use even when its destination is unknown.

A language tool can also supply a destination directly. This is an
[internal lookup](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/navigation/inspection.py).
In the [Rust location test](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/semantics/test_rust_scip.py#L84-L100),
Synapse opens the declaration with `unverified-site` and leaves the path
unchanged. A call also needs a [matching indexed site and owner](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/semantics/test_rust_scip.py#L102-L135).

## Verified paths in 0.9.6

Verification ships as an experimental option. The host must
[trust the exact project root and supply local tools](installation.md#verified-paths-in-trusted-projects).
Only grant trust where running project analysis is safe. Without an
[eligible project](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/watch/project.py),
navigation stays structural. For a root with both Go and TypeScript,
[approve both manifests](installation.md#go-and-typescript-in-one-server)
to verify calls within each build independently.

| Language | Selected build and verifier | Tested boundary |
| --- | --- | --- |
| C# | [Roslyn](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/watch/project.py) | [One restored SDK project and a matching helper](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/watch/test_project.py#L428-L501) |
| Go | [Go module with go/packages](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/watch/project.py) | [An interface declaration supplies no call edge](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/semantics/test_go.py#L78-L88) |
| Python | [Pyright with pyrightconfig.json](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/watch/project.py) | [A method can be the caller without being a supported destination](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/semantics/test_pyright.py#L255-L284) |
| Rust | [Cargo with rust-analyzer](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/watch/project.py) | [A unique root and a lockfile are required](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/watch/test_project.py#L281-L312) |
| TypeScript and TSX | [TypeScript compiler with tsconfig.json](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/watch/project.py) | [TS and TSX](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/watch/typescript.py) can share a project. [Local JS or JSX prevents selection](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/watch/test_project.py#L542-L622) |

Look for `coverage.scope` equal to `verified-backend-calls` in a path
response. `unavailable` or `stale` leaves the route unknown.
[`outside-build`](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/navigation/test_backend_path.py#L109-L169)
means the selected build excludes a requested file. Ordinary source reads
remain structural. See the [MCP tool reference](tools.md) for examples.

## Explicit JVM monitors

Hosts embedding the Python server can pass approved monitors to
`run(..., approved_monitors=...)`. The CLI does not select these monitors.
Each needs a trusted root, local tools and independently approved inputs.

- [Java](https://github.com/Locker-Room-Tools/synapse/blob/main/backends/java/README.md)
  accepts explicit javac inputs or one completed Gradle JavaCompile export.
  Synapse does not run Gradle. Rebuild and approve the Java helper for
  explicit release levels or duplicate class checks on direct inputs.
  Python hosts can also [resolve a fixed Java call by position](https://github.com/Locker-Room-Tools/synapse/blob/main/backends/java/README.md#go-to-a-fixed-call-target-from-an-embedding-host)
  using a current approved javac snapshot.
- [Kotlin](https://github.com/Locker-Room-Tools/synapse/blob/main/backends/kotlin/README.md)
  verifies direct calls from up to eight Kotlin files to supported static
  methods in up to eight Java classes across up to two approved JARs.
  Joint compilation requires a rebuilt, approved Kotlin helper. The Kotlin
  monitor owns both languages. Use it separately from the Java monitor.
  Python hosts can [look up a Java target by position](https://github.com/Locker-Room-Tools/synapse/blob/main/backends/kotlin/README.md#look-up-a-java-target-from-kotlin)
  from a top-level Kotlin function using a current approved kotlinc snapshot.

PHP and Swift retain structural navigation only.
