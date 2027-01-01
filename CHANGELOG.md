# Changelog

All notable changes to this project are documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.49.0] - 2027-01-01

### Fixed

- When a fresh server offers structural navigation, `synapse doctor` respects
  saved workspace trust and session overrides. For a single recognized root
  manifest it suggests the relevant backend prerequisite check.
- `synapse doctor` now reports shared watcher conflicts and recovery steps
  in text and JSON when the MCP server exits before initialization.
- Failed backend installs suggest a provider-specific check for the current
  installation before retrying.

## [0.48.0] - 2027-01-01

### Added

- `synapse backend install java --project .` and `synapse backend install kotlin --project .`
  run a trusted Gradle or Maven build offline and save compiler inputs.
  Java can follow fixed calls across modules, including Java 8 source mode.
  The Kotlin installer covers multi-module Kotlin/JVM builds and direct
  calls between top-level Kotlin functions and static Java methods in
  either direction. Java callers can also open top-level Kotlin extension
  functions through their generated static methods. Plain helper installation
  runs no project code.
- On POSIX, install the Java or Kotlin helper and trust a source-only project
  to use CLI and plugin definitions. Synapse rechecks the source set and
  recognizes minimal dependency-free Java Gradle and Maven projects without
  running either build tool. Kotlin-only analysis now allows
  up to 8 MiB of sources instead of eight files.

### Changed

- After a saved edit in a multi-module Kotlin/JVM or mixed build, the
  running server or shared CLI watcher can reuse compilation outputs from
  unaffected modules. Synapse still rechecks definitions against current sources.
- `backend list --workspace DIR` recognizes saved trust and reports missing
  tools and helpers before recommending workspace approval.
- Setup preview reports missing or linked Rust lockfiles and points to Java
  and Kotlin setup. Kotlin setup stops suggesting a rebuild when
  the plugin file is present.

## [0.47.0] - 2026-12-31

### Added

- Install TypeScript 6.0.3 or Pyright 1.1.414 with
  `synapse backend install typescript` or `synapse backend install python`.
  Synapse verifies the pinned npm archive before running the existing helper
  checks. Use `--package DIR` for offline setup and grant workspace trust separately.

## [0.46.0] - 2026-12-30

### Added

- Use `synapse orient` and `synapse inspect` directly from a shell. Filter
  named JSON fields, pipe handles into `synapse inspect -` and follow a
  saved source line with `--line`. Both commands reuse the local index.
- Resolve a saved call with `synapse inspect HANDLE --definition LINE:COLUMN`
  in an approved project. Copy the byte column from `window.calls` and check
  the provider or the reason Synapse could not verify the destination.

## [0.45.0] - 2026-12-30

### Added

- Inspecting a line can now show up to eight indexed call names and one-based UTF-8
  byte columns in `window.calls`. Reuse a column for a definition lookup
  without counting bytes by hand.

### Changed

- When Roslyn is already analyzing a trusted C# project, a definition
  request by line and column can wait up to five seconds for that result.
  Ordinary inspection stays available during the wait.

## [0.44.0] - 2026-12-29

### Added

- On Windows x64, install the Go 1.26.2 or .NET 11 release helper with
  `synapse backend install go` or `synapse backend install csharp`.
  Synapse verifies the selected helper against the installed package before use.
- On Windows, use `synapse trust .`, `synapse trust status .` and
  `synapse trust revoke .` to manage a saved approval for the exact local
  NTFS workspace. Restart the MCP server to apply changes. Explicit session
  approval still takes precedence.

## [0.43.0] - 2026-12-29

### Added

- On Linux x86_64, install the Go 1.26.2 or .NET 11 release helper with
  `synapse backend install go` or `synapse backend install csharp`.
  Each command verifies the selected asset against the installed package
  before use. Project trust remains separate.

## [0.42.0] - 2026-12-29

### Added

- On macOS arm64, install the Go 1.26.2 or .NET 11 helper with
  `synapse backend install go` or `synapse backend install csharp`.
  Each command downloads one public release asset and verifies its pinned digest.
- Preview Go and C# project choices and prerequisites with
  `synapse backend install --detect`. The preview never installs helpers.
- On POSIX, use `synapse trust .` to allow project tools in one workspace,
  `synapse trust status .` to check the grant and `synapse trust revoke .`
  to remove it. Restart Synapse servers after changing a grant.

## [0.41.0] - 2026-12-29

### Added

- Install trusted local Pyright and rust-analyzer bundles with
  `synapse backend install python --package DIR` and `synapse backend install rust --package DIR`.
- See external server paths and missing host tools with `synapse backend list`.

### Fixed

- A failed switch to a new backend now releases the unused slot so you can retry the update.
- Allow five seconds for the initial rust-analyzer version check after installation.

## [0.40.0] - 2026-12-28

### Added

- Install a trusted local Go helper with `synapse backend install go --helper FILE --sha256 DIGEST`.
- Install a trusted local Roslyn build with `synapse backend install csharp --package DIR`.

### Fixed

- Reinstalling an identical TypeScript package and helper now reuses the active slot.
- Java and Kotlin installers check the built helper protocol before replacing an
  existing installation. Backend inventory identifies missing toolchain components.

## [0.39.0] - 2026-12-28

### Added

- Inspection now flags malformed symbol handles and explains how to retry
  without losing valid results from the same request.

## [0.38.0] - 2026-12-28

### Added

- Follow a specific C# overload by passing a returned `call_sites` ID to
  ordinary inspection. Two calls on the same line can be selected in source
  order without computing UTF-8 byte columns.

### Fixed

- Ordinary inspection can now show a verified C# overload for a qualified
  call such as `Library.Price(1)` when Roslyn has published the result.

## [0.37.0] - 2026-12-28

### Added

- Ordinary inspection of a single C# method can include the overload selected
  by an already running Roslyn monitor. The optional target uses spare space
  after source and structural evidence have been rendered.

## [0.36.0] - 2026-12-28

### Added

- Select independent Go modules from one repository root with
  `synapse serve --workspace . --approve-manifest alpha/go.mod --approve-manifest beta/go.mod`.
  Verified definitions and paths stay within each selected module.

## [0.35.0] - 2026-12-28

### Added

- Discover nested C# projects with `synapse backend list csharp --workspace .`.
  Use `--project Api/Api.csproj --mcp-config codex` to preview one entry
  while keeping sibling projects inside the workspace.
- Launch a trusted session with `synapse backend start codex --project Api/Api.csproj --trust`.
  The same selection works with Claude Code and OpenCode on an updated server.

## [0.34.0] - 2026-12-28

### Added

- Preview Go, C# or TypeScript setup with `synapse backend start codex`.
  Use `claude-code` or `opencode` for those clients. Add `--trust` to launch
  the client with a workspace grant for that process. Requires an existing
  Synapse integration.

## [0.33.0] - 2026-12-28

### Fixed

- Codex plugin sessions with an exact workspace grant can now use
  `synapse_inspect(mode="definition")` with the same verified call evidence as
  `synapse serve --workspace`. The server instructions describe both lookup modes.
- Inspection hides outdated call and reference line numbers for selected files
  with saved edits. Outgoing evidence is marked as index-only when the source
  has changed or cannot be read.

## [0.32.0] - 2026-12-28

### Changed

- **Breaking:** `synapse_orient` and `synapse_inspect` reject unknown arguments
  instead of silently ignoring them. For example, replace `{"query":"parse"}`
  with `{"terms":["parse"]}` in `synapse_orient`.
- Compact inspection accepts `focus="source"` for one to three symbols.
- Inspection uses spare response space to finish source bodies up to 80 lines
  without removing other evidence. A lone `src.next` accepts `focus="source"`.

## [0.31.0] - 2026-12-28

### Added

