---
title: Language support
description: Choose structural navigation, saved call definitions or verified call paths.
---
# Language support

Synapse recognizes **68 languages and syntax variants**.
Eight identify calls structurally. A trusted compiler can sometimes
verify a path even when structural inspection shows no calls.

| What you need | How to get it |
| --- | --- |
| Open a declaration or read a use | [Source by handle or line](#opening-source) |
| Resolve a Go, C#, Python, Rust, TypeScript, TSX or checked JavaScript call | [Definition by position](tools.md#opening-a-verified-call-by-position) with the active project backend |
| Resolve a Kotlin overload | [Top-level Kotlin definition](tools.md#opening-a-saved-kotlin-definition) with kotlinc |
| Open a C or C++ function in a sibling header | [clangd header definitions](#clangd-header-definitions) |
| Open a Dart call through an import prefix | [Dart SDK definitions](#dart-saved-file-definitions) |
| Open a Lua dot-call target | [LuaLS definitions](#lua-saved-file-definitions) |
| Resolve a PHP static method | [PHP definition lookup](#php-saved-file-definitions) with PHPantom |
| Resolve a saved Swift identifier | [Swift definition lookup](#swift-saved-file-definitions) with SourceKit-LSP |
| Find incoming or outgoing calls | [Eight structural entries](#structural-navigation) |
| Check a proposed call chain | [Five CLI verifier families](#verified-paths), [explicit Java CLI setup](#java-cli-setup) or [JVM hosts](#explicit-jvm-monitors) |
| Find a fixed Java target without a candidate handle | [Java definition by position](#java-cli-setup) or [Java or Kotlin position lookup](#explicit-jvm-monitors) from a Python host |

## Structural navigation

C# ships with its parser. Run `synapse grammars install` for the other
grammars. Indexing never downloads them. Check the [file detection tests](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/languages/test_registry.py#L41-L153)
for extensions and special cases such as Angular component templates.

| Languages | What can appear in callers and callees | Evidence |
| --- | --- | --- |
| C#, JavaScript, TypeScript, TSX | Invocations and object creation | [C# tests](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/navigation/test_call_semantics.py#L98-L145), [JS and TS tests](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/navigation/test_call_semantics.py#L294-L336), [TSX registry](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/languages/registry.py#L483-L490) |
| C, Go, Python, Rust | Invocations only | [C](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/languages/registry.py#L292-L298), [Go](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/languages/registry.py#L377-L384), [Python](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/languages/registry.py#L425-L433), [Rust](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/languages/registry.py#L444-L452) |
| All other 60 [registry entries](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/languages/registry.py#L277-L506), including C++, Java, Kotlin, PHP, Ruby and Swift | No call kinds. Captured references stay in `refs_in` and `refs_out`. | [Default call kinds](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/languages/registry.py#L126-L136), [reference query test](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/languages/test_queries.py#L56-L59) |

An indexed declaration gives you a handle for its source. A reference
can point to that declaration without calling it, for example when it
names a type. Check `coverage.extraction[].call_kinds` before interpreting
an empty call list. Reference extraction is partial throughout. A call
expression can have an unknown target. Structural `synapse_inspect(mode="path")` follows only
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

## Verified paths

To check a route, pass the caller and target handles in order to
`synapse_inspect` with `mode="path"`. An optional middle handle constrains
the route. The CLI discovers five experimental verifier families.
The host must
[trust the exact project root and supply local tools](installation.md#verified-paths-in-trusted-projects).
Only grant trust where running project analysis is safe. Without an
[eligible project](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/watch/project.py),
navigation stays structural. In a trusted mixed workspace,
[select projects by manifest](installation.md#select-projects-by-manifest)
to verify calls within each build independently.

| Language | Selected build and verifier | Tested boundary |
| --- | --- | --- |
| C# | [Roslyn](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/watch/project.py) | [One restored SDK entry project and a matching helper](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/watch/test_project.py#L428-L501). [Direct calls into a referenced library](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/cli/test_project_definitions.py) can cross project boundaries within the root. Select a nested entry with `--approve-manifest Api/Api.csproj`. |
| Go | [Go module with go/packages](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/watch/project.py) | [An interface declaration supplies no call edge](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/semantics/test_go.py#L78-L88) |
| Python | [Pyright with pyrightconfig.json](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/watch/project.py) | [A method can be the caller without being a supported destination](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/semantics/test_pyright.py#L255-L284) |
| Rust | [Cargo with rust-analyzer](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/watch/project.py) | [A unique root and a lockfile are required](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/watch/test_project.py#L281-L312) |
| TypeScript, TSX and checked JavaScript | [TypeScript compiler with tsconfig.json or jsconfig.json](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/watch/project.py) | [TS and TSX](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/watch/typescript.py) can share a project. [Local .js files require allowJs and checkJs](installation.md#checked-javascript). JSX files prevent selection. |

A verified route needs both `status="found"` and
`coverage.scope="verified-backend-calls"`. Check `coverage.provider`.
With `coverage.reason="pending"`, retry after analysis. Treat `stale`
or `unavailable` as unknown. Even `not-found` covers only the searched
calls in that build.
[`outside-build`](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/navigation/test_backend_path.py#L109-L169)
means the selected build excludes a requested file. Ordinary source reads
remain structural. See the [MCP tool reference](tools.md) for examples.

## Explicit JVM monitors

For mixed Java/Kotlin and multi-module Kotlin builds, use
[`synapse backend install kotlin --project .`](installation.md#install-for-a-gradle-or-maven-project)
at the trusted build root. Both CLI and MCP definition lookup can cross
module boundaries for static Java methods and top-level Kotlin functions.

For self-contained Java or Kotlin code, try [automatic JVM setup](installation.md#source-only-jvm-projects)
first. The options below are for explicit sessions.

For [Kotlin definitions](../backends/kotlin/README.md#kotlin-definitions),
select up to 8 MiB of Kotlin files with repeated `--kotlin-source`. This
uses the compiler plugin without a Java target archive.

The [Kotlin CLI](../backends/kotlin/README.md#cli-setup) verifies calls from
one Kotlin file to static Java methods in one approved source and JAR.
Use `synapse backend install kotlin` on POSIX and pass the approved inputs
to `synapse serve`. The larger builds below require a Python host.

A Python host can pass a monitor to
[`run(..., approved_monitors=...)`](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/mcp/server.py).
It must grant the exact canonical root with `SYNAPSE_TRUSTED_WORKSPACE`
and approve local tools and build inputs independently. The CLI offers a separate
[JVM project setup](installation.md#install-for-a-gradle-or-maven-project) for trusted Gradle and Maven projects.

- [Java](https://github.com/Locker-Room-Tools/synapse/blob/main/backends/java/README.md)
  accepts explicit javac inputs or one completed Gradle JavaCompile export.
  The explicit monitor never runs Gradle. A fixed method such as a static method
  can supply a path. A potentially virtual call can identify a declaration
  without proving a call edge.
- [Kotlin](https://github.com/Locker-Room-Tools/synapse/blob/main/backends/kotlin/README.md)
  covers direct calls from top-level Kotlin functions to supported static
  Java methods. Approve up to eight Kotlin files, eight Java target files
  and two target JARs. The monitor owns both languages. Use it separately
  from the Java monitor. Kotlin-to-Kotlin paths are outside its scope.

For a fixed Java method, a host with a current snapshot can look up the
target from the caller handle, line and first UTF-8 byte column of the
invoked name (both one-based). Use the
[javac](https://github.com/Locker-Room-Tools/synapse/blob/main/backends/java/README.md#go-to-a-fixed-call-target-from-an-embedding-host)
or [kotlinc](https://github.com/Locker-Room-Tools/synapse/blob/main/backends/kotlin/README.md#look-up-a-java-target-from-kotlin)
entry point for that snapshot. A `gap` leaves the target unresolved.

## Java CLI setup

Follow the [Java backend guide](../backends/java/README.md#verify-a-java-call-from-the-cli)
to install the Java grammar and grant access to one workspace. Set
`JAVA_HOME` to a trusted full JDK and run `synapse backend install java`
to build the bundled helper offline. The installer checks the javac helper
protocol before replacing the installed class. The server finds the installed helper and uses
`JAVA_HOME` unless you override the paths. Select one compilation using
repeated `--java-source` options or one `--java-source-dir src`. Restart
to pick up new files. The CLI setup excludes external classpaths and
build tools.

With an approved javac monitor, use [`mode="definition"`](tools.md#opening-a-saved-java-definition)
to find a fixed method from the caller and the invoked name's position.
Use `mode="path"` to verify a proposed destination instead.

In the guide's example, check the path from `quote` to `pick(int)`.
Expect a verified hop from `javac`. The `pick(Byte)` overload returns
`not-found`. Without trust or with a missing helper, the scope returns
to `indexed-exact-scoped-calls` and you can still inspect the caller.

Separately, a Python host can [enable inline javac evidence](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/mcp/test_profiles.py#L175-L202)
for a single Java caller. An ordinary inspection can then include two
verified targets in `javac_calls`. If either target cannot be verified
or the pair exceeds the budget, inspection keeps its structural response.

## clangd header definitions

On POSIX, use a trusted external clangd executable and a saved source
file with direct calls such as `price(n)`. From a trusted project root,
check `synapse backend list c --workspace .` or use `cpp` for C++.
Supply the absolute, resolved executable path outside the workspace.

```sh
SYNAPSE_TRUSTED_WORKSPACE="$(pwd -P)" synapse serve --workspace . \
  --clangd /usr/bin/clangd --clang-source src/order.c --clang-source src/rates.h
```

Approve one `.c` file with sibling `.h` files or one `.cpp` with sibling
`.hpp` files. Use workspace-relative paths with simple names containing
letters, digits, underscores or hyphens. The limit is eight regular UTF-8
files and 4 MiB total. Links are rejected.

Synapse runs clangd on temporary copies with standard includes disabled.
It ignores project build settings and compilation databases. Use literal
sibling includes such as `#include "rates.h"`. Basic header guards and
`#pragma once` are supported. System includes, macro calls, qualified
calls and definitions in another translation unit are outside this scope.

Use [definition mode](tools.md#opening-a-clangd-header-definition) on
the caller. Approve all included headers, including indirect includes.
Restart after changing approved files or their selection. Without the
exact trust grant or a usable configuration, structural navigation remains
available.

## Dart saved-file definitions

On POSIX, install the grammars with `synapse grammars install` and check
`synapse backend list dart`. Use a local Dart SDK (tested with 3.14.5).
From a trusted workspace root, supply the absolute path to the real
`dart` executable outside the workspace.

```sh
SYNAPSE_TRUSTED_WORKSPACE="$(pwd -P)" synapse serve --workspace "$(pwd -P)" \
  --dart /opt/dart-sdk/bin/dart \
  --dart-source main.dart --dart-source rates.dart --dart-source other.dart
```

For example, save this in `main.dart` with `int price() => 7;` in
`rates.dart` and `int price() => 5;` in `other.dart`.

```dart
import 'rates.dart' as api;
int total() => api.price();
```

[Inspect the call](tools.md#opening-a-dart-definition) to open the function
in `rates.dart`. Change the import to `other.dart`, save and restart the
server to follow the new target. If the index is still catching up, retry
after the watcher updates it.

Only the approved files are copied to a temporary directory. Choose up to
eight UTF-8 files in the workspace root (4 MiB total). Use ASCII letters,
digits, underscores or hyphens before `.dart`. Use simple sibling imports
or SDK imports such as `dart:math`. Package imports, parts, exports,
conditional imports and Flutter projects are outside this scope. Invalid
inputs leave structural navigation available. No pub commands run.

## Lua saved-file definitions

On POSIX, run `synapse grammars install` and provide an external
Lua Language Server (tested with LuaLS 3.19.4). Check the parser and
PATH with `synapse backend list lua`. For a project you trust, run
the following from its root using the real absolute path to the executable.

```sh
SYNAPSE_TRUSTED_WORKSPACE="$(pwd -P)" synapse serve --workspace "$(pwd -P)" \
  --lua-ls /opt/luals/bin/lua-language-server \
  --lua-source cli/order.lua --lua-source rates.lua
```

To print a Codex entry instead of starting the server, run this from
the same trusted root using the Python environment your client will use.

```sh
SYNAPSE_TRUSTED_WORKSPACE="$(pwd -P)" synapse backend list lua \
  --workspace "$(pwd -P)" --mcp-config codex \
  --lua-ls /opt/luals/bin/lua-language-server \
  --lua-source cli/order.lua --lua-source rates.lua
```

The preview checks the executable path and grammar and reads the selected
files without starting LuaLS or changing client settings. Review the entry
and merge it into the client configuration. Set `SYNAPSE_TRUSTED_WORKSPACE`
separately in the host. The printed entry contains no trust grant.

Approve up to eight UTF-8 files (4 MiB total) relative to the workspace
root. Use `/` between directories. Each directory and the filename before
`.lua` may contain ASCII letters, digits, underscores and hyphens.
Synapse preserves these paths in a temporary project. Approving
`cli/order.lua` excludes its siblings unless you list them separately.
Absolute paths, `.` and `..` components and symlinks are rejected.
Include modules needed by the lookup. Project configuration and custom
module paths are omitted. Restart the server after changing the inputs.

Use [definition mode](tools.md#opening-a-lua-definition) on a saved
dot call such as `rates.price(n)` to open a matching declaration such as
`function M.price(n)`. Colon calls, dynamic keys and Luau are outside
this scope. LuaLS reports a static target within the approved files.
Runtime table mutations can change what runs. Without approval the server
keeps structural navigation.

## PHP saved-file definitions

On POSIX, install the PHP grammar with `synapse grammars install` and
provide a trusted PHPantom executable outside the project (tested with
1.1.0). Run `synapse backend list php` to check the grammar and PATH.
Pass the absolute executable path even if the command finds it.

For example, use a root `composer.json` with
`{"autoload":{"psr-4":{"App\\":"src/"}}}`. Put classes `App\Order` and
`App\Rates` in the matching files. From the trusted project root, run

```sh
SYNAPSE_TRUSTED_WORKSPACE="$(pwd -P)" synapse serve --workspace "$(pwd -P)" \
  --phpantom /opt/tools/phpantom_lsp \
  --php-source-dir src
```

The directory option approves every direct `.php` file in one
workspace-relative PSR-4 folder. It skips nested folders and other
extensions. The scan accepts up to 256 directory entries and rejects
links to PHP files, linked path components and `vendor` directories.
Adding or removing a direct PHP file invalidates the saved selection.
Review the directory before restarting the server.

For a narrower selection or files in different directories, replace
`--php-source-dir src` with `--php-source src/Order.php --php-source src/Rates.php`.
Use only one selection method.

Approve one to eight saved UTF-8 class files, including the caller and
target (4 MiB total). Use one PSR-4 prefix and one relative directory
ending in `/` as the only autoload rule. Each file must declare one
matching namespace and class. Synapse gives PHPantom a temporary copy
of these files and the mapping. It does not run Composer, load scripts
or discover dependencies in `vendor`.

Use [definition mode](tools.md#opening-a-saved-php-definition) for a
static method name. Restart the server after changing approved files or
the manifest. Missing trust, invalid inputs or an absent executable at
startup leave structural navigation available without definition mode.

## Swift saved-file definitions

Follow the [Swift backend guide](../backends/swift/README.md) to grant
access to a single flat SwiftPM package. Pass `--swift-sourcekit-lsp [PATH]`
and `--workspace DIR` to `synapse serve`, or configure a Python host. Use the Swift grammar and the
guide's restricted manifest with no dependencies. Save and index the
files first. Unsaved buffers are invisible.

If the host advertises [`mode="definition"`](tools.md#opening-a-saved-swift-definition),
pass one containing symbol and the identifier's one-based line and UTF-8
byte column. Follow `definition.h` to open the declaration. On
`definition_rejected`, inspect the saved source instead. This lookup
adds no calls or paths. Ordinary Swift navigation stays structural.