- Preview a [LuaLS client configuration](https://synapse.lockertools.org/docs/language-support/#lua-saved-file-definitions)
  with `synapse backend list lua --mcp-config AGENT` in a trusted workspace.
  The preview preserves explicit file approvals without launching LuaLS.

### Changed

- Clarify that `synapse_inspect` compact mode takes one to three symbols.
  Omit `focus`, `line` and source continuation tokens in this mode.

## [0.30.0] - 2026-12-28

### Added

- Follow Lua dot calls across directories with LuaLS. Pass workspace-relative
  files such as `--lua-source cli/order.lua --lua-source rates.lua` to
  `synapse serve`. The eight-file limit and explicit approvals still apply.
  See [LuaLS setup](https://synapse.lockertools.org/docs/language-support/#lua-saved-file-definitions)
  for prerequisites and path restrictions.

## [0.29.0] - 2026-12-28

### Added

- Open a saved Dart function through an import prefix with
  `synapse_inspect` in definition mode. Use `synapse backend list dart` to
  check setup for a trusted POSIX workspace and an external Dart SDK.
  Follow the [Dart setup guide](https://synapse.lockertools.org/docs/language-support/#dart-saved-file-definitions)
  to approve up to eight root-level files. Restart the server after edits.

### Fixed

- Inspect Dart functions and methods with their bodies. Methods no longer
  appear a second time as standalone functions.

## [0.28.0] - 2026-12-28

### Added

- Open saved Lua dot-call definitions with an explicitly configured LuaLS
  server on POSIX. Use [LuaLS setup](https://synapse.lockertools.org/docs/language-support/#lua-saved-file-definitions)
  to approve up to eight root-level files in a trusted workspace. Run
  `synapse backend list lua` to check prerequisites. Use `synapse_inspect`
  with `mode="definition"` at the call site to open the selected method.

## [0.27.0] - 2026-12-28

### Changed

- Quick start now offers a copyable first query and links to verification
  troubleshooting. The site skips new client registration on CLI upgrades.
- The [installation guide](https://synapse.lockertools.org/docs/installation/#missing-or-wrong-definition)
  explains how to narrow duplicate names and recover missing definitions
  after correcting ignore rules.

### Fixed

- Links in historical release notes now respect the site deployment path.

## [0.26.0] - 2026-12-28

### Added

- Use `--workspace DIR --mcp-config AGENT` with `synapse backend install typescript`
  to generate a client configuration for TypeScript or checked JavaScript
  after installing a trusted local package. The installer rejects overlapping
  project and helper directories before running the compiler. Client settings
  and workspace trust stay unchanged.

### Changed

- The troubleshooting guide now shows how to verify a call in the running
  client and recover when semantic evidence is unavailable.

## [0.25.0] - 2026-12-28

### Added

- `synapse backend list [LANG] --workspace DIR` now suggests a next step for
  C#, Go, Python, Rust and TypeScript projects, including how to verify a
  saved call after passive file checks.

### Changed

- The quickstart now begins with a definition and a use. Go and Java
  examples explain how to interpret an empty caller list.

## [0.24.0] - 2026-12-28

### Added

- Preview a workspace MCP configuration without writing settings or granting trust.
  Run `synapse backend list --workspace . --mcp-config AGENT`. A language filter
  limits suggestions and generated approvals to the selected backend family.

### Fixed

- Codex TOML configurations preserve workspace paths containing non-BMP characters such as emoji.

## [0.23.0] - 2026-12-27

### Added

- Select Go, Rust, TypeScript or JavaScript, Python and C# projects together
  with repeated `serve --approve-manifest` options in one trusted workspace.
  Each backend verifies calls independently within its own project.

## [0.22.0] - 2026-12-27

### Added

- Verify Rust and TypeScript calls in the same trusted workspace with
  `--approve-manifest Cargo.toml --approve-manifest tsconfig.json`.

## [0.21.0] - 2026-12-27

### Added

- Follow a direct TypeScript call into one referenced composite library
  before or after a build. Reinstall the TypeScript helper and restart
  the server to use the saved source even when declarations are stale.

## [0.20.0] - 2026-12-27

### Added

- Follow calls between sibling Go modules with an updated Go helper
  and `serve --workspace DIR --approve-manifest go.work`.

## [0.19.0] - 2026-12-27

### Added

- Follow a saved direct C or C++ function call into an approved sibling
  header with clangd on POSIX. Use `serve --clangd PATH` and repeat
  `--clang-source FILE` for the caller and headers.

## [0.18.0] - 2026-12-27

### Added

- Check the workspace root, trust setting and manifest selection with
  `synapse backend list [LANGUAGE] --workspace DIR` without starting an analyzer.
- Approve one PHP source directory with `serve --php-source-dir DIR`.
  Only direct PSR-4 class files are included. Repeated `--php-source`
  flags remain available for individual files.

## [0.17.0] - 2026-12-27

### Added

- Follow direct calls from named top-level functions to top-level `const`
  arrows in TypeScript and checked JavaScript with `inspect` definition.
  Reinstall the TypeScript helper and restart the server to enable this.
- Open a class method selected by the TypeScript compiler in TS and
  checked JavaScript. The definition reports `role="declaration"` and
  makes no claim about runtime dispatch.

## [0.16.0] - 2026-12-27

### Added

- Select a restored C# entry project with `synapse serve --workspace DIR
  --approve-manifest Api/Api.csproj`. In a trusted root, Roslyn can verify
  a direct call from the API to a sibling library through `ProjectReference`.

### Changed

- Quick Install now includes the native OpenCode plugin and explains when
  to keep an existing CLI connection. The OpenCode archive pins Synapse 0.15.0.

## [0.15.0] - 2026-12-27

### Added

- Follow direct calls between named top-level JavaScript functions with
  `synapse_inspect` in definition or path mode. Trusted projects need the
  updated TypeScript helper and a root `jsconfig.json` with `checkJs` or
  a `tsconfig.json` with both `allowJs` and `checkJs`. Run `synapse backend list javascript` for setup.

### Fixed

- `synapse doctor` and project setup now report a failed `mcp_call` when
  `synapse_orient` returns a tool error or an invalid orientation response.
- Doctor probes and detached workspace watchers ignore inherited `PYTHONPATH`
  so a local `synapse.py` cannot shadow the installed package through it.
- The CLI quickstart checks user-scoped settings after global installation.

## [0.14.0] - 2026-12-27

### Added

- Use `synapse_inspect(symbols=[handle], mode="compact")` to check one symbol's
  source and one-hop relations without its hierarchy, siblings or class peers.

## [0.13.0] - 2026-12-27

### Added

- Open a saved Go, C#, Python, Rust, TypeScript or TSX call target with
  `synapse_inspect` in definition mode. Use the caller handle and the one-based line and
  UTF-8 byte column of the call in a trusted workspace.

## [0.12.0] - 2026-12-27

### Added

- Resolve a saved PHP static method call with PHPantom and
  `synapse_inspect` in definition mode. Use `synapse backend list php`
  for setup and explicitly approve the PSR-4 class files on POSIX.

## [0.11.0] - 2026-12-27

### Added

- Select up to eight saved Kotlin files with `--kotlin-source` to resolve
  direct calls between top-level functions through `synapse_inspect`
  with `mode="definition"`. Kotlin chooses the overload without a Java target JAR.
- On POSIX, `synapse backend install kotlin` builds the compiler plugin
  offline. Use explicit Kotlin and Java inputs with `synapse serve` to
  verify calls from top-level Kotlin functions to static Java methods.

Both modes require a trusted workspace, a local JDK and Kotlin distribution.
They use explicit files on POSIX. Gradle and Android project discovery
are outside this release.

### Changed

- Codex and Claude Code plugins 0.9.19 pin the Synapse 0.11.0 wheel.

## [0.10.1] - 2026-12-27

### Added

- `synapse backend install typescript --package DIR` installs the bundled
  helper with a trusted local TypeScript 6.0.3 package and checks a TSX call
  before selecting it. Requires Node.js.
- `synapse backend list LANGUAGE` shows setup and query support for one language.
  The inventory now correctly lists Java definitions as available through MCP.
- The native OpenCode plugin `@locker-room-tools/synapse-opencode` registers the local Synapse MCP server and code navigation skill. See the [installation guide](plugins/opencode/README.md).

### Changed

- Codex and Claude Code plugins 0.9.18 pin the Synapse 0.10.1 wheel.

## [0.10.0] - 2026-12-27

### Added

- Run `synapse backend list` to check grammar and tool availability,
  activation requirements and supported queries without starting analyzers.
- Use `synapse_inspect(mode="definition")` with a caller and saved position
  for fixed Java method calls or Swift references. No target handle is required.
- Verify Java call paths from the CLI in a trusted project. Set `JAVA_HOME`
  and run `synapse backend install java` to compile the bundled helper
  offline. The server discovers the installed helper and JDK. Select files with `--java-source` or a directory with
  `--java-source-dir`. Restart the server to refresh directory membership.
- Enable saved Swift definitions with SourceKit-LSP on PATH or an explicit path.
  Start `synapse serve` with `--workspace` and `--swift-sourcekit-lsp` and
  grant the exact workspace through `SYNAPSE_TRUSTED_WORKSPACE`. The pilot
  supports one flat SwiftPM target without dependencies. Unsaved editor
  buffers are outside its scope.
- Python hosts can opt into a pair of verified javac targets in an ordinary
  inspection. If either target cannot be verified or the pair exceeds the
  response budget, the structural reply is preserved.

### Changed

- The language guide distinguishes structural calls, definitions and
  verified paths. Both default MCP tools remain available without a compiler.
- Codex and Claude Code plugins 0.9.17 pin the Synapse 0.10.0 wheel.

## [0.9.8] - 2026-12-27

### Added

- Ordinary and compact `synapse_inspect` replies now report
  `coverage.relations_index_only = "pending"` while the watcher applies
  detected changes. All stored relations may change, including empty
  caller lists. Edits can precede detection. Restart older watchers
  after upgrading to enable the warning.

### Changed

- The architecture guide explains how to follow a call, interpret
  coverage and choose between structural and verified navigation.
- The Codex and Claude Code plugins advance to 0.9.16 and pin Synapse 0.9.8.

## [0.9.7] - 2026-12-26

### Added

- Python hosts can use `inspect_kotlin_java_call_target` to resolve a direct
  static Java call from a top-level Kotlin function. Supply a trusted kotlinc
  snapshot, the caller handle and a one-based UTF-8 byte position. The result
  contains bounded source or an explicit gap. Class members and dynamic
  dispatch remain outside this lookup.

### Changed

- Java and Kotlin hosts share the checks for caller identity and stale
  evidence. The Java API, CLI and MCP tools keep their existing behavior.
- The Codex and Claude Code plugins advance to 0.9.15 and pin Synapse 0.9.7.

## [0.9.6] - 2026-12-26

### Added

- Python hosts embedding Synapse can use `inspect_java_call_target` to
  resolve a fixed call inside a Java method from its caller handle and
  one-based UTF-8 byte position. The host supplies a current, explicitly
  trusted javac snapshot. The lookup returns bounded source or an explicit
  gap without starting an analyzer. CLI and MCP behavior is unchanged.

### Changed

- Language registration now declares each ID once. All 68 language and
  syntax entries retain their existing settings.
- The Codex and Claude Code plugins advance to 0.9.14 and pin Synapse 0.9.6.

## [0.9.5] - 2026-12-26

### Added

- The experimental Kotlin monitor can verify calls to interdependent
  Java classes across up to two approved JARs. Hosts can supply ordered
  dependencies and separate compiler settings for each build.
- The Java monitor accepts an explicit Gradle release level matching
  the trusted JDK, source and target. This also enables verification
  with [restricted multi-release JARs](https://github.com/Locker-Room-Tools/synapse/blob/v0.9.5/backends/java/README.md#approved-gradle-archives).

### Changed

- Gradle monitors spend less time walking the source tree on repeat
  checks while retaining content and freshness checks.
- **Breaking:** Gradle exports with duplicate class entries in a single
  JAR are rejected. The rebuilt Java helper also rejects these entries
  for direct inputs. The previous helper can still accept them.
- Updating the Python package leaves external helpers unchanged.
  [Rebuild and approve the Java helper](https://github.com/Locker-Room-Tools/synapse/blob/v0.9.5/backends/java/README.md#upgrading-from-v094)
  for direct duplicate checks or explicit release levels. Rebuild and
  approve the [Kotlin helper](https://github.com/Locker-Room-Tools/synapse/blob/v0.9.5/backends/kotlin/README.md) for joint compilation
  or two target JARs. Recreate the monitors after upgrading.
- The Codex and Claude Code plugins advance to 0.9.13 and pin Synapse 0.9.5.

### Fixed

- Source archives exclude generated release notes, local site dependencies,
  caches and build output.

## [0.9.4] - 2026-12-26

### Fixed

- TypeScript project discovery now reports `pending` during initial analysis
  and retries. Actual analysis failures still report `analysis-failed`.
- Synapse recognizes installed grammar binaries with alternate names,
  including Nushell's `nu`, so it can reuse them during indexing.

### Changed

- Source distributions exclude research files, the private OpenCode plugin
  and its workflows.
- The Codex and Claude plugins advance to 0.9.12 and pin Synapse 0.9.4.

## [0.9.3] - 2026-12-25

Synapse now explains why verification is unavailable. Embedding hosts
can also opt into experimental Java and Kotlin call verification.
The default MCP tools and project selection stay unchanged.

### Added

- `synapse doctor` explains why its session uses structural navigation.
  With both Go and TypeScript approved, the server reports unavailable
  analyzers on stderr without changing MCP responses.
- Hosts can supply a trusted javac monitor with ordered class-only JARs
  or approve one Gradle JavaCompile export. Synapse never runs Gradle.
  Build the Java helper from this release.
- The Kotlin monitor checks calls from up to eight Kotlin files to
  supported static methods in up to eight independently reproducible
  Java classes in one approved JAR. Both JVM monitors require explicit
  setup by the embedding host.

### Fixed

- A verified call can now identify a function without a grammar name
  field when the index query matches its declaration and name exactly.
  Kotlin accepts multiple spaces or tabs after `fun`.
- The doctor probe no longer adds the workspace to Python's import path
  through its working directory.

### Changed

- Codex and Claude Code plugins 0.9.11 pin the Synapse 0.9.3 wheel.

## [0.9.2] - 2026-12-24

One Synapse server can now verify calls in both Go and TypeScript
under the same trusted root. Each path still belongs to one build.

### Added

- Set `SYNAPSE_TRUSTED_WORKSPACE` to the canonical root and pass
  `--approve-manifest go.mod --approve-manifest tsconfig.json` to
  `synapse serve` to enable both providers. Without explicit approval,
  roots with multiple recognized manifests stay structural.
- Each provider tracks its own build. If one fails, the other can still
  verify calls. Paths crossing builds return `unavailable`. The two MCP
  tools and their arguments are unchanged.
- Added a language support matrix, provider setup and troubleshooting
  guides, and architecture decision records.

### Changed

- Codex and Claude Code plugins 0.9.10 pin the Synapse 0.9.2 wheel.

## [0.9.1] - 2026-12-23

Synapse now withdraws verified C# paths when it cannot track the build
inputs that select an overload. Structural navigation remains available.

### Fixed

- **Breaking:** Verified C# paths require the matching Roslyn project
  helper with protocol `synapse-roslyn/2`. Update the complete helper
  directory and restart the server. Older helpers leave navigation
  structural. Synapse now withholds paths for untracked explicit imports
  and unsupported MSBuild existence checks that could leave stale paths
  after a build input changed.
- When a backend path search finds no route and encounters stale index
  entries, inspection reports `stale` so clients can retry after refresh.
- Unavailable backend paths can report `pending`, `unsupported-inputs`
  or `analysis-failed` in `coverage.reason` without exposing diagnostics.
- The Codex and Claude Code plugins now pin Synapse 0.9.1 in plugin
  version 0.9.9 and retain the Pixel icon added in 0.9.8.

## [0.9.0] - 2026-12-22

Install Synapse as a Codex or Claude Code plugin, or keep your existing CLI setup. In trusted projects, Synapse can now use local language tools to verify call paths. The two default MCP tools stay the same.

### Upgrading from 0.8.0

- **Breaking:** Global installation no longer overwrites dedicated instruction
  files automatically. Preview changes with `synapse install <agent> --dry-run`.
  Save local edits before using `--force`. Shared instruction blocks with
  unrecognized content still require manual review, even with `--force`.
- **CLI users** can keep their existing connections. For a uv tool installation,
  run `uv tool upgrade locker-room-tools-synapse-mcp`, then
  `synapse grammars install`. Restart your clients after the upgrade.
- **Several active projects on macOS or Linux?** Close all MCP clients first.
  After upgrading, run `synapse watch stop --workspace PATH` for each active
  project before reopening clients. Old shared sessions can survive client
  shutdown and block startup. The first query rebuilds older indexes once.
  See the [upgrade guide](https://synapse.lockertools.org/docs/installation/#upgrading-from-080).
- **Switching to a plugin?** Remove the existing Synapse registration for that
  client first to avoid duplicate MCP servers. You can keep the CLI for other
  clients. Follow the [plugin installation guide](https://synapse.lockertools.org/docs/installation/#codex-and-claude-code-plugins).

### Added

- **Codex and Claude Code plugins.** Install `synapse@locker-room-tools`
  from the repository marketplace. Both plugins include the navigation skill.
  On first connection, uv installs a shared runtime from a wheel pinned by
  SHA-256 and downloads missing parsers. Later connections can work offline.
- **Experimental call verification.** In a trusted project with the required
  local tools, `synapse_inspect` can verify a path against the selected build.
  Check `coverage.scope` for `verified-backend-calls`. Structural navigation
  remains available without extra tools or project trust.
- **Project selection in Codex.** Pass the absolute project root as
  `workspace_path` on both tools. Only a project explicitly trusted by
  the host can use verification. Build tools can execute project code.
  Review the [trust requirements](https://synapse.lockertools.org/docs/installation/#verified-paths-in-trusted-projects)
  before enabling this feature.
- **Diagnostics.** Project setup and `synapse doctor` report whether the server
  advertises verified paths. The `server_instructions` check describes the
  capability. It does not test a particular call.

### Verified paths by language

For Go, C# and TypeScript, `outside-build` means the active build excludes
a requested file. Check `coverage.outside_build` to see which endpoint or
intermediate symbol was excluded.

- **Go** verifies calls with explicit type arguments such as `Identity[int](1)`
  and `(Single[int])()`. Ambiguous indexing and conversions alone do not
  establish a call. Rebuild the Go helper with Synapse to use this support.
  An optional host-managed `goroot` file selects the matching SDK if
  `GOROOT` is missing or stale. Invalid settings leave structural navigation available.
- **Rust** reports confirmed trait method declarations separately from
  unresolved references. A declaration or a possible implementation alone
  cannot establish a call path.
- **C#** follows explicit `new` expressions to the selected source constructor
  overload and handles shared method bodies after conditional signatures.
  The Roslyn helper uses restored SDK projects and checks membership across
  loaded projects.
- **TypeScript and TSX** follow calls across files, including calls inside JSX
  expressions. A JSX tag or callback value alone does not count as a call.
  Imported files can belong to the compiler program even when listed in
  `exclude`. With a root `package.json` and the matching helper, dependencies
  that resolve to declarations can coexist with verified local paths.
  On POSIX, larger projects can use up to 2,048 inventory entries and
  8 MiB of compiler-selected files.
- **Python** can follow a method's call to a module function with the same
  name. Pyright checks imports along the path. Synapse withholds calls
  through unverified re-exports or potentially reassigned module attributes,
  including conditional assignments.

### Changed

- Hosts can switch or roll back preinstalled tools independently for each
  language. Restart the server to use a new selection. Running sessions
  keep their existing tools.
- Installation and removal now check managed instructions and legacy skill
  files before replacing or deleting them. Project setup checks for guidance
  conflicts before indexing. Doctor flags stale or edited project instructions.
- The homepage and [Quick start](https://synapse.lockertools.org/docs/)
  share install and upgrade commands. Documentation search prioritizes
  page titles and links directly to tools and commands.
- The site adds light and dark themes, research links, a product menu,
  a [release history](https://synapse.lockertools.org/changelog/) and
  the latest stable updates on the homepage. Social previews use the Scout cover.
- The README and interactive CLI help use the LRT Pixel identity.
  Piped output and MCP messages stay plain.

### Fixed

- A temporary SQLite reader can release its lock during an index rebuild
  and let navigation finish. Persistent locks now report a repair error
  without an extra two-minute wait.
- Shared watchers check reference extraction rules before accepting a
  workspace. This keeps Go generic calls visible after the first edit
  following an upgrade to writer contract 44.
- `synapse setup codex` preserves the managed project command when only
  the Python alias changes within the same virtual environment. Setup and
  its dry run detect MCP conflicts before downloading grammars or indexing.
- `synapse doctor --agent <agent> --scope user` checks global instructions
  alongside the user MCP configuration. The setup check respects
  `--instructions-output` and `--no-instructions`.
- C# sessions refresh paths when local file names change the result of an
  MSBuild `Exists` condition. They also withdraw verified paths if a parent
  directory contains `Directory.Build.props` or `Directory.Build.targets`,
  preventing stale overloads after external changes.

## [0.8.0] - 2026-12-14

Synapse 0.8.0 lets agents trace a call path, open the source at a specific
line and verify several symbols in one request. Automatic watchers now
share a process on macOS and Linux. Each workspace keeps its own index.

### Upgrading from 0.7.0

For a uv tool installation, run `uv tool upgrade locker-room-tools-synapse-mcp`,
then `synapse grammars install` and `synapse install <agent>` for each
configured agent. Restart your MCP clients. Allow time on the first query
for older indexes to rebuild for schema 8 and writer contract 43.

- **Breaking:** On macOS and Linux the default store is now
  `workspaces-shared-v1`. Synapse can clone a verified inactive index
  from the previous store on supported filesystems. Otherwise it builds
  a fresh index. The old store remains on disk. Set `SYNAPSE_SHARED_WATCH=0`
  to use that store and dedicated watchers. Windows retains dedicated
  watchers. See [migration and cleanup](https://github.com/Locker-Room-Tools/synapse/blob/v0.8.0/docs/installation.md#shared-automatic-watcher).
- **Breaking:** Custom MCP clients should decode `matches` and `weak`
  using `match_fields` when present. In inspection batches, a repeated
  `siblings` list can use `{"from": i}` to refer to `symbols[i].siblings`.
  Indexes are zero-based. Omitted counts remain local to each symbol.
  See the [tool reference](https://github.com/Locker-Room-Tools/synapse/blob/v0.8.0/docs/tools.md).
- **Breaking:** Go and Rust qualified names include more owner information.
  Run `synapse_orient` again for changed handles and for C tags previously
  returned at type uses.

### Added

- Open a source window at a known line with `synapse_inspect`. On POSIX,
  `mode="snippet"` can show a Python call and its enclosing branch header.
- Trace a bounded chain of indexed calls with `mode="path"`. Supply two
  endpoints or an intermediate symbol as well. On POSIX, add
  `focus="source"` for verified caller excerpts along the route.
- Find TypeScript service registrations using VS Code's `registerSingleton`
  pattern with `mode="di"` on POSIX.
- Choose which evidence to prioritize with `focus`. Use `mode="compact"`
  for source and one-hop relations on two or three known symbols.
- Reuse verified SQLite snapshots across linked worktrees and on return
  to a Git branch. Reconcile staged, modified and untracked files.
- Automatic watchers sleep after about 24 idle hours and reconcile on
  wake. Install the optional `events` extra and set `SYNAPSE_WATCH_EVENTS=1`
  for early scans on file changes. Periodic sweeps cover missed events.
- Review indexes with `synapse cache list` and preview cleanup with
  `synapse cache prune`. Opt into background cleanup with
  `synapse cache auto --enable`. Optional update checks support deferral
  and skipping a specific release.

### Changed

- Resolve more calls in C, C#, Go, Python, Rust and TypeScript. Check
  shadowing, receiver types, imports and re-exports more precisely.
  Unrelated languages no longer compete for reference targets.
- Reduce indexing and watch work by sharing syntax queries, batching
  SQLite writes and retaining unaffected declarations and relationships.
- Speed up orientation and inspection with fewer SQLite scans, selective
  source decoding and fewer intermediate JSON renders. Rank dotted name
  suffixes higher while retaining visible exact matches.

### Fixed

- Keep search results and totals on one snapshot during concurrent edits.
  Recover from transient reader conflicts during index replacement.
- Handle files disappearing during a scan and retire automatic watchers
  after a detected package upgrade. Older MCP processes leave newer
  writers running and ask the client to restart.
- Retry registration as an empty shared host exits after a settings change.
  Refuse to signal the entire host if a shared event watcher loses its
  session ID.

## [0.8.0rc5] - 2026-12-14

### Added
- Request `synapse_inspect(mode="compact", symbols=[start, end])` for the
  two endpoints' source and one-hop evidence without structural neighbors.
  Ordinary inspection and path searches retain their existing defaults.

### Changed
- **Breaking:** `synapse_orient` can return `matches` and `weak` as arrays
  of values. Decode them by `match_fields` when present. Optional `q` helps
  distinguish declarations sharing a name and file. Core orientation keeps
  object rows by default.
- Reduce CPU use during inspection by reading optional relation fields
  directly from SQLite rows and reusing validated relation kinds,
  confidence levels and resolution methods.
- Reuse the evidence order from graph traversal when grouping inspection
  results, avoiding repeated sorting without changing the returned sites.
- Skip loading symbol definitions for relation groups that inspection
  filters out before rendering.

## [0.8.0rc4] - 2026-12-13

### Changed
- Speed up inspection of large files by decoding only the requested source
  lines after verifying the full file hash.
- Speed up `synapse_inspect` for class methods by sizing peer additions
  without serializing the full reply for every candidate.
- Speed up `synapse_orient` by counting matches for all terms and the scoped
  declaration population in a single SQLite scan. Skip redundant
  substring scans when full-text search already returned all matches.

### Fixed
- Keep search results and page totals on one SQLite snapshot when a
  watcher commits an edit during a search.

## [0.8.0rc3] - 2026-12-13

### Changed
- Restart your MCP clients after upgrading. On first use, Synapse
  rebuilds each older workspace index once for schema 8 and writer
  contract 43. Allow time for the first query on large projects.
- Follow C# calls from nested classes to enclosing static methods and
  distinguish some overloads by property type. Resolve Go methods on
  range variables from slice-returning methods and Rust by-value calls
  on concrete fields.
- Follow Go type assertions on single locals, Rust associated functions
  across files, C# static overload pairs and constrained sequence extensions.
  Preserve source locations when showing attributed static method headers.
- Skip Rust import prefixes that cannot resolve to a local module before
  checking the call's enclosing syntax.
- Follow Go calls through a directly declared struct field, Rust calls
  through matching inherent blocks, local struct names and module aliases,
  and C# character extensions on indexed strings in partial classes.
- Follow Rust calls within an inherent implementation and free functions
  through explicit public re-exports. Resolve a second Go method on a
  direct method result and parameterless C# extensions on explicitly
  typed scalar receivers.
- Reduce repeated name comparisons when several declarations match an
  imported name.
- Follow Rust free functions through explicit file modules and attribute
  nested calls to their local functions. Resolve Go package receivers
  initialized by simple factories, imported C# value-type extensions and
  some C# foreach element types.
- Follow Go method calls through explicitly typed parameters and local
  variables, including simple composite literals. Resolve more C# local
  functions, value-type extensions and generic interface members. C#
  object creation can now point directly to a unique explicit constructor.
- Follow Go method calls through an unshadowed named receiver in the
  same indexed package, including across files. Build conditions,
  shadowing and competing declarations can prevent a match.
- Restrict reference candidates to the same language or a related
  language group. Unrelated declarations no longer supply name hints
  or displace local matches.
- Recheck callers of changed Python and C# declarations using the names
  consulted during resolution. An unrelated declaration in the same file
  no longer forces a reparse of all its callers.
- Load file metadata on demand for small watcher updates. Large workspaces
  avoid constructing a Python object for every file on each edit.
- Make call-path results independent of SQLite insertion order. For wide
  callers, prioritize potential joins within a bounded scan. Report skipped
  lists in coverage when incoming or outgoing limits prevent a full search.
- Reduce work on incremental edits by reusing unaffected entrypoints,
  comparing only repository map inputs and keeping unchanged structural
  edges. Avoid repeated scans of crowded name buckets during resolution.
- Speed up edits in large files by retaining matching declarations and
  updating aligned references in place. Changes to source ranges and
  signatures skip full-text indexing. Capped samples of incoming references
  can include different sites after edits.
- Reduce SQLite work during incremental indexing by sharing the current
  file list, batching name lookups and keeping unchanged relation rows.
- Resolve the native watcher activity marker once per navigation request
  while retaining cross-process coordination.
- Reuse verified TypeScript exports across caller edits in one process.
- Avoid reparsing unrelated Go callers when a changed name only matches
  calls already bound in their own file or package.
- Recheck Go callers affected by changed declarations or build eligibility
  while reusing verified package siblings.
- Discard incompatible Rust field hints for untyped external dispatch.
- Share the native watcher resume wait across concurrent navigation
  requests and coordinate local servers through the existing use marker.
  Small unchanged workspaces can skip the wait after a complete source check.
- Follow unshadowed Go function calls across indexed production files
  in one package. Reuse verified sibling declarations for body edits.
  Ignored files and other build configurations can change the runtime target.
- Avoid reparsing TypeScript callers when missing imports stay absent.
- Prompt automatic native watchers to scan when navigation resumes after
  inactivity. The first request can wait up to 300 ms for the scan.
- Skip reparsing unaffected TypeScript callers after adding or removing
  a function export when the previous binding fingerprint can be verified.
- Show simple paths inside Rust macro arguments as neutral references.
  They do not count as calls.
- Update the repository map incrementally for isolated single-file
  additions and edits that preserve map anchors and bridges, including
  changes inside files with imports and cross-file calls.
- Follow more Python calls through explicit submodule imports and aliases.
  Unrelated literal replacements in `sys.modules` via `monkeypatch.setitem`
  no longer block direct imports across the entire file.
- Reduce filesystem and index work during reconciliation. With native
  events, quiet automatic watchers at the default interval can wait up
  to 30 seconds between safety scans. A missed notification may delay
  discovery by that interval plus scan time. Native events confined to
  ignored directories can skip an early scan.
- Resolve more Python calls through explicit imports, including registration
  decorators that preserve the function.
- Install the optional `events` extra and set `SYNAPSE_WATCH_EVENTS=1` to
  wake dedicated or shared watchers after file changes. The regular
  polling sweep still recovers missed notifications.
- Warm `synapse_orient` and `synapse_inspect` requests share one SQLite
  snapshot for readiness checks and skip repeated schema setup.
- On macOS and Linux, set `SYNAPSE_SHARED_WATCH=1` to share one automatic
  watcher across workspaces. This experimental mode uses a separate index
  store for compatibility with older clients. A workspace waking during
  heavy edits can use one extra scan slot. On first use, supported
  filesystems can clone a verified, inactive Git checkout index from
  the original store. Switching modes can still require a fresh index
  and additional disk space.
- Coordinate concurrent wake requests across MCP clients so one workspace
  starts one watcher. Skip setup diagnostics on the navigation path.
- Reduce watch CPU by skipping unused index summaries and reusing file
  hashes on POSIX between periodic content checks. Set the global
  `watch.reconcile_interval_s` to 1 to rehash at each poll.
- Automatically started watchers now release their lock after detecting
  a change in the installed package version. Manual watchers stay running.

### Fixed
- Reject C# construction targets that are value declarations, including
  an enclosing property that shares the constructed type's name.
- Recheck Python calls on annotated receivers when a second class of the
  same name appears or disappears in another module.
- Keep the watcher running when a file disappears between directory
  enumeration and reading. Remove any stale entry during the same sweep.

## [0.8.0rc2] - 2026-12-13

**Release candidate.** Install with
`uv tool install --force locker-room-tools-synapse-mcp==0.8.0rc2` or pin
the same version in your existing environment. Run `synapse grammars install`
and restart your MCP client. The first navigation request rebuilds older
indexes for writer contract 27.

See the [installation guide](https://github.com/Locker-Room-Tools/synapse/blob/v0.8.0rc2/docs/installation.md#worktrees-branch-switches-and-index-cleanup)
for branch snapshots, cache limits, idle shutdown and optional updates.

### Changed
- Reuse branch snapshots after automatic idle shutdown, skip small independent
  changes and try copy-on-write restoration on supported macOS and Linux
  filesystems. The cache budget continues to count logical file sizes.
- Choose a fresh index for a new linked Git worktree when the main checkout
  has been edited and moved or deleted files would likely require extensive
  reference updates. Each checkout still owns its index.
- Reduce repeat parsing after TypeScript edits by tracking the modules
  consulted by named calls. Watch and incremental indexing can skip callers
  when their import bindings are unchanged. Existing indexes rebuild once
  on first use to record these dependencies (writer contract 27).

### Added
- Reuse verified snapshots when a running watcher switches back to a Git
  branch after substantial changes. Reconcile staged, modified and untracked
  files against the working directory. Branch copies share the cache budget
  and appear in `synapse cache list`. Set `SYNAPSE_BRANCH_SNAPSHOTS=0` to opt out.
- Speed up first use of linked Git worktrees with verified SQLite snapshots
  from the main checkout. Ordinary edits in the main checkout now preserve
  reuse through incremental checksums. Each worktree keeps its own index and watcher.
  Use `--force` for a clean build or `SYNAPSE_WORKTREE_REUSE=0` to opt out.
- Opt into daily background index cleanup with `synapse cache auto --enable`.
  Preview the default soft limit with `synapse cache prune --max-gb 5`.
- Let automatic watchers exit after about 24 idle hours. Navigation wakes
  them and waits for reconciliation. Set `SYNAPSE_WATCH_IDLE_HOURS=0` to opt out.
- Choose `synapse update --background` for optional PyPI checks on MCP
  startup and a version reminder on a later connection. Use
  `synapse update --skip VERSION` to suppress a specific reminder.
- Check PyPI with `synapse update` and opt into daily interactive checks with
  `synapse update --enable`. Approve a pinned uv tool upgrade, skip a release,
  or defer the reminder. Automatic checks are off by default.
- Review disk use with `synapse cache list` and preview cleanup with
  `synapse cache prune`. Use `--missing-only` for removed checkouts and
  `--apply` to delete eligible SQLite indexes.

### Fixed
- Retry transient access errors when opening watch status on Windows and
  avoid repeating daily cleanup when the file clock is slightly ahead.
- Refresh cache timestamps on Windows so recently used indexes stay protected
  from cleanup and branch snapshots remain available across switches.
- Preserve verified branch reuse when switching between revisions that
  add or remove a programming language.
- Retry opening SQLite by path when an atomic index replacement temporarily
  prevents concurrent navigation from entering WAL mode.
- Start detached watchers without importing the MCP server and diagnostic
  CLI, reducing startup timeouts on busy hosts.
- Stop the watch process cleanly when its checkout disappears.
- Coordinate older watch writer replacement during doctor and setup.
  Report the writer contract and distinguish fresh MCP diagnostics from
  existing client sessions.

## [0.8.0rc1] - 2026-12-12

**Release candidate.** Install with
`uv tool install --force locker-room-tools-synapse-mcp==0.8.0rc1` or pin
the same version in your existing environment. Run `synapse grammars install`,
refresh managed instructions with `synapse install <agent>` and restart the
MCP client. The first navigation request rebuilds older indexes. Run
`synapse_orient` again to refresh handles for changed declarations.

See the [navigation guide](https://github.com/Locker-Room-Tools/synapse/blob/v0.8.0rc1/docs/tools.md)
for source windows, call paths and dependency registrations.

### Added
- Follow direct C calls to earlier definitions in the same file and
  direct recursion in callers, callees and call paths. Macro expansion,
  callbacks and conditional compilation limit coverage.
- Follow unshadowed direct calls to same-file functions in Go and Rust
  through callers, callees and call paths.
- Pass `[start, via, end]` to `synapse_inspect(mode="path")` to require a known
  intermediate. Both legs share one search budget.
- Follow one explicit named token re-export when direct TypeScript DI inspection
  finds no registration. The optional `via` field identifies the forwarding file.
- Use `synapse_inspect(mode="di")` on POSIX with a TypeScript service token
  or matching interface to find direct VS Code `registerSingleton` sites
  and inspect candidate classes, including constructors passed to the
  platform's `SyncDescriptor`. Direct string constants and up to two
  `refineServiceDecorator` steps are supported. Updating static fields
  preserves the binding.
- Resolve explicit TypeScript `super.method()` calls to eligible, unambiguous
  methods up to two base classes away, locally or through relative named
  `.js` imports. An intervening field, accessor or private method blocks
  the inherited target. Watch updates track both imports. Direct `Object`
  and `Reflect` mutations can prevent resolution. Existing indexes rebuild
  once on upgrade.
- Combine `mode="path"` and `focus="source"` to read verified caller excerpts
  along the route on POSIX. Overlapping windows share source text.
- Ask `synapse_inspect` for `mode="path"` with two symbols to see a bounded
  chain of indexed calls with evidence at each site. Search can start from
  both ends while retaining the direction of every call.
- Ask for `mode="snippet"` with one symbol and a line to read the Python call
  expression and optional enclosing branch header on POSIX. If several calls
  share a line, use `column` to select the callee by its one-based UTF-8 byte
  offset. Ambiguous replies list up to eight candidate columns.
- Choose `focus` on ordinary `synapse_inspect` requests to prioritize `source`,
  `callers`, `callees`, `impact` or `structure` within the existing response
  budget. The default projection stays the same.
- Open source around a known use with `synapse_inspect(symbols=[handle], line=42)`.
  Use the containing symbol and a one-based file line. The window reports
  skipped lines on each side and checks the file against the current index.

### Changed
- Speed up Go and Rust parsing by checking local function names before
  walking syntax ancestors for call and shadowing evidence.
- Reduce temporary allocations when resolving missing or ambiguous references
  during indexing and watch updates.
- Collect TypeScript module bindings alongside declarations and references
  in one tree traversal. Reuse repeated import paths within each caller
  while reconciling its references.
- Speed up C# and Python indexing by collecting scope information in the
  existing syntax-tree query and grouping local bindings by name per file.
- Speed up C indexing by checking indirect contexts only for candidate
  calls and reusing syntax trees during conditional declaration recovery.
  Skip redundant scope checks for references with only name evidence.
- **Breaking:** Go and Rust now include more owner information in qualified
  names. Re-run orientation for affected handles and for C tags previously
  returned at type uses. Writer 26 rebuilds the index once on upgrade.
- Extract declarations and references in one tree-sitter query during indexing.
  Resolve enclosing declarations in source order.
- Skip reparsing TypeScript `super` callers when the imported method bindings
  are unchanged.
- Reuse repository map bridges for equivalent calls retargeted within the same
  unedited external file.
- Build full-text search once from staged symbols during a forced rebuild.
  Incremental edits still update the search index in the same transaction.
- Reuse the repository map's cross-area connections after a local
  declaration edit when imports and cross-file evidence stay unchanged.
- Speed up small watch updates by favoring name lookups for referring files
  and indexing exceptional declaration spellings. The additional SQLite
  index uses disk space and installs under the watch lock on existing databases.
- Reduce watch latency and memory use for small batches by loading relevant
  symbol names on demand and reusing a valid repository map for unchanged graphs.
- Track TypeScript helper calls in nested blocks and reject shadowed targets.
  TypeScript and TSX member lookup excludes nested functions as method targets.
- Speed up single-file watch updates by reusing the repository map when
  the graph stays unchanged. Stream resolution facts during indexing.
- Follow direct TypeScript calls to module functions and unaliased named
  imports from relative `.js` paths with matching `.ts` exports. A bare call
  inside a method no longer gains class scope solely from its location.
  Ambiguous calls can lose a previous target. The next refresh rebuilds the
  index and replaces older watch writers.
- Reuse the repository map on unchanged scans. Skip redundant dependent
  reference writes and limit reprocessing after module function edits.
- Resolve direct Python calls to an unambiguous module function in the same
  file when lexical evidence supports it. The next index refresh rebuilds
  references and replaces an older watch writer. Restart older MCP clients.
- Speed up forced rebuilds by creating eleven secondary indexes after bulk
  loading the temporary SQLite database.
- Restrict class peer queries to the declaration file and index unresolved
  references by name. The extra SQLite index uses more disk space. Existing
  populated databases install missing access indexes under the watch lock.
- Batch relation inserts during indexing using seven reusable statement
  sizes within SQLite's parameter limit.
  This keeps the same schema and writer contract.
- Skip a redundant JSON serialization when a navigation response already exceeds
  its size limit before the token estimate is filled in. The response format and
  evidence priorities stay the same.

### Fixed
- Recover C function definitions hidden by conditional expression fragments.
  Recognize direct calls across repeated storage and export modifiers in
  supported type positions, including common zlib declarations.
- Show Rust declaration signatures after outer documentation and attributes.
  Keep docs in source windows. Recognize otherwise proven local calls on
  functions with plain inline hints.
- Check C# method receivers, explicit generic calls, conditional access and
  simple signatures. Reject unsupported inherited overload matches and
  refresh callers when indexed method signatures change.
- Keep C tag uses out of declaration lists. Index functions returning
  pointers and attach references to their enclosing functions.
- Retry a transient SQLite reader conflict during forced index replacement.
  On POSIX, protect publication against a writer switching the old database
  back to WAL mode.
- Keep source spans aligned with parser line numbers when string literals
  contain Unicode separators or a window ends on a blank line.
- An older MCP process now leaves a live daemon with a newer writer contract
  running and asks the client to restart with the updated Synapse installation.

## [0.7.0] - 2026-12-12

**Breaking changes for pre-1.0 clients.** After upgrading, run
`synapse grammars install` and `synapse install <agent>` to refresh the managed
instructions. Restart the MCP client to reload the tool descriptions. The first
navigation request rebuilds older indexes. Custom clients should read the
[updated inspection format](https://github.com/Locker-Room-Tools/synapse/blob/v0.7.0/docs/tools.md#reading-site-rows).

### Added
- Request `synapse_orient(terms=[...], preview=True)` on a new POSIX workspace
  to open a partial source window while the full index builds in the background.
  Inspecting the returned handles waits for the indexed graph.
- Added a GitHub Pages project homepage and documentation with section navigation and page outlines.

### Changed
- **Breaking:** `synapse_inspect` returns `callers`, `callees`, `refs_in` and `refs_out`
  as rows under `group_fields` (`h`, `n`, `f`, `l`, `sites`, `more`). Nested sites and
  unresolved hypotheses use `site_fields` (`f`, `l`, `res`, `conf`, `use`). Missing
  values are `null`. Only the trailing `more` count drops when zero. Request
  parameters are unchanged.
- **Breaking:** Custom Python index writers must pass the same `PythonImportBatch(index,
  connection)` as `python_imports=` to `index_source_file` and
  `reconcile_affected_references` in a transaction. Call its `remove(paths)` before
  deleting files. The CLI and MCP manage this automatically.
- Resolve Python calls through explicit local imports, aliases and simple package
  re-exports when the indexed bindings agree. Watch tracks changes to those bindings.
  Existing workspaces rebuild once on the next setup, index or navigation (schema 7).
- When inspection trims equally reliable callers, it keeps an example from both test and
  non-test paths when possible. The first caller and the shared relation cap stay unchanged.
- Shortened the README to a project overview, Codex quickstart, and links to the detailed guides.

### Fixed
- Retry watch lock removal and status or metadata updates when a concurrent
  reader briefly blocks file removal or replacement on Windows.
- Speed up inspection of multiple symbols in large repositories by looking up
  relations by endpoint and sibling declarations by file ID.
- Preserve existing project JSON ignores and concurrent edits when creating the
  first `.synapseignore`. Keep waiting for concurrent index builds that are still
  writing the temporary database.
- Fix a Dart reference query that could stop indexing an entire mixed-language workspace.
- Prevent bare Python calls inside methods from resolving through the enclosing class.
  This removes false recursive links when an imported function shares a method name.
  Existing workspaces refresh their indexes on the next setup or navigation.

## [0.6.11] - 2026-12-04

### Changed
- Watch refreshes edited files without reparsing their dependents when the declarations used
  for reference resolution retain the same names, kinds, and symbol IDs.

## [0.6.10] - 2026-12-03

### Changed
- Update the grammar pack to 1.28.x and adapt Zig declaration and reference extraction.
  Run `synapse grammars install` after upgrading. On the next navigation request,
  Synapse replaces the older watcher and rebuilds indexes with the new queries.

### Fixed
- Prevent false recursive caller and callee entries for JavaScript, TypeScript and TSX
  calls such as `Search.findNextMatch()` inside another class's `findNextMatch`.
  Existing indexes refresh their reference data on the next workspace setup or navigation.

## [0.6.9] - 2026-12-03

### Changed
- Speed up orientation on indexes where SQLite scans references by kind when ranking
  candidate symbols. The count now uses the existing target-symbol index.

## [0.6.8] - 2026-12-03

### Changed
- Speed up indexing large workspaces by indexing relations by file and kind. Existing
  databases add the index in place under the watch lock. On first navigation or
  workspace setup, a running watcher restarts to pick up edits during the upgrade.

### Fixed
- Concurrent navigation requests share a single watcher handoff during the upgrade.
  On POSIX, the watcher can receive a stop signal safely while waiting between sweeps.
- On Windows, watcher health checks leave running processes undisturbed and
  watcher shutdown tolerates a process that has already exited.

## [0.6.7] - 2026-12-03

### Fixed
- Inspecting a TypeScript or TSX class with decorators before its export now shows
  those decorators under the existing handle. Existing indexes rebuild once on upgrade.

## [0.6.6] - 2026-12-03

### Fixed
- C navigation omits spurious functions named `if` in conditional compilation
  branches. Existing indexes rebuild once on upgrade.

## [0.6.5] - 2026-12-03

### Changed
- Indexing and watch reuse compiled tree-sitter queries across files, reducing
  the time spent refreshing references after edits.

### Fixed
- Indexing and watch now include source packages named `venv`. A directory named
  `venv` containing `pyvenv.cfg` is still skipped by default. Existing indexes
  rebuild once on upgrade to discover previously skipped packages.

## [0.6.4] - 2026-12-03

### Fixed
- Python navigation finds module functions, class methods and class fields declared
  in control-flow blocks. Each branch has its own inspectable handle.
- C# navigation preserves methods after interpolated verbatim strings ending in an
  escaped quote. The official C# grammar installs with Synapse and works offline.
- MCP servers and watchers started on 0.6.4 keep their parsing rules when a later
  upgrade replaces the package on disk. Restart MCP servers already running on an
  earlier version when upgrading to 0.6.4.

Existing indexes rebuild once on upgrade.

## [0.6.3] - 2026-12-03

### Fixed
- `synapse_orient` and `synapse_inspect` use locally installed grammars. A workspace can
  start with only the parsers its source files require. Navigation reports any missing
  required grammar with the installation command.
- Python navigation finds module-level names assigned inside control-flow blocks,
  including alternative assignments in separate branches. On upgrade, Synapse
  rebuilds existing indexes once and replaces older watch daemons.

## [0.6.2] - 2026-12-02

### Fixed
- Parent workspace indexing and watch reconciliation skip nested Git linked worktrees,
  while each linked checkout remains independently indexable. On upgrade, Synapse
  rebuilds existing indexes once and replaces older watch daemons.
- Included source continuation paths in the file table returned by `synapse_inspect`.

## [0.6.1] - 2026-11-23

### Changed
- Updated the locked versions of tree-sitter, mypy, pytest, and Ruff. Kept the language
  pack on 1.14.3 to preserve compatibility with the Zig queries.
- Updated the setup-uv action to 10.3.3 for CI and release builds.

### Fixed
- Kept newly created watch locks that are still waiting for a PID when their filesystem
  timestamp is slightly ahead of the wall clock on Windows.

### Security
- Raised the cryptography and pydantic-settings minimum versions to pick up OpenSSL
  and file-secret security fixes.

## [0.6.0] - 2026-11-20

### Added
- Inspecting a class method can expose other direct methods of its class in `class_peers` when the existing response leaves room. `class_peers_total`
  gives the number of other direct methods. The original file and reference evidence
  retains its space in the response.

## [0.5.5] - 2026-08-17

Agent-integration release: supported adapters grow from 12 to 22 and the pre-shell
hook seam becomes declarative, so Crush and Qwen Code join Claude Code. No schema,
navigation-engine, or tool-surface change. Run `synapse install <agent>` again to
refresh managed integration files.

### Added
- Ten agent adapters, each verified against primary vendor documentation or upstream
  source before shipping: `kimi` (Kimi Code CLI), `droid` (Factory Droid), `crush`
  (Crush), `amp` (Amp), `zed` (Zed), `antigravity` (Google Antigravity), `goose`
  (Goose), `openclaw` (OpenClaw), `copilot-vscode` (GitHub Copilot for VS Code) and
  `roo` (Roo Code). An agent whose global or project path could not be pinned to a
  documented location degrades to the single scope that is safe (Goose and OpenClaw
  are global-only; Copilot VS Code and Roo are project-only) rather than guessing a
  path. See [docs/installation.md](docs/installation.md#supported-agents) for the
  full path matrix.
- Claude Code now installs a project skill at `.claude/skills/synapse-code-context`,
  closing the only local-skill gap in the original adapter set.
- The suggest-only pre-shell hook now covers Crush (`~/.config/crush/crush.json`) and
  Qwen Code (`~/.qwen/settings.json`) alongside Claude Code. Only agents whose hook
  system can inject context *while allowing the call* qualify: Gemini CLI has no
  `PreToolUse` event, Factory Droid excludes `additionalContext` from it, and Cursor
  delivers its agent message only on denial, so none of them get a hook rather than a
  repurposed denial. `synapse hook <codec>` exposes one entry point per agent codec;
  the existing `claude-pre-bash` codec name and its emitted payload are unchanged.
- Adapter model extensions backing the new agents: `McpTarget.command_field` (Goose
  spells the executable `cmd`, not `command`) and `PathSpec.env_var_full` (Cline's
  `CLINE_MCP_SETTINGS_PATH` replaces a whole path rather than a prefix).

### Changed
- An instruction block that is provably Synapse-managed is now replaced in place
  without `--force`, so several adapters sharing one `AGENTS.md` or
  `.github/copilot-instructions.md` leave exactly one Synapse block no matter how many
  of them are installed; previously the second installer hit a conflict and required
  `--force`. Content Synapse does not own is still never overwritten.

### Fixed
- The `cline` adapter wrote three paths Cline never reads. MCP settings are now
  `~/.cline/data/settings/cline_mcp_settings.json` (Cline's own docs advertise
  `~/.cline/mcp.json`, but its shared resolver reads the settings file —
  [cline#11671](https://github.com/cline/cline/issues/11671)), and rules and skills
  live directly under `~/.cline/`, outside the `CLINE_DATA_DIR` subtree. **Upgrading
  from 0.5.4 or earlier:** the old `~/.cline/mcp.json`,
  `~/.cline/data/settings/rules/synapse.md` and `~/.cline/data/settings/skills/` are
  no longer managed — run `synapse uninstall cline --global` on the older version
  before upgrading, or delete them by hand.
- Uninstalling one agent no longer deletes a skills directory another installed agent
  still resolves to. `.agents/skills/` (Amp, Zed, Antigravity, Goose),
  `.github/skills/` (both Copilot adapters) and the global `~/.agents/skills/` (Zed,
  Goose) are now kept, with the remaining owners named in the output, until the last
  of them is uninstalled; previously the first uninstall removed the shared skill out
  from under the others.

## [0.5.4] - 2026-08-17

Discovery-recall and read-path trust release: crowded orientation terms reach
multi-subtoken declarations, corroborating candidates outrank a lone exact match,
and source slices are hash-verified end to end. No schema, writer-contract, or
tool-surface change.

### Added
- Crowded orientation terms now accept declarations whose camelCase/snake_case
  subtoken split contains the term as a whole word (`session` reaches
  `GetUserSessionAsync`), retrieved from a larger bounded internal page reported
  as `caps.crowded_names` (200 rows) with the shortfall counted in `name_omitted`;
  previously a crowded term kept only exact-name matches, which suppressed
  multi-subtoken declarations entirely — the dominant candidate-recall failure
  found in testing. Mid-word substring hits remain excluded and `crowded_terms`
  reporting is unchanged.

### Changed
- `synapse_orient` now ranks candidates matching more of the supplied terms first,
  with match strength (exact/prefix/substring/path) deciding between equal term
  counts; previously a single exact-term match outranked a candidate corroborated
  by several terms. Production-first ordering (test/generated demotion) is
  unchanged and still dominates.

### Fixed
- Initial head slices are now verified against the indexer's canonical content hash
  with the same single-read, fail-closed check continuation windows already use: a
  file edited after indexing reports an explicit `src_stale` entry and a
  `coverage.source_stale` handle list instead of serving post-index bytes as the
  stored span, and head and continuation windows can never mix two file versions;
  previously the head read returned whatever bytes were on disk. The full-profile
  `synapse_get_symbol_context` body read gets the same verification and now reports
  `body_stale`.
- Workspace metadata is now written atomically (temporary file plus rename), and a
  corrupt or truncated `metadata.json` reads as "not initialized" so the ensure path
  regenerates it; previously a crash mid-write could leave invalid JSON that made
  every status, ensure, and watch probe raise instead of self-healing.

## [0.5.3] - 2026-08-16

Instruction and read-side projection release; no schema, write-path, tool-surface,
or payload-budget change. Run `synapse install <agent>` again to refresh the managed
skill.

### Added
- `synapse_inspect` entries now carry a `siblings` roster: the other top-level
  declarations of the inspected symbol's file, each with a handle, name, and
  definition line, capped at 10 with an exact `siblings_omitted` count. Module-level
  neighbours are now reachable without knowing their names — previously a pure-MCP
  agent had no route to a same-file sibling (no relation edge exists between
  siblings, and module-level symbols have no parent container).

### Changed
- Risk investigation discipline (0.5.3 candidate): each requested risk is its own
  ledger facet with its own closing attempt — inspect the guard, probe, or recovery
  path before selecting a risk, preferring a verified chain over a more striking
  unverified one. A facet carrying a requested deliverable may take one further
  facet-scoped closing attempt before being reported unresolved.

### Fixed
- Callee and outgoing-reference groups whose every call site lies beyond the fixed
  40-line source slice are now retained in preference to groups already visible in
  the returned source when the response budget forces drops; previously exactly the
  relations the agent could not see were dropped first.
- Resolved relation endpoints now carry their definition line (`l`), making every
  endpoint a complete file:line citation.

## [0.5.2] - 2026-08-16

Instruction-only recalibration of the 0.5.1 workflow after its focused matched
comparison failed on factual accuracy and token economy. No engine, tool-surface,
schema, or payload change.

### Changed
- Reframed the reliability-claim discipline: a reported risk is either a verified
  failure path or an explicitly unresolved hypothesis, and both are valid
  deliverables — the skill now forbids completing an evidence chain by assumption
  instead of demanding a complete chain for every asserted risk. The server
  handshake carries the same calibration in one sentence.
- Bounded the facet ledger: facets are still derived from each material clause
  (deliverables included) but merged so the ledger stays small (typically 3–7),
  removing the facet-count-proportional retrieval pressure observed in the
  matched run.
- Replaced the standalone pre-answer checklist with a compact ledger-driven
  synthesize-and-stop rule (write the answer from the ledger, not the most recent
  payloads; no additional tool calls), after the checklist correlated with extra
  broad searches and overlapping rereads.

## [0.5.1] - 2026-08-14

Instruction-only patch release: the navigation engine, MCP tool surface, wire
schemas, and payload budgets are unchanged. Run `synapse install <agent>` again to
refresh managed instruction files and the managed skill.

### Changed
- Rewrote the managed `synapse-code-context` skill around an operational facet
  ledger: one facet per material clause of the request (including requested
  deliverables such as risks or recommendations), three tracking states
  (`verified`/`partial`/`missing`) with best evidence recorded at first sight, a
  reliability-claim chain (initiating fault → permitting path → surviving guard →
  observable outcome) that downgrades unverified risks to unresolved hypotheses,
  and a no-tool pre-answer check that accounts for every facet before synthesis.
  Bounded gap closure now prefers an offered continuation token over shell
  re-reads, and a mostly-unmatched orientation is refined with path fragments
  rather than more invented names.
- Aligned the MCP server handshake and both adapter instruction snippets with the
  same contract in single-sentence form (facet deliverables, full-coverage
  answers, guard-verified risks); the detailed workflow lives only in the skill.
- Managed-content ownership no longer uses HTML-comment markers. Installed skills
  keep ownership outside agent-visible content in a hidden `.synapse-managed.json`
  sidecar containing the exact SHA-256 of each managed file. Updates and removals
  fail closed when those files drift, and unknown files are preserved. Instruction
  blocks in shared `AGENTS.md`/`CLAUDE.md`-style files are anchored on their own
  headings (a managed block extends to the next heading, so content appended directly
  after it should start with a heading). Legacy marker-delimited installs are still
  recognized and migrated on the next install or removal.
- Added instruction-size ceilings to the test suite so no surface silently grows
  into a duplicated checklist.

## [0.5.0] - 2026-08-13

> **Breaking beta release.** Synapse remains pre-1.0, so minor releases may contain
> incompatible changes. This release replaces the default MCP surface and several
> configuration and response contracts. After upgrading, run `synapse install <agent>`
> again to refresh managed integration files; existing workspace indexes are repaired
> automatically on the next navigation call.

### Security
- Raised the direct `cryptography` floor to `>=50.0.0`, resolving
  `PYSEC-2026-3552` in the locked release environment.

### Removed
- **Breaking:** `synapse_query_context` and the `core/context` task-answer engine are
  removed without deprecation; the feature was unreleased. Natural-language keyword
  extraction, intent classification, alignment scoring, cluster establishment, adaptive
  projection, seed tiering, and question-aware flow ranking are gone with it. Synapse
  supplies structural evidence; the agent supplies interpretation and synthesis.

### Added
- `.synapseignore`: a portable, committed, plain-text ignore file at the workspace root using
  **gitignore syntax** — globs (`*.min.js`, `docs/**`), directory-only rules (`build/`), root
  anchoring (`/dist`), `#` comments, and `!` negation. Patterns are compiled with `pathspec`
  but the ordered rule list is Synapse's own, so every rule reports its layer, file, and line.
  The global layer gains the same treatment at `~/.config/synapse/ignore`.
- Ignore rules are now **ordered, last-match-wins** instead of a union, so a later layer can
  re-include what an earlier one ignored (`!node_modules/` turns off a built-in). `.git` is
  pinned and cannot be re-included. Paths are decided component by component from the root
  down, exactly as git decides them, which keeps `os.walk` pruning correct under negation and
  makes a negation beneath an ignored directory inert — the same behavior git has.
- File-level ignoring. The crawler previously pruned directories only; `*.min.js` and
  `*.generated.cs` now work, and the watch layer checks the full relative path rather than
  just the directories leading to a file.
- `synapse ignore init|add|remove|list|migrate|presets` with 14 ecosystem templates (node,
  dotnet, java, python, go, rust, swift, android, php, ruby, unity, ml, terraform, editors).
  `init` detects ecosystems from marker files at the root or one level down.
- First-run bootstrap: `ensure_workspace` creates `.synapseignore` from the detected
  ecosystems before the first crawl, reported in `EnsureWorkspaceResult.ignore_bootstrap`. It
  never touches an existing file, writes nothing when nothing is detected, and degrades to a
  warning on any filesystem error. Opt out with `SYNAPSE_NO_IGNORE_BOOTSTRAP=1` or
  `"auto_ignore_bootstrap": false`.
- `pathspec` is now a runtime dependency. It is used only to compile patterns to regexes — no
  filesystem access — so the local-first guarantee is unchanged.
- `synapse_orient`: ranked, production-first orientation over up to 12 agent-chosen
  literal repository terms (exact-name, prefix/substring at snake and camel word starts,
  literal path, trusted centrality, entrypoint, and repository-map signals, with a simple
  crowd penalty). Name retrieval and path retrieval are separate channels, so a file whose
  path contains the term can no longer fill the bounded page and hide real name matches.
  Matched files are returned explicitly — including files with no indexed declarations —
  and every `files` entry is referenced by a payload entry. Empty terms return a
  repository-map orientation with bounded, trusted cross-area `bridges`. Default budget
  800 estimated tokens, clamped 400-1200.
- `synapse_inspect`: one-snapshot batch inspection of 1-8 compact handles or stable IDs —
  definitions, bounded source slices (<=40 lines), parents/children, and grouped
  relations carrying stored resolution, confidence, and usage kind verbatim, plus
  unresolved hypotheses. Default budget 2,400 estimated tokens, public maximum 4,000.
- Stateless source continuation for incomplete `synapse_inspect` slices. `src.next`
  retrieves the next non-overlapping window, while `remaining_lines` reports the exact
  unreturned span so an agent can decide whether another call is worth its context cost.
  Continuation-only calls may return up to 256 lines and shrink deterministically under
  wire pressure; tokens bind the symbol, exact next line, stored span, and indexed content
  hash, and an edited file is rejected as stale instead of being spliced across versions.
- Deterministic compact symbol handles (`s_` + 22 base64url characters from a 128-bit
  blake2b digest of the stable ID), stored as a non-null, shape-checked value under a
  unique index (schema v6) and backfilled by an in-place migration; a digest collision
  fails indexing explicitly. Full-profile symbol summaries include the handle alongside
  the canonical `symbol_id`.
- Per-language `call_usage_kinds` on `LanguageSpec`, with `call_usage_kinds()` and
  `is_call_usage()` accessors: the single place where usage-kind vocabulary becomes call
  semantics. C#, TypeScript, TSX, and JavaScript prove a call with `invocation` and
  `object-creation`; Python with `invocation`.
- Python reference queries now label their four captures (`invocation` for direct and
  attribute calls, `base-type` for superclasses, `decorator` for bare decorator names).
  The captured spans are unchanged — only the previously absent `usage_kind` is new.
- TypeScript, TSX, and JavaScript reference queries label their three call captures
  (`invocation` for direct and member calls, `object-creation` for `new` expressions;
  spans unchanged), and the three languages advertise honest `reference_limitations`:
  `dynamic-dispatch`, `member-call-receiver-types`, `import-alias-relations`,
  `local-variables`, `configuration-strings`, `non-call-references`.
- Named TypeScript, TSX, and JavaScript generator declarations (`function*`,
  `async function*`, exported or not) are indexed as normalized functions.
- C# reference queries capture invocations through a receiver
  (`repository.Save(1)`), which were previously indistinguishable from a member read.
- Name-only symbol retrieval (`search_symbol_names_page`), indexed-language lookup by
  path (`languages_by_path`), and bounded unresolved-reference reads with exact totals
  (`unresolved_references_by_name`) in the read projections.
- Shared bounded source-slice helper (`core/index/source.py`) and a literal-path file
  lookup (`files_matching_path`).
- Nine agent adapters for `synapse install` / `synapse uninstall` / `synapse setup`:
  `hermes`, `gemini`, `copilot`, `cursor`, `windsurf`, `cline`, `kiro`, `qwen`, and
  `continue`. Capabilities are declared per agent and independently optional, so an
  unsupported scope fails with a capability-specific message and unsupported instructions
  or skills are skipped cleanly instead of guessed. See the support matrix in
  `docs/installation.md`, including agents deliberately deferred with their blockers.
- YAML MCP configuration support for both container shapes in use: Hermes' mapping under
  `mcp_servers` and Continue's list under `mcpServers` matched on an inner `name`.
  Configs round-trip with `ruamel.yaml`, so comments, key order, and anchor/alias pairs
  survive install and uninstall.
- Project-scoped skill installation for agents that document a project skill directory.
  `synapse setup` installs it alongside the project instruction file; `--no-skill` skips
  it and `synapse uninstall --keep-skill` retains it.
- Suggest-only Claude Code `PreToolUse` hook (`synapse hook claude-pre-bash`): when a
  shell exploration command runs in an indexed workspace it injects a Synapse reminder via
  `additionalContext`, without blocking or auto-approving the command. Installed by
  `synapse install claude-code` (skip with `--no-hook`).
- Runtime provenance (`runtime`) on `synapse_ensure_workspace`, `synapse_workspace_stats`,
  and `synapse status`: package version, import directory, schema and extractor versions,
  the reference fingerprint, and whether the install is editable (PEP 610). No environment
  or secret data is exposed.
- Build-output directories in the default ignore list: `obj`, `bin`, `target`, `out`,
  `coverage`, `.vs`, `.gradle`, `.next`, `.nuxt`, `.tox`, `.pytest_cache`, `DerivedData`,
  `Pods`.

### Changed
- **Breaking:** an ignore file supersedes that layer's `ignored_directories` in `config.json`.
  The superseded entries are warned about and reported as `shadowed_project_json`, never
  silently dropped, and the first write migrates them across. `synapse ignore migrate` does it
  explicitly. `watch.*` settings are unaffected.
- **Breaking:** `synapse_get_config`'s `options.ignored_directories` — including its
  `effective` list of `{value, sources}` — is replaced by `options.ignore_rules`, an ordered
  list bounded by `rules_total`/`rules_complete`, plus `skipped_lines` and
  `shadowed_project_json`. Under negation there is no flat set of ignored paths, and emitting
  one would be a false completeness claim. The `IgnoredDirectoryEntry` dataclass is removed.
- **Breaking:** removing a built-in or globally-inherited ignore no longer raises. Both
  `synapse_remove_ignored_directories` and the CLI now append a negation and report it in
  `negated`; a command that used to exit 2 exits 0.
- **Breaking:** file-level rules can remove already-indexed files on the next sweep. That is
  correct — those files match an ignore rule — but it will look like data loss if unexpected.
- `synapse config ignored-dirs list|add|remove` is deprecated. It still works and prints a
  notice pointing at `synapse ignore`; the tool names `synapse_add_ignored_directories` and
  `synapse_remove_ignored_directories` are deliberately unchanged so installed agent
  instructions keep working.
- **Breaking:** `callers` and `callees` now contain call-proven sites only. A call is
  never inferred from either endpoint's declaration kind, so a C# `declared-type`
  reference no longer makes a method a caller of the type it declares. Everything else is
  returned as neutral `refs_in`/`refs_out` (replacing the former `refs`) with its usage
  kind verbatim. An endpoint that is both called and named in a type position yields two
  groups rather than one upgraded group. Languages advertising no call usage kinds report
  no callers or callees at all; `coverage.extraction[].call_kinds: []` is the explicit
  signal.
- **Breaking:** the default MCP profile is exactly the two navigation tools (measured
  schema cost approximately 700 estimated tokens, gated at 800; previously five tools at
  roughly 1,507).
  The full profile contains 19 tools and retains `synapse_ensure_workspace` for explicit
  setup, diagnostics, and recovery.
- Workspace readiness for the navigation tools is now a complete decision in
  `core.lifecycle` (`navigation_repair_reason`, `ensure_navigation_ready`), not a daemon
  health check in the MCP layer. A navigation call repairs a workspace that has no index,
  is uninitialized or degraded, is missing grammars, or carries a stale reference
  fingerprint — and re-verifies before answering. Previously a `READY` daemon was treated
  as sufficient, so a workspace that migrated its SQLite schema while keeping relations
  built under older extraction semantics could serve stale evidence indefinitely. A
  healthy, current workspace performs no ensure and no re-index; the probe is read-only
  and never allocates the cache directory. Losing a repair race to another process is
  absorbed and waited out rather than surfaced as a lock error.
- The persisted index now declares an independent writer-contract version. Navigation
  stops a live watch daemon whose write invariants are missing or incompatible before a
  repair touches SQLite, preventing an older process from reintroducing handle-less rows
  after schema migration.
- Inspection coverage reports what the evidence is actually made of: per-language
  `completeness` (so an empty limitation list can no longer read as complete),
  `call_kinds`, `limitations`, an explicit `exhaustive: false`, the languages that
  produced the returned relations (not only the selected symbols'), exact
  `hypotheses_total`/`hypotheses_omitted`, and separate `source_truncated`,
  `source_shortened`, `source_omitted`, and `source_unavailable` lists. Orientation
  coverage reports its fixed caps plus `name_omitted` and `files_omitted`.
  `payload_complete` remains strictly about serialization, never about evidence or task
  completeness.
- `path_scope` now narrows both orientation retrieval channels inside the query, before
  their bounds, and the crowd metric counts the scoped space. Previously a global page was
  fetched and filtered afterwards, so enough out-of-scope declarations sharing a term's
  stem consumed the page, hid every in-scope match, and made the term report as unmatched.
- Orientation's name channel now excludes import statements in SQL, before the count and
  the page bound. Imports previously filled the bounded page, inflated the crowd count,
  and hid a real declaration — a file with 30 `import handler_*` lines made an existing
  `handler_target` report as unmatched and crowded. `synapse_search_symbols` is unchanged
  and still returns imports, including for an explicit `kind="import"`.
- Crowding is measured against the searchable declarations of the scope, not the whole
  workspace symbol count, so both sides of the `max(25, population / 100)` comparison
  describe the same search space. A term saturating a small scope inside a large
  workspace is now correctly classified as crowded.
- A path term's shape decides how it matches, in one shared definition used by retrieval,
  the page total, the distinct-union count, and orientation's acceptance: path-shaped
  terms (containing `/` or `.`) may match a substring, bare words match only an exact
  path or a whole trailing path component. Previously the SQL matched the broad set while
  orientation accepted the narrow one, so a response could report a term unmatched and in
  the same breath claim 25 matching files were omitted.
- **The full-text branch now executes.** `symbols` and `symbols_fts` both declare `name`,
  `qualified_name`, and `file_path`, and the ranking used them unqualified inside `CASE
  WHEN` expressions, so SQLite raised `ambiguous column name` — swallowed into an empty
  result, which silently routed every search through the substring fallback while all
  result-based tests kept passing. Every joined column is now qualified, and the
  `OperationalError` catch is narrowed to genuine FTS query errors (SQLite prefixes those
  with `fts5:`) so a statement defect fails loudly instead of disabling the index.
  **Consequence:** with FTS live, a token-prefix match can now outrank a shorter
  substring-only match — for `handler`, `[aaa_handler_bbb, xhandler]` rather than
  `[xhandler, aaa_handler_bbb]`. This is the intended "FTS prefix first, substring
  fallback" ordering; the page total keeps its exact substring semantics.
- FTS candidates must satisfy the same literal predicate as the fallback and the count.
  FTS5 tokenizes `.`, `-`, and `_` alike, so a search for `foo.bar` matched `foo-bar-00`
  and thirty such look-alikes filled the page, leaving the one real match unreachable and
  the page self-contradictory (25 rows returned against a total of 1). The literal
  predicate is now applied inside the FTS statement — not as a Python post-filter, which
  would let false candidates keep consuming the SQL `LIMIT` — so FTS rows are always a
  subset of the literal result set and the fallback retains room to find mid-token
  matches.
- The path channel returns exact page metadata, so `files_omitted` counts every distinct
  matching file rather than only the ones the retrieval limit happened to return, and
  `path_capped` marks matches that were never retrieved at all — distinct from the budget
  truncation `budget.dropped` already accounts for.
- **Breaking:** `coverage.workspace_languages` is removed. When a selected symbol has zero
  incoming references, `coverage.extraction` itself now calibrates the other indexed
  workspace languages, marked `"evidence": false`, so a zero-caller answer can be read
  against their `call_kinds` and `limitations` instead of naming languages the agent has
  no metadata for. Evidence-producing languages omit the key, so normal payloads are
  unchanged.
- `source_truncated` and `source_shortened` are no longer conflated: truncation means the
  definition outgrew the fixed 40-line slice, shortening means the wire budget removed
  lines the slice would otherwise have held. A body under the fixed cap that the budget
  shortened is no longer reported as both, and a body shorter than the reduced bound is
  not reported as shortened at all. Entry-level `src.truncated` keeps its documented
  meaning — the displayed text is incomplete, whatever the cause.
- Python shadow coverage widened: lambda parameters, import aliases, loop and
  comprehension targets, `with`/`except ... as` targets, and walrus bindings shadow type
  names, so a shadowed name is never proven a constructor or static type access. Static
  decorator detection normalizes dotted and call forms.
- Python receiver resolution is conservative about value-position type proofs: a
  constructor call or static type-name access resolves `exact` only when no same-name
  non-type declaration contests the name and no local binding shadows the chain's root;
  a rebinding in a conditional or loop block of the same variable frame voids an earlier
  binding's proof; `self`/`cls` counts only structurally. Annotation-position proofs are
  unchanged. New documented limitation: `unindexed-import-shadows`.
- The managed skill, adapter instruction snippets, MCP server instructions, Claude hook
  reminder, and documentation are rewritten around the bounded navigation lifecycle:
  translate the request into repository vocabulary -> `synapse_orient` ->
  `synapse_inspect` with 2-3 initial facet-diverse anchors -> follow 1-2 returned
  relation handles for still-open facets -> one bounded gap-closing attempt per
  partial/missing facet (a relation handle, a refined orientation, or one facet-scoped
  shell fallback) -> report each facet verified or unresolved. Two calls remain the
  common fast path, not a cap.
- `SCHEMA_VERSION` is 6, `INDEX_WRITER_CONTRACT_VERSION` is 1, and
  `REFERENCE_EXTRACTOR_VERSION` is 7. Existing workspaces perform the required in-place
  migration and one fingerprint-forced rebuild on the next navigation call,
  `ensure_workspace`, or `synapse index`.
- Query tools that previously returned `null`/empty content for a missing symbol or file
  (`synapse_get_definition`, `synapse_get_file_outline`, `synapse_get_file_dependencies`,
  `synapse_get_symbol_context`, `synapse_related_symbols`, `synapse_compact_context`) now
  return a uniform `{found: false, target, reason, hint}` envelope, and no longer wrap
  structured results in `{"result": ...}`.
- Agent adapters are declarative: `cli/adapters.py` became the `cli.adapters` package and
  format handling moved into `cli.config_codecs`, where JSON and YAML share one merge
  algorithm. Twelve agent-id conditionals were removed from generic install, uninstall,
  render, and path-resolution code. Claude Code, Codex, and OpenCode behaviour, including
  their serialized MCP config, is unchanged.
- Home-directory overrides resolve per path rather than per agent, as Cline requires:
  `CLINE_DATA_DIR` relocates the global rules and skill but not `~/.cline/mcp.json`.
  `CODEX_HOME` and `XDG_CONFIG_HOME` keep their existing behaviour.

### Fixed
- Watch-lock acquisition no longer deletes a lock file in the brief interval between
  its atomic creation and the owner PID write. Concurrent stale-index repairs therefore
  cannot both enter the rebuild critical section and collide inside SQLite; old empty or
  malformed lock files are still recovered after a bounded initialization grace period.
- Decorated Python definitions (`@decorator def ...`, decorated methods, decorated async
  defs) are indexed as their actual function declarations; previously the anchored
  tree-sitter patterns missed `decorated_definition` wrappers, which made every
  FastMCP-decorated tool invisible to search and mis-anchored the references in their
  bodies.
- Python structural reference resolution (`PYTHON_REFERENCE_SYNTAX`): member calls resolve
  `exact` when receiver evidence proves the containing type — typed parameters and locals,
  direct constructor assignments, `self`/`cls` inside the enclosing class, static
  type-name access, and factory calls with an explicit same-file return annotation;
  everything weaker stays honestly `ambiguous`. Unsupported and documented: inherited
  members, union or missing annotations, cross-file factory returns, dynamic receivers,
  import-scope narrowing.
- `synapse_install opencode` no longer adds a `$schema` key to an existing
  `opencode.json` that lacked one.
- `synapse_project_map` excludes namespaces and imports from `top_symbols` entirely and
  aggregates deduplicated namespace names under `namespaces` (`items`, `total`,
  `truncated`), so per-file C# namespaces no longer crowd out or pad the declaration list.
- `synapse_find_references` pages `possible_items` with the same `limit`/`offset` as
  confirmed `items` and reports a matching `possible_page` block, so ambiguous results
  beyond the first page are reachable instead of being re-served from the start. Both
  collections are ordered by file path, line, byte column, then relation id.
- C# file-scoped namespaces (`namespace X;`) scope the rest of the file, so types declared
  under them carry fully-qualified names instead of bare ones.
- `ensure_workspace` stops a live watch daemon before a forced rebuild instead of crashing
  on the watch lock, and a schema upgrade migrates the `relations` table in place.
- MCP and navigation tests no longer touch the user-global Synapse data directory:
  autouse fixtures isolate `SYNAPSE_DATA_DIR` per test.

## [0.4.0] - 2026-07-28

### Security
- Raised the `mcp` floor to `>=1.28.1`, which validates `Host`/`Origin` on the WebSocket
  server transport. Synapse serves over stdio only, so the issue was not reachable here.
- Added a direct `pydantic-settings>=2.14.2` floor. It is transitive via `mcp`, which floors
  it at `>=2.5.2`, so the constraint is stated here to keep the `NestedSecretsSettingsSource`
  symlink-escape fix for downstream installs.

### Added
- Dependabot configuration for the `uv` and `github-actions` ecosystems, and a
  `pip-audit` dependency-audit job in CI.
- Contributor documentation: `CONTRIBUTING.md` with the local quality gate, the
  language-addition path, and the MCP tool contract; `SECURITY.md` with the private
  reporting channel and the local-first threat model; GitHub issue forms and a pull
  request template.
- Global `synapse install <agent>` onboarding with portable user-scoped MCP configuration,
  managed global instructions, and the `synapse-code-context` skill.
- Lazy `synapse_ensure_workspace` initialization plus CLI `init` and read-only `status`
  commands.
- Unified `synapse setup <agent>` onboarding now installs missing grammars, builds the
  workspace index, writes project-scoped MCP configuration and managed instructions, starts
  the watch daemon, and validates the completed integration.
- Installation and MCP tool references under `docs/`.
- Workspace-local configuration at `<workspace>/.synapse/config.json`, unioned with the
  packaged defaults and the global user config. Meant to be committed.
- MCP configuration tools `synapse_get_config`, `synapse_add_ignored_directories`, and
  `synapse_remove_ignored_directories`, so agents configure Synapse through a typed contract
  instead of hand-editing JSON. `synapse_get_config` is self-describing: it returns accepted
  input forms, per-entry provenance, the file writes land in, and when a change takes effect.
- A shared ignore matcher (`core.config.ignores`) used by both the crawler and the watch layer,
  so crawl and watch filter identically.
- `synapse config ignored-dirs` gained `--scope project|global` and `--path`.

### Changed
- Bumped `actions/upload-artifact` and `actions/download-artifact` to `v5` so release
  workflows stop running on the deprecated Node 20 shim.
- Reorganized `core` into cohesive sub-packages — `core.config`, `core.index`, `core.indexing`,
  and `core.languages` — each exposing its public surface through a re-export `__init__.py`.
  The `core.index_*` name prefixes are gone. Internal module paths only; the CLI, the MCP tool
  contracts, and the packaged data layout are unchanged.
- `ignored_directories` entries now accept gitignore-style anchoring: a bare name matches at
  any depth, while `/build` or `src/generated` anchors to the workspace root. Previously any
  separator was rejected.
- **Breaking:** `synapse config ignored-dirs add|remove` now writes the project config by
  default; pass `--scope global` for the previous behavior. The resolved target path is always
  printed.
- **Breaking:** removing a built-in ignored directory now fails with exit code 2 instead of
  silently doing nothing, matching the MCP contract.
- `.synapse` is now a built-in ignored directory.
- Global install is now the canonical user flow; project-scoped setup remains available for
  compatibility and shared repository configuration.
- MCP can expose bootstrap tools for a new workspace, while all query tools require an
  initialized index and healthy daemon.
- MCP startup now restores and verifies the workspace watch daemon before exposing tools;
  daemon health is a hard doctor requirement.
- Codex MCP configuration defaults to project scope, and bare `synapse` displays install help
  instead of starting an unconfigured stdio server.
- Agent instruction snippets now lead with `synapse_ensure_workspace`, cover the full
  navigation tool set, and demote `synapse_index_workspace` to recovery-only, matching the
  skill, server instructions, and tool reference.
- Managed skill files are installed per agent: only Codex receives `agents/openai.yaml`;
  reinstall and removal clean up the legacy copy for other agents.
- MCP tool docstrings document parameter rules (`symbol_id` OR `name`), return shapes,
  valid `kind` values, and cross-tool disambiguation; server instructions now advertise the
  architecture and relation tools.

### Fixed
- Config writes are now atomic (temp file plus rename), so the watch daemon can never read a
  partially written config, and they no longer append `os.linesep` in text mode (which
  produced `\r\r\n` on Windows).
- `synapse doctor` now checks for `synapse_ensure_workspace`, which was missing from its
  expected-tool list despite being the mandatory entry point.
- The watch layer applied directory ignore rules to filenames as well as directories; it now
  matches the crawler exactly.

### Removed
- Unused packaged data: static `mcp-config-template.*` files (configuration is rendered
  programmatically) and the empty Claude Code hooks placeholder.
- `core.config.validate_directory_name` and `core.watch.events.default_normalizer`, both
  superseded by `core.ignores`.

## [0.3.1] - 2026-07-23

### Added
- `synapse --version` reports the installed distribution version.
- Windows support for the detached watch daemon: `synapse watch start` uses
  Windows process-creation flags instead of POSIX sessions on `win32`, and CI
  now runs the full test suite on Windows (Python 3.12).
- Tag-triggered release workflow: pushing a `v*` tag runs the full gate chain,
  verifies the tag matches the project version, rebuilds and smoke-tests the
  wheel, publishes to PyPI via trusted publishing (OIDC), then creates a GitHub
  Release from the matching changelog section and attaches the verified sdist.

### Changed
- Grammar downloads are now explicit through `synapse grammars install`. Indexing
  only loads parsers already present in the local cache and reports a concise setup
  error instead of performing a hidden network request.
- Distribution renamed from `synapse-mcp` to `locker-room-tools-synapse-mcp`;
  the import package (`synapse`) and the `synapse` CLI entry point are
  unchanged.
- `core.index` decomposed into focused modules: `index_schema` (DDL,
  connection lifecycle, atomic replacement), `index_writes` (connection-explicit
  writes), `index_queries` (read projections), and `reference_reconciliation`
  (shared by batch indexing and the watch worker). `SymbolIndex` remains as a
  stable facade; no public API changes.
- MCP server startup and watch commands validate the workspace path up front
  (`require_workspace_path`) instead of creating cache state for nonexistent
  directories.
- Qualified names now use each language's native scope separator (`::` for
  C++/CUDA/Crystal/Perl/Ruby/Rust, `\` for PHP) instead of a hardcoded `.`,
  and reference suffix matching follows the same separator.
- The ALL-CAPS-means-constant heuristic is disabled for case-insensitive and
  uppercase-idiomatic languages (Ada, Assembly, COBOL, Erlang, Fortran,
  Pascal, SQL, Verilog, VHDL), where it misclassified ordinary variables.

### Fixed
- Windows CI runs pytest through the synchronized virtual environment directly,
  with fault handling and full interrupt traces enabled.
- Windows CI installs and validates all native tree-sitter parsers before pytest,
  avoiding first-use extraction races and native loader interrupts during tests.

## [0.3.0] - 2026-07-13

### Added
- FTS5-backed symbol search: prefix matches use a full-text index kept in
  sync by triggers, with a substring fallback; existing databases migrate
  automatically via `PRAGMA user_version`.
- Angular component templates (`*.component.html`) are now detected and
  indexed via the `angular_template` queries.
- `failed_files` count in index stats: unreadable files (dangling symlinks,
  permission errors) are skipped with a warning instead of aborting the run.
- CI (GitHub Actions): lint/type/test matrix on Python 3.12-3.14 plus a
  packaging smoke job that installs the built wheel into a clean venv.

### Fixed
- Wheel now ships tree-sitter query files and adapter data: `queries/` and
  `adapters/` moved into the `synapse` package and are loaded via
  `importlib.resources`. Previous wheels failed with `FileNotFoundError` on
  every parse when installed from PyPI/pip.
- `synapse.__version__` is read from distribution metadata instead of a
  hardcoded, stale string; `synapse doctor` now reports the real version.

### Changed
- Minimum supported Python lowered from 3.14 to 3.12.
- PyPI metadata completed: license (MIT), authors, readme, classifiers,
  project URLs.

## [0.2.4] - 2026-07-12

### Added
- Initial public layout: tree-sitter based indexing across 67 languages,
  SQLite symbol index, 13 MCP tools, polling watch daemon, CLI
  (`index`, `setup`, `serve`, `watch`, `mcp install`, `uninstall`, `doctor`,
  `config`), and adapters for Claude Code, Codex, and OpenCode.
