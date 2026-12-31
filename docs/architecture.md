---
title: Synapse Architecture
description: Follow a request from the local SQLite index through orient and inspect. See when trusted analyzers can verify a path and which JVM lookups require a Python host.
---
# Synapse Architecture

Synapse answers two different questions. **Where does the code show a call?**
The local SQLite index can answer from syntax alone. **Which target does
this build select?** A trusted language analyzer can verify a static target
for a specific build. Neither answer proves what ran at runtime.

<span id="problem-and-solution-summary"></span>

## From a question to source

Suppose `profile` in `routes.py` calls `authenticate` in `auth.py`. When
you ask “Who calls `authenticate`?”, the agent can follow that relationship
with two tool requests.

<div id="architecture-flow">

1. **Index the workspace.** On first use, Synapse applies ignore rules,
   hashes files and parses supported code with local tree-sitter grammars.
   SQLite stores declarations, source ranges, compact handles and structural
   relations. The watcher updates changed files.
2. **Find the declaration.** [`synapse_orient`](tools.md#synapse_orient)
   ranks literal matches for `authenticate`. If several names match,
   the agent selects the handle for the declaration in `auth.py`.
3. **Read the evidence.** [`synapse_inspect`](tools.md#synapse_inspect)
   resolves the handle in one read snapshot. The caller group identifies
   `profile` and the use line in `routes.py`. An import alone belongs
   in the reference groups.

</div>

A handle identifies a declaration. It does not prove that a particular
build calls it. To test the route from `profile` to `authenticate`, pass their
handles to [path inspection](tools.md#following-a-call-path). Check
`coverage.scope`, omissions and search limits before interpreting a miss.

## How the pieces fit together

The agent chooses search terms and interprets the answer. The MCP server
passes requests to Synapse core, which reads the local index and checks
source excerpts against workspace files. The agent carries the handle
from the first request into the second.

![The agent sends terms through MCP to core and receives ranked handles. It sends a handle back for inspection. Core reads one snapshot and returns bounded source and relations through MCP.](diagrams/navigation.svg)

The index and the optional analyzer read the same workspace on separate
schedules. The watcher reconciles edits and removals with SQLite. A monitor
publishes evidence for one set of build inputs. Core checks that evidence
before attaching it to an answer. It never writes it into the index.

![A scan or watcher sweep applies ignores, hashes files and parses changes into SQLite for structural evidence. In trusted projects a local analyzer publishes a generation. Core checks inputs and binds targets for verified evidence.](diagrams/evidence.svg)

See [project structure](project-structure.md) to locate the code,
[watcher lifecycle](#runtime-lifecycle) for startup and recovery, or the
[backend contract](#initial-backend-contract) for evidence formats.

### During an index refresh

After the watcher detects a change, ordinary and compact inspection report
`coverage.relations_index_only = "pending"`. For example, if you change the
call in `routes.py`, inspecting the unchanged `authenticate` declaration
can still list the old caller. Even an empty list may change. The watcher
clears the marker in the transaction that updates the graph. A superseded
update cannot clear a newer marker.

The marker covers stored relations across the workspace. Synapse checks
source excerpts separately. Edits can precede detection, so an unmarked
reply cannot guarantee that the index matches disk. Restart older watcher
processes after upgrading to enable the marker.

### When inspection can show a verified overload

In a trusted C# project, inspect one method with the default options.
If Roslyn has already resolved an ambiguous invocation, Synapse can add
the destination in `published_calls`. For two or three visible calls to
the same ambiguous name, it can instead offer `call_sites` in source order.
The structural `callees` row stays ambiguous.

Pass one [site ID](tools.md#reading-a-verified-c-overload) alone in
`symbols` to open that destination. Inspect the caller again after edits
or a restart. If the evidence is stale, unavailable or too large, the
ordinary reply can omit these fields. Inspection does not start analysis.

## Analysis options

The CLI and plugin servers discover five analyzer families. The host can set `SYNAPSE_TRUSTED_WORKSPACE`
to one canonical absolute root. Only grant it where running project tools
is safe. Neither a repository file nor an MCP argument can grant trust.
The [selector](../src/synapse/core/watch/project.py) normally needs exactly
one recognized root manifest, eligible inputs and compatible local tools.

| CLI family | Root manifest | Analyzer |
| --- | --- | --- |
| C# | One `.csproj` | Roslyn |
| Go | `go.mod` | Go packages and type checker |
| Python | `pyrightconfig.json` | Pyright |
| Rust | `Cargo.toml` | rust-analyzer |
| TypeScript, TSX and checked JavaScript | `tsconfig.json` or `jsconfig.json` | TypeScript compiler |

Trusted [JVM project setup](installation.md#install-for-a-gradle-or-maven-project) captures
Gradle compilation inputs or Maven compiler settings and compile roots.
For one Kotlin-only compilation the compiler plugin reads Kotlin IR.
For mixed or multi-module Kotlin builds, Synapse replays each compilation
in dependency order with its own output directory. Kotlin sees the module's
Java sources and javac sees the Kotlin output. The helper reads static
calls from the resulting class files without loading project classes.
It matches the binary owner and JVM descriptor within the caller's
classpath, then checks the line and declaration against the syntax tree.
Ambiguous origins and source positions yield no verified target.

For multi-module Kotlin/JVM and mixed builds, each module key covers the
build, toolchain identity, source hashes and keys of its classpath modules.
An edit therefore invalidates its dependents transitively. Synapse restores
unchanged class files and Kotlin metadata into a fresh temporary directory
and reads the bytecode again for the new snapshot. Only successful, current
analyses publish outputs. Trust loss or invalid build inputs discard them.
One generation per monitor fits up to 16 MiB of file contents and 8,192
entries. Larger compilations still answer without retaining the outputs.

Synapse saves the model in the host profile. On analysis, javac recompiles
each source set in dependency order in a temporary directory, with annotation
processing disabled. A cross-module call must match the selected class output
and erased method signature. An external JAR can inform overload resolution
without supplying a repository declaration.

For one plain Java project the CLI can instead pass an
[explicit javac monitor](../backends/java/README.md#verify-a-java-call-from-the-cli)
to the server. This disables automatic selection even when setup fails.

A host can explicitly [select projects by manifest](installation.md#select-projects-by-manifest).
Each monitor publishes independently. One monitor must own the entire
verified path, including any waypoint. See [trusted project setup](installation.md#verified-paths-in-trusted-projects)
and the [provider lifecycle](provider-lifecycle.md).

### JVM lookups for Python hosts

An embedding host supplies an approved monitor, the workspace index and
a current snapshot. The CLI does not discover these monitors. A host can
[register monitors for paths](#host-supplied-path-monitors) or use the
following Python APIs directly. Synapse also exposes the javac
lookup through [inspect by position](tools.md#opening-a-saved-java-definition)
when the server has an approved Java monitor.

| Host API | Supported caller and target |
| --- | --- |
| [`inspect_java_call_target`](../backends/java/README.md#go-to-a-fixed-call-target-from-an-embedding-host) | A fixed call inside a Java method, using javac evidence |
| [`inspect_kotlin_java_call_target`](../backends/kotlin/README.md#look-up-a-java-target-from-kotlin) | A direct static Java call from a top-level Kotlin function, using kotlinc evidence |

Both take the caller handle and the invoked name's one-based line and
UTF-8 byte column. Neither needs a proposed target. They read published
evidence without launching analysis and return a handle and up to five
source lines within 1,024 encoded bytes, or a gap. Kotlin class methods
and runtime dispatch are outside this lookup.

## Semantic backend architecture

Verified paths ship as an **experimental option**. The structural watcher
maintains the index while a separate monitor analyzes approved inputs in
the background. Path inspection and [definition lookup](tools.md#opening-a-verified-call-by-position)
can use published evidence. Ordinary inspection remains available during refresh.

### Admission and fallback

A provider reports a location for one generation. The [binder](../src/synapse/core/semantics/evidence.py)
checks current input hashes, source bytes, exact declaration ranges and
conflicts before returning a unique handle. A verified hop also requires
an active call with a unique static target and a matching indexed use and
owner. Provider facts never become rows in the structural graph.

For `mode="path"`, monitor coverage determines which graph Synapse can
search. If no monitor covers a requested language, Synapse uses the index.
Otherwise, one monitor must own the whole path and have a current result.
Check `coverage.scope` alongside the status.

![If no monitor covers a requested language, search the structural index. Otherwise require one owner for both endpoints and any waypoint. Missing ownership or a pending generation means unavailable. A changed generation means stale. Only a current generation permits verified call search.](diagrams/path-admission.svg)

A hit under `indexed-exact-scoped-calls` can include code outside the
build. A hit under `verified-backend-calls` identifies the provider and
the hops it verified. If verification fails, read the source separately
or retry after refresh. Synapse never substitutes an indexed hop for a
missing verified one.

A bounded `not-found` leaves reachability open. Check [path statuses](provider-lifecycle.md#what-a-path-request-sees)
before retrying. A trusted Python host can opt into inline javac evidence.
The [Swift pilot](language-support.md#swift-saved-file-definitions) resolves
saved identifiers in a restricted SwiftPM package. General PHP and Swift
project support and Kotlin member lookup remain experimental research. The implementation
notes below include historical experiments. For supported configurations
use the [language guide](language-support.md).

### Responsibility boundaries

| Responsibility | Owner |
| --- | --- |
| Source ranges, syntax, declarations, enclosing scopes and call expressions | Synapse structural index |
| Name binding, inferred types, overload and trait selection, active build configuration | Language backend |
| Local invocation or artifact decoding, coordinate conversion and capability reporting | Backend adapter |
| Snapshot validation, stable handles, graph admission, traversal, ranking, coverage and budgets | Synapse core |
| Task interpretation, search strategy and conclusions | Agent |

Python hosts adapters for rust-analyzer, Go, Roslyn, TypeScript and
Pyright, plus the explicit JVM monitors. Each adapter manages its own compiler API, index format or
language server connection. Synapse validates the resulting evidence
before adding a call to a path.

### From a backend result to a navigation answer

1. Associate the result with a project, build configuration, source and
   dependency generation, provider and version. Retain the original
   identity and range alongside project-relative half-open UTF-8 byte
   offsets. An adapter reports missing or unsupported information.
2. Verify the snapshot and file bytes, then bind each local destination
   to a unique indexed handle. Preserve static declarations, type evidence,
   possible implementations and ambiguous alternatives as distinct facts.
3. Admit a backend call to a trusted path only when the syntax proves a
   call, the owner matches, and the backend confirms the active use and
   static target for this build. Two active declarations alone cannot
   establish an active call. An implementation candidate cannot establish
   runtime dispatch.
4. On edits or configuration changes, discard stale results, including
   late replies. When the provider is unavailable, keep structural
   navigation usable and report the gap. A known conflict or inactive
   site cannot regain trust through fallback.
5. Return the path with its scope, generation and limits. Keep orientation and
   relation groups structural. Report verified destinations separately.
   Navigation must never trigger downloads or implicitly execute a
   project's build.

Existing language-specific resolvers are in maintenance mode. Retire
their responsibilities incrementally as adapters take over. When an
analyzer lacks a capability, use another existing provider or report
the gap. Do not recreate language semantics in an adapter or fallback.

### Initial backend contract

The internal Python contract lives in `core.semantics`. It supports a
batch of references or facts at selected positions. Each adapter can
provide either capability. A provider does not have to implement a
server, worker lifecycle or a particular wire protocol.

| Value | Meaning |
| --- | --- |
| `Snapshot` | Resolved project root, provider and version, build identity, dependency generation and ordered input hashes captured before analysis. |
| `BatchManifest` | Producer snapshot and SHA-256 of the precise artifact consumed by the adapter. Keep them together across publication. |
| `Location` | Relative file, half-open UTF-8 byte interval and original provider coordinates. |
| `Evidence` | Snapshot, use location, provider symbol or display, role and local destinations. A call also carries its owner. Inactive uses have no destination. References, declarations, types, candidates and alternatives stay distinct. |
| `Binding` | Destination handle, role, owner handle, matching indexed call site where available and any coverage gap. `unverified-site` permits opening a location. `inactive-site` withholds the destination. |
| `CallBatch` | Immutable incoming and outgoing candidates from one published generation, ordered by endpoint file and byte position. An optional set of compiler-selected files belongs to the same generation. |

The [Rust replay](../research/navigation/NATIVE-0.9-12.md) supplies the
same explicit build configuration to rust-analyzer SCIP and LSP. It
matches a selected call to one outgoing hierarchy entry from its owner
and checks the static target against SCIP. A missing entry leaves
activity unknown. Only an explicit inactive diagnostic without a
contradictory call marks a site inactive. When both exports identify
the same [trait method](../research/navigation/NATIVE-0.9-45.md)
at a direct call, retain a declaration even if the method has a
default body. A method in a trait implementation remains a candidate.
Both roles allow inspection of a bound location and exclude the site
from verified paths. Build selection and semantic resolution stay with
the provider.

`core.navigation.inspect_backend_target` checks the current snapshot,
binds and inspects a single destination in one SQLite read transaction,
then checks the snapshot again before returning. The caller must keep
the binding and source reply together. An empty, ambiguous, unsupported,
invalid, conflicting or stale result provides no destination. No backend
fact enters the structural relations table. This initial path is internal.
Ordinary MCP inspection reads structural relations from the index and
can [show published overloads](#when-inspection-can-show-a-verified-overload)
separately.

### Explicit Go package evidence

`core.semantics.GoProducer` runs a separately built [Go helper](../backends/go/main.go)
for a trusted module. The caller first requests `--describe` with the
module root, target OS, architecture and build tags. The description
records the compiler version, package imports, active files, module
versions, replacements and dependency package identities. The caller
captures local Go files, module manifests and the root checksum file
when present. A changed package graph requires a fresh description.

`go/packages` loads typed syntax offline. The helper checks the local
bytes passed to the parser against the snapshot. It uses `typeutil.StaticCallee`
for calls inside named functions. An interface method returned only
by `typeutil.Callee` supplies a declaration with no call edge. Binding
requires exact declaration ranges before checking uniqueness, so a
same-name package and function remain distinct. A path also requires
the indexed call site to belong to the reported owner.

The [dependency control](../research/navigation/NATIVE-0.9-20.md) extends
the [local fixture](../research/navigation/NATIVE-0.9-19.md) with standard
library imports, cached modules and an editable replacement within the
workspace. External calls count as unavailable sites. Only targets in the
main module can enter a path. Missing or incompatible dependencies withhold
the generation. The caller must invalidate external toolchain and cache
changes. Restart the trusted session after changing the external environment.

### Direct Roslyn point queries

`core.semantics.RoslynPoint` accepts absolute paths to a trusted local
.NET host and [prebuilt helper](../backends/roslyn/Program.cs), a relative
C# file and the UTF-8 byte offset of an invocation name. A caller supplies
it as the producer for one `SemanticWorkspace`. Each generation starts a
local process for a single UTF-16 position. A caller must select a new
point when the use moves.

The `net11.0/corelib` helper compiles the supplied texts in memory.
Project evaluation requires a separate [Workspaces helper](../backends/roslyn-project/Program.cs)
and an explicit project path. Only use it on a trusted local project.
MSBuild evaluation can execute project code. Ordinary navigation never
selects a project, restores a package or starts this helper.

The [project control](../research/navigation/NATIVE-0.9-18.md) first runs
`--describe` to obtain the project graph, configuration, framework,
compiler settings, assembly identities and document inventory. That
description is the build identity. The caller captures its files as
snapshot inputs. Each project query loads the graph again and checks
the documents and hashes. The adapter rejects changed descriptions
and incomplete loads.

The [import control](../research/navigation/NATIVE-0.9-22.md) adds
workspace-local files from MSBuild's evaluated imports for each loaded
project. The helper uses a separate design-time evaluation and the same
configuration and framework. A changed or missing captured import
withdraws the old generation. When settings or membership change, the
explicit point caller refreshes the description outside navigation.
The SDK supplies Microsoft.Build at runtime through MSBuildLocator.

Roslyn chooses the static declaration and receiver type. Interface
implementations and ambiguous overloads retain separate roles.
The adapter checks the provider version, point, inputs and ranges, and
keeps both coordinate systems. Look up receiver evidence at the start of
the receiver and method facts at the requested name. Pass a single fact
to `inspect_backend_target` to open its declaration with its role intact.
None of these roles authorizes a path hop. See the [live controls](../research/navigation/NATIVE-0.9-17.md).

### Roslyn project calls

The [cycle 28 control](../research/navigation/NATIVE-0.9-28.md) supplies
`core.semantics.RoslynCalls` to an explicit semantic workspace. It uses
the same evaluated project, provider version and input checks as the
point query. The [project helper](../backends/roslyn-project/CallFact.cs)
asks Roslyn for ordinary invocations and explicit object creation inside
ordinary methods across the loaded documents. It reports the enclosing
declaration, physical name and selected source method or constructor.
Roslyn resolves references
between projects. The adapter converts UTF-16 spans to UTF-8 bytes and
retains the original spans. The shared binder verifies the indexed
owner, source site and unique destination within a read snapshot.

For [conditional C# signatures](../research/navigation/NATIVE-0.9-46.md)
Roslyn can report the physical block shared by the branches. The
structural index can associate that block with the second signature
even when the first is active. The binder requires an exact active
declaration, a unique physical reference and matching block bounds
on the adjacent alternate method. Only the transient call uses the
active owner ID. Traversal and excerpts use the verified block range
for that site. The index and ordinary inspection keep their original
ranges. Missing proof leaves an out-of-range call unbound.

The [constructor replay](../research/navigation/NATIVE-0.9-36.md)
requires an explicit type name and a source constructor declaration
with a block or expression body. Implicit and primary constructors,
target-typed `new` and dynamic construction supply no edge. A unique
`object-creation` reference may point to the selected constructor's
own enclosing type. The binder accepts that refinement and keeps
`object-creation` on the hop. An exact or scoped reference to a
different type or overload still vetoes the edge.

Interface and virtual selections remain declarations. A method group
alone supplies no invocation. External targets and unsupported sites
provide no edges. A compilation error including an ambiguous overload
withholds the batch. A stale input or changed project description also
prevents publication. The [installed project trial](../research/navigation/NATIVE-0.9-29.md)
automates this lifecycle for one explicitly trusted project.

The [two-target control](../research/navigation/NATIVE-0.9-47.md)
showed that the same restore assets and source position can yield
different overloads. At startup a multi-target restore keeps structural
navigation. If a selected project becomes ambiguous, verified paths
become unavailable until a single restored target matches evaluation
again. The server never combines edges from different frameworks.

### TypeScript project calls

The [cycle 30 replay](../research/navigation/NATIVE-0.9-30.md) supplies
`core.semantics.TypeScriptCalls` with trusted external paths to Node,
the helper and TypeScript 6.0.3. The worker sees a captured tree of
local TypeScript, JavaScript and JSON inputs plus compiler libraries. The compiler
reads the root tsconfig, selects sources and resolves modules and
overloads. The helper accepts a named top-level caller and a selected
function symbol with one local implementation. A re-export can change
the target without changing the caller or its spelling.

The adapter checks the compiler version, physical spans and source
spellings. It shares UTF-16 conversion with Roslyn and binds both
endpoints through the ordinary index. Instance dispatch, declaration-only
targets and nested callbacks supply no direct calls. In the
[member call replay](../research/navigation/NATIVE-0.9-37.md), a helper
replaced methods on a locally constructed object while TypeScript still
reported a single original implementation at each call. Compilation errors
withhold the batch. The [installed server trial](../research/navigation/NATIVE-0.9-31.md)
applies the same contract to a trusted root tsconfig.

The [TSX replay](../research/navigation/NATIVE-0.9-51.md) uses the
same compiler for .ts and .tsx. Both input strategies count TSX files
against the capture limit. The same applies to local `.js` inputs.
The helper requires `allowJs` (on by default in `jsconfig.json`) and
`checkJs` for JavaScript and rejects
selected JS files with checking disabled. Each declaration still binds through the
grammar for its indexed file. A call expression inside a JSX attribute
can contribute a hop. A JSX tag, a callback passed as a value and an
implicit JSX factory invocation supply no explicit call site.

### Python project calls

The [cycle 32 replay](../research/navigation/NATIVE-0.9-32.md) supplies
`core.semantics.PyrightCalls` to an explicit semantic workspace. Its
snapshot includes the host interpreter path, a root pyrightconfig.json,
Python files and stubs. The adapter stages those bytes in a temporary
directory and starts a pinned external Pyright language server. Rust and
Python share the [stdio transport](../src/synapse/core/semantics/lsp.py)
and cancellable process lifetime. Each adapter owns its settings,
coordinate checks and admission rules.

Pyright resolves imports and reports outgoing calls. Synapse checks
the owner's selection range, physical call name and local destination
against syntax in the same capture. A direct name call may originate in
a module function or an ordinary method declared directly in a top-level
class. The [method caller replay](../research/navigation/NATIVE-0.9-35.md)
checks that only a single module function with a body can be the target.
Decorated classes and functions, nested definitions, async functions,
generators, stubs and receiver dispatch remain outside this path.
A diagnostic error withholds the batch. The
[installed Python trial](../research/navigation/NATIVE-0.9-33.md)
applies this contract to a supported trusted project.

The [diagnostic replay](../research/navigation/NATIVE-0.9-72.md)
tested retaining calls when the caller, intervening imports and target
had no errors. A package initializer reassigned an exported name in
response to an error in a different module. The candidate kept the
original destination. The adapter therefore retains the project-wide
diagnostic check. Even a valid configuration can trigger reassignment,
so a successful check cannot establish runtime dispatch.

The [reassignment check](../research/navigation/NATIVE-0.9-73.md)
compares references at each imported name with captured assignments
of the form `module.name = value`. Pyright can group aliases from two
modules exporting the same function. The receiver must resolve uniquely
to the same module location as the import, and Pyright must mark the
exact attribute span as a write. Such a write withholds that hop even
inside a conditional. Synapse never infers which replacement runs.
The check covers simple identifier receivers in captured Python source.
It does not detect arbitrary runtime mutation.

### Explicit Rust producer

`core.semantics.RustProducer` is an internal callable supplied to
`SemanticWorkspace` for one explicitly trusted Cargo root. The caller
selects absolute paths to rust-analyzer, Node and the directory holding
the local SCIP decoder modules. The caller also supplies the provider
version and an input callback returning serialized analyzer settings
and project-relative file bytes. See the [local example and limits](../research/navigation/NATIVE-0.9-15.md#activation).

The worker checks the declared manifest and sends the same configuration
to the SCIP export and a single UTF-8 LSP session for that generation.
For [non-default feature selection](../research/navigation/NATIVE-0.9-23.md)
it first runs `cargo metadata --frozen` with the selected target and
features. Cargo must be available on the trusted PATH with an up-to-date
lockfile and a populated offline cache. Failure withholds the generation.
This checks feature resolution only. It cannot certify that a build compiles.
It reads Rust reference positions and enclosing declaration ranges from
the structural index. Syntax supplies declaration name coordinates.
The analyzer determines build membership and targets. Only owners with
a corresponding SCIP use need a hierarchy query. Structural references
without a matching use remain uncovered.

After export, the producer [waits for the structural writer](../research/navigation/NATIVE-0.9-16.md)
when a declared Rust file selected by the crawler is missing from the
index or its hash differs. Each probe checks the complete selection
and reads sites in one snapshot. The worker keeps the decoded export
and releases SQLite between probes. A newer generation or shutdown
cancels the wait. If the writer stalls, semantic evidence stays unavailable.

The producer sets Cargo offline and disables rustup automatic installation
in its child environment. The selected tools and project build scripts
must be trusted. Export, decoding and LSP requests share a 180-second
timeout that excludes the index wait. The producer uses temporary
artifacts and responds to cancellation during each stage.
Only the background worker runs the producer. The
[installed Rust experiment](../research/navigation/NATIVE-0.9-27.md)
also checks frozen metadata for the default build. It requires the
selected Cargo workspace root to match the trusted directory, and
local package manifests and target sources to belong to the captured
inventory. The worker redirects Cargo output to a temporary directory
outside the project for each generation. It waits for the first index
if the export completes before the first navigation request.

### Internal path inspection

`core.navigation.inspect_backend_path` accepts a path request and an
explicit `SemanticWorkspace`. The worker publishes the point facts and
call candidates together. Only single call facts with one owner and one
target enter the candidate lists. The generation and the indexed use
coordinates must match. Binding runs during traversal under one SQLite
read transaction. It requires a unique indexed reference at the site
whose caller matches the verified owner. A conflicting resolution vetoes
the hop. No provider relation is persisted.

The [live replay](../research/navigation/NATIVE-0.9-14.md) uses the same
directed search, optional intermediate symbol, source excerpts and
budgets as structural inspection. This path uses provider evidence alone.
Coverage identifies the provider, version, generation, exclusions and
limits. Each hop identifies its byte column and backend origin. A miss
leaves reachability unknown. An unpublished generation returns
`unavailable`. A changed generation discards the entire response,
including excerpts, and returns `stale`. A search that finds no route
and encounters a stale binding also returns `stale`. The structural
index can lag a newly published generation. Ordinary inspection remains
independently available.

### Host-supplied path monitors

An embedding host can supply an unstarted
`SemanticWorkspace` and explicitly select a companion provider. For
example, to verify Java and TypeScript calls in the same stdio session,
set `SYNAPSE_TRUSTED_WORKSPACE` in the host to the canonical absolute
root. Prepare the [javac helper](../backends/java/README.md) and
[TypeScript tools](installation.md#offline-typescript-and-python-tools)
outside the project. The following example uses host-controlled `Path`
values, a root `tsconfig.json` and one class-only JAR.

```python
from synapse.core.watch import javac_workspace
from synapse.mcp.server import run

java = javac_workspace(
    root,
    java=jdk_bin / "java",
    helper=helper_dir / "SynapseJavac.class",
    sources=("Parcel.java", "Rates.java"),
    dependency=dependency_jar,
)
run(root, approved_monitors=(java,), approved_manifests=("tsconfig.json",))
```

Pass the monitor directly. The server owns startup, cancellation and
shutdown. For a caller-managed lifetime, use
`approved_workspace(root, ("tsconfig.json",), monitors=(java,))` from
`synapse.core.watch`. Check for `None` before entering `group.watch()`.
A mismatched grant, foreign monitor or replaced root invalidates selection.

With supplied monitors, omit `approved_manifests` to run only those
monitors. To add project backends, pass one [manifest per family](installation.md#select-projects-by-manifest).
No Java tools or source lists are discovered from the checkout.

Overlapping claims block each conflicting monitor's entire language
scope before companion tools are probed. A missing companion stays
blocked. Other owners can still publish independent generations. A
verified path must stay with one owner, including its waypoint. See the
[monitor selection rules](../src/synapse/core/watch/project.py).

### MCP path integration

The [in-memory MCP control](../research/navigation/NATIVE-0.9-24.md)
passes a caller-owned `SemanticWorkspace` to `register_tools` on first
registration. The caller declares the provider's `path_languages` and owns the
watch context. Registration alone starts no work.

For `synapse_inspect(mode="path")`, core checks
the resolved root and the indexed language of the endpoints and optional
intermediate symbol within one read session. A different root or a
selection wholly outside the provider's languages keeps structural
routing. Partial overlap yields `unavailable`. TS and TSX can share a
single TypeScript generation. For matching requests, pending
or stale evidence and provider misses cannot trigger structural fallback.
For `mode="definition"`, the caller selects the provider in the granted
root. Missing or stale evidence yields `definition_rejected`. Orientation
and the relation groups in ordinary inspection remain structural.

The [stdio control](../research/navigation/NATIVE-0.9-25.md) places
the watch context around a test server's stdio loop. On ordinary client
disconnect, EOF lets that caller cancel the active analysis and join
its worker. The shared structural watcher has a separate lifetime.
The control verifies POSIX process group cleanup on macOS. A new
server starts with a new semantic generation.

The [installed server experiment](../research/navigation/NATIVE-0.9-26.md)
moves ownership into the stdio entry point. The host may grant trust
to one canonical workspace path through `SYNAPSE_TRUSTED_WORKSPACE`.
Only the configured root is eligible. A different root supplied to a
tool cannot extend that grant. The [core selector](../src/synapse/core/watch/project.py)
recognizes a single root manifest for Go, Rust, C#, TypeScript or Python. A root with
multiple recognized manifests stays structural by default. A host can
select a single workspace-relative C# entry project with
`--approve-manifest Api/Api.csproj`. The workspace root stays fixed.
For installed clients, `backend start --project Api/Api.csproj --trust`
passes `SYNAPSE_CSHARP_PROJECT` alongside the exact workspace grant to the
child process. The server uses this selection only without explicit server
manifests or monitors. An invalid selection disables automatic discovery.
The selector reads the entry project's adjacent restore assets, rechecks
the approved path on refresh and captures inputs across the trusted root.
A host can also
[select projects by manifest](installation.md#select-projects-by-manifest)
under the same exact root grant. Each project has its own monitor.

For [independent Go modules](installation.md#independent-go-modules), the
host reserves the selected direct child directories before analysis. Each
monitor captures repository-relative paths, strips its directory prefix
for the isolated helper and restores it on selected files and locations.
The caller, endpoints and waypoint must resolve to one owner in a single
index snapshot. Losing a module does not transfer its files to a sibling.
The shared `go.work` mode still uses one monitor for the entire build.

Paths spanning owners are unavailable, and unclaimed languages stay
structural. The host provisions tools outside the
checkout. Each startup probe has a two-second timeout. Missing tools
or failed probes leave the ordinary server intact. Neither installation
nor navigation downloads project dependencies.

For a Codex plugin server launched inside the plugin cache, the
[session](../src/synapse/mcp/workspace.py) captures the host's grant
without treating it as the current directory. Each tool must receive
an absolute workspace path. A canonical grant enables the definition
schema without probing tools. The first regular orientation, path or
definition request for that root selects the provider once under a lock.
Only the monitor schedules analysis. A failed selection leaves structural
navigation available until restart. The server closes its monitor on stdio
exit. Unrelated requests never select a provider or receive its evidence.

For [shell navigation](tools.md#follow-a-call-from-the-shell), only an
explicit `--definition` request selects a provider. The CLI or its
compatible local watch session captures the saved inputs and runs one
lookup outside the index transaction. The watcher can reuse its last
publication for up to a minute between requests with the same workspace
identity, provider, version, build and input hashes. Each lookup checks
approval, selects the installed helper again and binds against the
current index. The watch control loop
stays available during analysis. A concurrent lookup in the same session
can return `pending`. No compiler facts are stored on disk by the watcher.

The [installed selector](../research/navigation/NATIVE-0.9-64.md)
reads the active file for the selected family once at selection time.
An absent file keeps the fixed layout. A malformed file, linked path,
missing target or failed probe leaves the workspace structural. The
Rust analyzer and decoder share one selection, as do the TypeScript
compiler and driver. Rust scratch directories stay outside the bundle.
See the [host layout](installation.md#optional-tool-directories).

A managed Go helper can carry a host-selected
[SDK path](installation.md#optional-go-sdk-path). The trusted selector
checks the external SDK against the helper at startup. The probe,
package description and export receive the same GOROOT through
child process environments. No SDK lookup runs on behalf of an
untrusted project. A rejected record disables verified calls for that
session. Only absence preserves the previous managed lookup.

Roslyn and Pyright each use a complete
directory. The [incomplete installation replay](../research/navigation/NATIVE-0.9-63.md)
showed that Roslyn's `--info` probe can succeed without its MSBuild
host. The selector checks the managed .NET build host DLL before
launching Roslyn. Restore assets and project eligibility still apply.
MSBuild can still write design-time output under the project's `obj/`.

A [research launcher](../research/navigation/NATIVE-0.9-57.md)
tested external tools from explicitly approved directories. Its results
assume those files remain stable for the lifetime of the server.
The [replacement replay](../research/navigation/NATIVE-0.9-58.md)
shows why. A single Rust job can open the analyzer path separately for
SCIP and LSP while retaining the version selected at startup. Keep
active tool directories intact when staging an upgrade. The
[launch replay](../research/navigation/NATIVE-0.9-59.md) also exercised
changes to the Node launcher, SCIP decoder, TS driver and compiler
library. A final file check alone cannot guarantee which files a
child process will use. The [activation replay](../research/navigation/NATIVE-0.9-60.md)
selected a versioned directory once per stdio server. Switching the
active file or rolling it back affected only new sessions. Keep
each selected directory intact until its last user exits. The
[family replay](../research/navigation/NATIVE-0.9-61.md) gave Rust
and TypeScript independent active files. Its launcher used the fixed
layout only when the corresponding file was absent. An invalid
selection left the affected family structural. Staging and switching
remain outside normal navigation.

The [mixed workspace replay](../research/navigation/NATIVE-0.9-65.md)
shows why the watch inventory cannot establish build membership.
Editing a nested Go module invalidated the outer generation even
though the outer build excluded that module. A path miss in the outer
session cannot rule out a call in the nested project.

The [Go path check](../research/navigation/NATIVE-0.9-67.md) keeps
the validated compiler file set with each published call batch.
After resolving distinct selectors, path inspection reports
`outside-build` for files excluded by that generation. The final
freshness check still discards a late result. Providers without a
file selection retain their previous behavior. An empty set and
unknown membership have different meanings.

The monitor captures local Go files, manifests and checksums. The worker
requests a fresh description with no extra tags, checks the selected
target, then requires the export to match that description. A module edit
can change the generation without changing a single source file. Each
trusted server owns its worker through stdio shutdown. The worker
assumes stable external tools and caches.

For Cargo the host checks the analyzer's SCIP support, decoder imports
and local toolchain. The build uses the host target and default features,
explicit debug assertions, no test configuration and no procedural macro
expansion. The monitor tracks Rust sources, TOML files, Cargo.lock,
rust-toolchain and the root .cargo/config. Build scripts can execute code
and read arbitrary data. The inventory cannot guarantee freshness for
undeclared build inputs. Projects with external path dependencies are
outside this experiment. [Rust standard library metadata](../research/navigation/NATIVE-0.9-43.md)
also depends on the host Cargo cache. Missing entries can reduce both
SCIP and call hierarchy coverage without failing the project build.
Cache changes are outside the monitored inputs. Keep the
[offline toolchain check](../research/navigation/NATIVE-0.9-44.md)
in host provisioning. Both missing sources and incomplete metadata
permit useful verified calls. Neither condition identifies a specific
invalid edge or justifies rejecting the entire export.

Even with a complete toolchain, the [Rust membership replay](../research/navigation/NATIVE-0.9-70.md)
found a callable function in an `include!` file with no SCIP document.
The dependency list and a linked executable confirmed the function's
presence. Rust publishes verified calls and leaves file membership
unknown. Only the offline replay invokes rustc to obtain a comparison.

For C# the selector requires a root SDK project with one framework in
`obj/project.assets.json`. It checks the external .NET host and helper
protocol before binding the session. A background worker obtains a fresh
Debug description for each input generation. It compares evaluated
frameworks and project links to restore assets, then requires the call
export to match the evaluated graph, file inventory and captured hashes.
MSBuild can generate local design-time files. Changes during the load
invalidate the generation and cause a fresh attempt.

The monitor tracks candidate documents and build inputs including new
or removed `.cs`, `.props` and `.targets` files. Only evaluated C# documents
can supply call sites. The [Roslyn document check](../research/navigation/NATIVE-0.9-68.md)
uses the union of workspace documents from the entry project and
its loaded references. The helper includes the same document list in
the description and the call export. Local imports can have a `.cs`
suffix, so the broader hash inventory alone cannot prove membership.
Managed selection requires `synapse-roslyn/2` at startup and in the
evaluated build on both loads. Earlier helpers leave the session structural.
An evaluated local input outside the captured set withholds the batch.

An MSBuild [existence condition](../research/navigation/NATIVE-0.9-78.md)
can change the document list while every captured byte stays the same.
The C# monitor sorts the existing directory walk and hashes each relative
directory path, file names and symbolic link names. The digest participates in the
snapshot check before publication and reads. The Roslyn adapter removes
it before requesting the build description. The helper receives the
same build keys and file hashes as before. No additional file contents
are read. The check skips `.git` subtrees, can invalidate on unrelated
additions and cannot detect changes to the contents of an untracked file
whose name stays the same.

For local project XML and local imports the helper checks simple literal
relative `Exists` conditions, including an optional
`$(MSBuildThisFileDirectory)` prefix. Linked components, unsupported
conditions and explicit external imports from local XML withhold the
batch.
It does not track arbitrary MSBuild property functions or SDK internals.
A typed failure supplies `unsupported-inputs` in path coverage. Other
failures supply `analysis-failed` and an outstanding refresh supplies
`pending`. Raw provider messages stay out of path responses.

The [inherited settings replay](../research/navigation/NATIVE-0.9-75.md)
showed that a parent MSBuild file can switch an overload while the
captured bytes stay identical. At startup and each snapshot check,
`_restored_build` checks the two default paths `Directory.Build.props`
and `Directory.Build.targets` in each ancestor with `lstat`. Any entry or
lookup error other than a missing file prevents publication. This
requires no directory enumeration, content reads or parent watch.
A local file can import a parent explicitly, so a matching local name
does not bypass the check. External SDK, package cache and other import changes
require a restart. No navigation request evaluates MSBuild or restores
packages. Project trust remains necessary because evaluation can run code.

For small TypeScript projects the selector captures local .ts, .tsx, .js and .json candidates,
including declarations, base configurations, package metadata and
files outside the initial program. The [dependency trial](../research/navigation/NATIVE-0.9-38.md)
also captures every regular file under project-local node_modules,
including unused packages and nested candidates. It skips .git.
Each capture accepts up to 2,048 inputs and 8 MiB total. A dependency
capture requires a root package.json to bound package lookup.
The startup probe uses the pinned
compiler to check the configuration and module graph against this tree.
Only the external compiler's standard libraries come from disk in the
compiler host. There is no emit, dependency installation or execution
of project scripts. The worker repeats the checks and computes calls
from one captured generation. New candidate files can redirect a path.
Only declaration files from node_modules can enter the TypeScript
program. A resolved JavaScript dependency without declarations or a
package implementation selected as a source file prevents admission.
The adapter rejects dependency paths at both ends of a call. Checking
the whole capture before serving a path also detects new packages in
directories omitted by structural indexing.

The [TypeScript helper](../backends/typescript/calls.cjs) exports
the workspace paths from `program.getSourceFiles()` alongside calls.
Both capture paths [check the same list](../research/navigation/NATIVE-0.9-69.md)
against the captured inputs before publishing it with that generation.
It includes imported files and declarations. Compiler libraries stay
external. A project file can be read without joining the program, and a
file excluded from root discovery can join through an import. Call sites,
owners and targets must belong to the program and still pass the local
implementation checks. Older helpers leave membership unknown.

For [larger TypeScript projects](../research/navigation/NATIVE-0.9-42.md)
on POSIX, the selector checks aggregate input sizes before reading
project content. Only a tree above 8 MiB can enter selective discovery.
The helper must advertise `synapse-typescript/discover/1` and the
pinned version. An older helper still supports its existing small
projects. A missing grant, failed probe or unsupported inventory
keeps the server structural.

The [TypeScript workspace](../src/synapse/core/watch/typescript.py)
retains up to 2,048 names, including directories. The worker gives
the compiler the inventory and answers requests for regular files
up to 8 MiB in total. It opens components relative to directory
descriptors, rejects links and rechecks file identity and metadata.
One compiler invocation selects the sources and produces calls.
Before publication and on reuse, the monitor checks membership
and selected bytes. A stale read withdraws the graph. The next
monitor pass schedules work outside the request. A transient process
failure gets one retry. A failed job then waits for a membership or
file metadata change. Shutdown cancels discovery and reaps the child.
The checks do not provide an atomic filesystem snapshot.

Python uses the same capture limits for .py, .pyi and the root
pyrightconfig.json. The selector checks the external Pyright package
and CLI version. The worker uses the server interpreter. A project
environment, competing manifest, link or unsupported configuration
prevents selection at startup. Configured search and stub directories
must exist in the capture. The worker analyzes a temporary copy and
never imports project modules to discover calls. Interpreter packages
and host tools must remain stable for the session. A change to a local
stub, search path or re-export invalidates the whole generation.

The [Python scope replay](../research/navigation/NATIVE-0.9-71.md)
traced the adapter opening every captured source and stub in Pyright.
Changing `extraPaths` redirected an import while both copies of the
module still supplied verified calls. A diagnostic error in an
unimported file withheld the entire batch. Python leaves file membership
unknown because import selection only describes a particular binding.

The [environment replay](../research/navigation/NATIVE-0.9-48.md)
found that an external re-export can select a local target. Replacing
its package leaves the interpreter path and captured inputs unchanged.
An external stub can also disagree with the runtime implementation.

The [import check](../research/navigation/NATIVE-0.9-49.md) asks
Pyright for document highlights at the call. A same-file call needs
the exact function declaration. For a top-level from-import the
adapter records the syntax positions of the binding, module and
original name. Pyright supplies the module definition and references
for the original name. Only a unique captured Python source module
can continue the chain. The final declaration must agree with the
call hierarchy. Missing, ambiguous, cyclic, external or stub-mediated
chains leave that site unverified. Project diagnostics still apply
to the entire batch. Keep the stable host environment requirement.

### Freshness during migration

Preserve the time from saving a file to seeing its updated structural
source. Track time to refreshed semantic evidence separately. The
watcher and structural reader must continue while a provider is absent,
busy or restarting. Never wait for a batch export on a navigation call.

The host owns the current generation. Invalidate affected evidence on
a source, dependency or build change before scheduling fresh analysis.
An outstanding request may finish after another edit. Publish it only
if its snapshot still matches. Independently check the indexed hashes
and live bytes at the use and destination. Those two checks alone cannot
detect a dependency-only edit.

The internal `core.watch.SemanticWorkspace` runs only inside an explicit
`watch()` context. It owns one project and provider. Its input callback
supplies the build identity and all files that can affect the result.
External dependency changes outside that inventory require a new build
identity or an explicit `invalidate()`. The host checks for workspace
replacement and reconciles the inventory on a timer as well as native
wakeups. A lost native stream withdraws the published batch.

A single background worker runs the supplied producer. The host signals
cancellation on replacement, cancels queued obsolete jobs and rechecks
the requested generation and inputs before publication. A failed
producer leaves no evidence until an input change or explicit retry.
Shutdown waits for a running producer to cooperate or finish.

Use `workspace.at(file, offset)` and pass `workspace.current` to
`inspect_backend_target`. These internal reads recheck the full declared
inventory. They never run a producer. Scoped path queries use the same
freshness checks. The structural watcher remains independent.

## Normalized symbol model

Synapse normalizes language-specific syntax into an idiomatic, language-agnostic set of
symbol kinds such as namespace, package, module, class, interface, struct, record, enum,
type, function, method, constructor, property, field, variable, constant, and import.

Each normalized symbol also carries provenance metadata: `source` records how it was
produced (for example, tree-sitter or a heuristic layered on top of tree-sitter), and
`confidence` records how trustworthy that extraction is. Tree-sitter queries stay
declarative and language-specific; `core` receives only normalized symbols and relations.

## Model deviations

The implementation uses `SourceFile.project_root` and `Symbol.file_path` in place of the
brief's `workspace_id` and `file_id`. These are functional equivalents (a file is identified by
its workspace-relative path, scoped by the workspace root) and are not renamed.

## Structure and dependency rule

Synapse keeps a single boundary: core logic versus presentation.

```text
MCP presentation (FastMCP tools) ──► Core (model, parsing, indexing, querying)
```

- `core` holds the symbol model and the parse/index/query logic. It never imports `mcp`.
- `mcp` is a thin FastMCP layer that delegates to `core`.

Extract common interfaces from concrete implementations. Keep provider
types and transport details out of navigation and MCP.

## Component responsibilities

Each `core` sub-package exposes its public surface through a re-export `__init__.py`. Callers
import from the package (`core.index`, `core.languages`); the submodules named below are the
package's internal decomposition, not separate import targets.

- **`core.models`**: the normalized idiomatic symbol model, provenance metadata, and relation types.
- **`core.languages`**: the language seam. `registry` holds the supported language registry,
  extension detection, and tree-sitter naming; `grammars` loads C# from the official grammar wheel and
  other parsers from the local language-pack cache;
  `grammar_install` performs explicit installation; `queries` resolves `.scm` query files by
  language and query name.
- **`core.indexing`**: the ingest pipeline. `crawler` discovers indexable files and hashes them,
  `parser` parses with tree-sitter and maps captures to symbols, `pipeline` orchestrates
  crawl → hash → parse → upsert, and `references` reconciles reference edges.
  Indexing combines the language's symbol and reference patterns in one query.
  Each parse owns its cursor. Pattern indices separate declarations from uses.
  Ordered declarations retain active containers, and ordered usages select the
  narrowest containing symbol by byte range. Standalone extraction can still
  request just one pattern set.
- **`core.workspace`**: derives per-workspace storage paths and persists workspace metadata.
- **`core.index`**: the SQLite symbol index. `symbol_index` is the entry object; `schema`,
  `writes`, and `reads` hold schema/lifecycle, connection-explicit writes, and read projections.
  `repo_map` materializes a deterministic repository map — bounded directory areas
  (a trie partition with chain collapse, at most 12 areas), likely entrypoints
  (generic naming conventions only), trusted central declarations per area
  (exact/scoped incoming references only), and cross-area bridges (exact/scoped
  cross-file references plus declared-import segment matches) — stored as one JSON
  blob in `index_meta` under its own derivation-version key. It is recomputed
  inside the write transaction after every full and incremental index run; a
  version bump invalidates stored maps without forcing a workspace reindex, and
  readers derive a missing map live on their snapshot without writing.
- **`core.config`**: `settings` resolves ignore rules across three ordered layers — packaged
  defaults, global, project — and owns atomic writes. `ignores` is the shared gitignore-style
  matcher used by both the crawler and the watch layer, so crawl and watch filter identically.
  `ignore_presets` holds the packaged ecosystem templates, marker-file detection, and the
  first-run bootstrap.
- **`core.navigation`**: the deterministic two-call navigation contract behind
  `synapse_orient` and `synapse_inspect`. Synapse supplies compact structural
  evidence; the agent supplies semantic interpretation, query expansion,
  investigation planning, and synthesis — there is no natural-language keyword,
  intent, alignment, cluster, or adaptive-projection inference in core.
  Modules: literal term-to-declaration matching primitives with a simple crowd
  limit (`matching`), batched one-hop relation retrieval plus the stored-edge
  trust policy — containment and exact/scoped references are trusted, unique-name
  and unclassified stay heuristic, stored resolution and confidence are carried
  verbatim (`traversal`), ranked orientation (`orient`), one-snapshot batch
  inspection (`inspection`), stateless source-continuation tokens and their
  span/content fingerprint validation (`continuation`), shared payload plumbing — a
  deduplicated file table rebuilt on every assembly pass and compact symbol
  references (`render`), and the
  deterministic output budget with explicit truncation metadata (`budget`).
  Every read runs on one consistent SQLite snapshot via `SymbolIndex.read_session()`.
  Orientation evaluates up to 12 caller-supplied terms literally through
  exact-name, prefix/substring (at snake/camel word starts), literal-path,
  trusted-centrality, entrypoint, and repository-map signals; a term whose
  workspace-wide declaration-match count exceeds `max(25, symbols/100)` is
  reported as crowded and its non-exact candidates demote to weak evidence.
  The MCP layer requests packed orientation. After budget enforcement,
  the core reuses surviving rows and their indexed qualified names for
  same-file collisions. It shares the field order across strong and weak
  matches only when the representation fits the original reply length.
  Core callers retain object rows by default.
  Production ranks before tests and generated code. Name retrieval and path
  retrieval are separate channels — the name channel never matches file paths, so
  path-only rows cannot crowd out real name matches — and matched files are
  returned explicitly, including files with no indexed declarations, so every
  `files` row is referenced by a payload entry. Empty terms explicitly request
  repository-map orientation, which also projects a bounded set of trusted
  cross-area `bridges` addressed by area index; bridge examples are the first
  thing budget pressure removes. Inspection resolves 1–8 compact handles or
  stable IDs, retrieves one hop of incoming/outgoing relations in batched reads,
  groups references by far endpoint **and** call evidence, bounds source slices
  initially at 40 lines (up to 80 when a complete body fits after evidence
  selection) and relation groups at 12 per direction with visible
  totals and omitted counts. Unresolved incoming references remain hypotheses.
  An optional focus changes projection order and defers reductions to selected
  sections. A single anchor can double the relevant section cap under the
  same wire budget. See [inspection focus](tools.md#choosing-an-inspection-focus).
  Two opt-in [inspection modes](tools.md#following-a-call-path) share the same
  read snapshot and output budget. Call-path traversal reads a bounded
  adjacency prefix from the caller or callee index. Both searches share
  the node and depth limits. Reverse reads verify each site against the
  caller's file, language and declaration span before joining paths.
  Source-focused paths use a bounded POSIX read per caller file, validate
  its indexed hash and site spelling, merge overlapping windows and drop
  excerpts before sacrificing the path. Python snippets parse a bounded
  hash-verified file using a locally installed grammar. Optional one-based
  UTF-8 byte columns distinguish callee identifiers on the same line.
  Known-line inspection verifies the source window first. It uses spare
  response space for call names and byte columns from the same index
  snapshot, filtered by owner, line and the language's call usage kinds.
  This lookup runs without an analyzer and leaves destinations unresolved.
  Inspection renders each relation group as an endpoint row under `group_fields`.
  Nested sites and standalone hypotheses use `site_fields`. Each header appears
  only while a corresponding row survives budget trimming. Missing fields occupy
  a `null` slot. Only the trailing `more` count is omitted when zero.
  Encoding happens before budget enforcement so additional evidence can fit
  without changing the existing caps or priority order.
  Call semantics are evidence-based, never inferred from a declaration kind: a
  site is a call only when its stored `usage_kind` is one the language advertises
  in `LanguageSpec.call_usage_kinds` (C#, TypeScript, TSX, and JavaScript:
  `invocation`, `object-creation`; Python, C, Go and Rust: `invocation`). Everything else is
  neutral `refs_in`/`refs_out` carrying
  its usage kind verbatim, and an endpoint with both call and non-call sites
  splits into two groups rather than upgrading the non-call ones. Because call
  evidence is judged against the language the indexer recorded for the file the
  usage was written in, a language advertising no call kinds yields no callers or
  callees at all — which `coverage.extraction[].call_kinds: []` states outright.
  Bidirectional call-path search checks at most 128 candidate rows per
  expanded node. It skips an incoming list that exceeds that bound and
  continues forward. For 129 to 1,024 outgoing rows it ranks trusted
  resolutions and possible joins to the other side first, then uses line
  and relation ID. Call usage, source ranges and trust still require
  validation. Larger lists are skipped. A final reverse join can recover
  a missed edge if forward expansion stalls. Coverage reports the scan
  ceiling and any fan-in or fan-out cap. A missed path under these bounds
  cannot establish disconnection.
  Compact handles (`s_` + 22 base64url chars of a 128-bit blake2b digest of the
  stable ID) are stored in the index under a unique constraint — a collision
  fails indexing explicitly — and backfilled by a schema migration; stable IDs
  stay canonical internally.
  Budgets are maxima, not padding targets: orientation defaults to 800 estimated
  tokens (clamped 400–1200), inspection to 2400 (clamped 500–4000, the public
  ceiling). Core callers choose a budget; the MCP tools deliberately do not
  expose one, so an agent cannot maximize it. The token budget is an estimate
  at 4 chars/token; the hard
  guarantee is a character cap of `token_budget * 4` on the exact serialized
  result, enforced through deterministic drop steps (weakest evidence first;
  caller/callee groups shrink to a compact navigation set before any selected
  source is removed; the first-requested symbol degrades last), then a minimal
  envelope, then a fixed truncation-only envelope. `payload_complete` reports payload truncation only;
  coverage counts report evidence bounds; task completeness is never claimed.
- **`mcp.server` / `mcp.tools` / `mcp.profiles` / `mcp.workspace` / `mcp.instructions`**
  (`workspace` resolves the default workspace root, `instructions` holds the server
  handshake text): expose deterministic, token-frugal
  tools to agents through profile-tiered registration (`synapse serve --profile
  default|full`). The default profile is exactly the two-call navigation surface
  (`synapse_orient`, `synapse_inspect`) — both delegate the whole readiness
  decision to `core.lifecycle`, which repairs a workspace
  that has no index, is not ready, or carries a stale reference fingerprint.
  Navigation uses locally installed grammars for the workspace's source files
  and reports missing required parsers. The full profile adds `synapse_ensure_workspace`,
  `synapse_index_workspace`, `synapse_search_symbols`, `synapse_get_definition`,
  `synapse_get_file_outline`, `synapse_get_dependencies`,
  `synapse_workspace_stats`, `synapse_project_map`, `synapse_get_file_dependencies`,
  `synapse_get_symbol_context`, `synapse_find_references`,
  `synapse_related_symbols`, `synapse_compact_context`,
  `synapse_watch_status`, `synapse_get_config`, `synapse_add_ignored_directories`,
  and `synapse_remove_ignored_directories` (19 tools total).
  The navigation tools return one compact JSON string so the token budget binds the
  exact wire payload; query tools return a uniform `{found: false, ...}` envelope
  instead of `None` so not-found never serializes as an empty result.
  Relations populated during indexing are `CONTAINS` (resolved member edges), `IMPORTS`
  (unresolved import target name), and `REFERENCES` (usage edges from reference queries).
  The 0.8.0 fallback resolves references using syntax and structure.
  `core.indexing.resolution` binds a reference as `exact` only when the source syntax plus
  the indexed declarations prove one target — a fully-qualified name, an unambiguous dotted
  suffix, or a member reached through a receiver whose type is declared in the source.
  Receiver evidence includes explicitly typed locals and parameters, direct
  constructor-call assignments, `self`/`cls` inside the enclosing type, static
  type-name access, and factory calls whose declaration carries an explicit,
  same-file, resolvable return annotation (C# and Python both provide
  `LanguageSpec.reference_syntax`). Value-position proofs are conservative:
  a constructor call or static type-name access resolves only when no same-name
  non-type declaration contests the name and no local binding shadows the
  chain's root — assignments, untyped and lambda parameters, `def` statements,
  loop and comprehension targets, `with`/`except ... as` targets, walrus
  bindings, and import aliases (`import x as y`, `from m import x as y`) all
  count as shadows; annotation positions keep
  the type-kind gate because the syntax there already proves a type is meant.
  A rebinding in a conditional or loop block of the same variable frame voids an
  earlier binding's proof (Python scoping is per-function, not per-block), while
  a nested `def`/`class`/`lambda` is a separate frame and does not. `self`/`cls`
  is proof only structurally — the spelling must be the first parameter of a
  non-static enclosing callable and not reassigned; a typed or reassigned
  `self` follows its binding instead of the enclosing class. Static-decorator
  detection normalizes dotted paths and call forms to the base name, so
  `@builtins.staticmethod` and `@staticmethod()` count as static. Unsupported
  receiver evidence — inherited members, union or missing annotations,
  cross-file factory returns, dynamic receivers, shadows introduced by *plain*
  (non-aliased) imports of unindexed names — leaves the member honestly
  `ambiguous`.
  In Python method bodies, bare calls use lexical lookup. The reference query marks
  these calls so resolution skips class narrowing and rejects method-only name
  matches. Defaults evaluated in the class body retain their enclosing scope.
  For Python, `core.indexing.python_imports` matches invocation coordinates against
  the standard library AST and symbol table before generic resolution. It reads
  only indexed local modules under the workspace root or `src/`, follows up to 16
  explicit imports through regular packages, and requires a unique indexed
  declaration at the resulting path and line. It never imports workspace modules.
  Schema 7 stores bindings, eligible calls, observed mutations and consulted paths
  in `python_import_facts`. Writer contract 16 extends the call records to
  include direct references to unshadowed module functions in the same file.
  A unique undecorated top-level function must match a declaration by path,
  name and line. The proof checks lexical scope and recorded mutations.
  Writer 28 and extractor 19 also follow explicit imports through a
  registration decorator whose factory returns a single inner function
  that returns its argument unchanged. The factory path participates in
  invalidation. In a caller with a literal attribute patch, only unrelated
  bare direct imports can qualify. Dynamic patch names block the proof.
  Writer 29 and extractor 20 follow direct member calls on a submodule
  imported from a regular package. Competing paths, shadowing, dynamic
  package lookup and relevant mutations prevent that resolution. Literal
  dotted patch targets also block matching names and aliases.
  Writer 30 and extractor 21 also allow unrelated direct imports beside
  a literal top-level module replacement via `monkeypatch.setitem(sys.modules,
  "name", value)`. Dynamic or dotted keys still block the file.
  Both full indexing and watch update these facts in the symbol transaction.
  Even an absent or conflicting module path can change resolution when
  added or removed. An alias retarget can therefore
  refresh callers whose names did not change.
  Writer 26 and extractor 18 recognize repeated modifier tokens at C
  return and pointer type boundaries. Other syntax errors still block
  ordered calls. For a top-level error containing a guarded expression
  fragment, two bounded retries can add matching function declarations.
  Both preserve offsets. Only the original tree supplies reference sites.
  Writer 25 and extractor 17 introduced ordered calls between top-level C
  definitions. The query marks binding sites and excluded contexts. The
  resolver checks the source order, intervening includes and local macros.
  Clang is only used in the offline research comparison.
  Writer 24 skips the Rust attributes field when extracting signatures.
  Source ranges and IDs still start at the outer documentation or attributes.
  Rust inline hints alone no longer block a same-file call proof.
  Writer 23 and extractor 16 introduced checks for C# method receivers
  and simple signatures.
  An overloaded direct base can prevent an override from winning on name
  alone. Watch rechecks callers after method signature changes. Go and Rust
  capture qualified owners and use `core.indexing.local_calls` to validate
  bare calls against unshadowed same-file functions. Writer 32 also
  checks indexed production Go files in the same directory and package.
  Build conditions, shadowing, duplicates and incomplete indexed inputs
  can block a call. A `go:package` fact records each eligible file's
  package name, build eligibility and declaration candidates. Unchanged
  bindings permit reusing hash-checked sibling evidence on body edits.
  On Go binding changes, compare cached and current package targets.
  Changed names trigger caller checks alongside global simple and qualified
  name invalidation. Go files whose matching references are all scoped
  invocations can skip global name invalidation. A changed package
  target still brings callers back into the batch. Membership changes,
  unreadable facts or hash drift retain directory reconciliation.
  Writer 31 records
  some simple Rust paths inside macro inputs as neutral `macro-argument`
  references. They cannot establish invocation or expansion behavior.
  Writer 33 drops unique-name field targets for untyped Rust external
  dispatch. The query captures method syntax but excludes field access
  and calls through parenthesized fields. Conditional imports still
  require build-specific evidence.
  C tag uses no longer define symbols. Pointer-returning functions can
  own references.
  For TypeScript, writer 22 and extractor 15 introduced lexical evidence for direct
  calls. `core.indexing.module_calls` matches module function names and named
  relative `.js` imports against indexed `.ts` exports using the existing parse
  tree. Direct nested helpers use the nearest containing statement block.
  A conflicting local declaration blocks an outer target. A bare call
  cannot use implicit class scope. Parameter scopes block shadowed calls.
  Competing paths, symlinked
  files, observed writes, unsupported imports and parse errors cannot add
  evidence through this rule. For unchanged targets, the resolver checks
  the canonical path and indexed content hash before export lookup. A
  process-local LRU holds up to 256 export and class method projections
  for targets up to 512 KiB, keyed by root, relative path and verified
  hash. Source, calls and imports stay out of this cache. Each requested
  module needs at most one export parse per batch. Incremental
  indexing and watch both revisit users of changed declaration names. When
  declarations keep their identities, an edit to a TypeScript module follows
  its recorded import paths. This avoids reparsing unrelated callers that
  happen to use the same function or method name.
  Explicit TypeScript `super.method()` can resolve as scoped when the
  unique direct base precedes the derived class in the same module or
  arrives through an unaliased relative named import of a directly exported
  class. Static and instance implementations are checked separately.
  A missing method can resolve through one more base. A conflicting slot,
  field, accessor, private method or unsupported class blocks that step.
  Direct writes and recognized Object or Reflect mutations can veto resolution.
  Imported base calls keep the explicit `super.name` spelling in
  `to_qualified_name`. Both writers record consulted paths (including missing
  and competing targets) as `dep:path` rows in the existing
  `python_import_facts` table. A change to either module can invalidate the
  original call even when the intermediate class declares no such method.
  Writer 27 records the same path dependencies for direct named calls.
  A `ts:module` fingerprint covers the target path, exported function IDs
  and class method bindings. Callers can skip reparsing only with a complete
  set of fingerprints, matching bindings for each changed target, matching
  content hashes for the caller and unchanged inputs, and no competing files.
  When a function export changes, callers referencing the affected
  names are already queued. For the others the writer can reconstruct
  a candidate previous fingerprint from the old declaration IDs and
  current unaffected bindings. Only a match against the stored digest
  permits updating the fingerprint without parsing the caller again.
  Writer 32 can complete a partial TypeScript fingerprint set with a
  `missing:` entry for an absent import. Reuse verifies the index, disk
  and competing extensions again. Missing proofs require reconciliation.
  The reference fingerprint forces
  a one-time rebuild of indexes from earlier writers.
  The optional DI inspection reads indexed invocation and import candidates,
  verifies source hashes and checks top-level TypeScript bindings on demand.
  A literal key may come from an earlier unambiguous local string constant.
  Up to two refinements can lead to the original token when each function
  comes from the same platform module. A descriptor must resolve to the
  platform's exported `SyncDescriptor`.
  The import probe uses the name index for quoted relative paths.
  On a direct miss, FTS proposes possible forwarding modules by import basename.
  Both unaliased import paths and the explicit export must agree with the
  source. The probe stops after one forwarding module per chain.
  Registration candidates never enter the stored call graph.

  Watch reads previous hashes only for the paths being reindexed. Both
  writers capture the current file set after upserts and removals, then
  share that transaction-local snapshot across resolution, map refresh
  and metadata. The map still distinguishes new paths from existing ones.

  For watch batches eligible for map reuse (up to 16 reindexed paths
  and no removals), the snapshot loads file metadata by path. It caches
  hits and misses until the next distinct lookup would exceed the smaller
  of 1,024 and the indexed file count. It then loads the full mapping once.
  Iteration reads ordered paths, and metadata can query distinct languages
  directly. Go checks the package directory before requesting a file row.
  Larger batches and removals load the mapping eagerly. The view and its
  cache expire with the write transaction.

  Full builds stream symbol facts once. For incremental batches with at most
  16 dependent paths and dotted names, resolution preloads final-name
  buckets for edited sites through the name index in groups of up to
  500 distinct names. Receiver types, aliases and unedited dependents
  can load further buckets on demand. Lexical target IDs missing from
  those buckets are checked in batches before accepting TypeScript calls.
  A partial index restricts the additional
  scan to exceptional spellings such as qualified names with foreign separators.
  For up to eight changed names the referring-file query tells SQLite that
  most relations may be references, favoring a lookup by name.
  These lookups expire with the transaction. A declaration ID contributes
  at most once to each suffix bucket because suffixes strictly decrease
  in length. The resolver can append without scanning that bucket.
  Transactional file replacement retains the matching structural prefix
  and reconciles references after declarations. Removing trailing structural
  edges can preserve later references. Inserting a structural edge requires
  replaying references after it to preserve within-file order. A changed
  call followed by identical sites updates only that call. ID conflicts
  fall back to replaying the suffix with the last occurrence winning.

  For up to 16 existing edited files, watch compares map inputs in the
  same transaction. The snapshot includes declaration identity, names,
  location and ordering fields, containment, imports and trusted reference
  sites. Unresolved and heuristic references stay available for navigation.
  It can reuse a valid map when these rows match and no dependent file rewrote
  references. Small local declaration changes can reuse the previous bridges
  while recomputing area counts, rankings and entrypoints. This requires stable
  file membership, unchanged imports and cross-file evidence, and no external
  references to any added or removed symbol ID. Calls may change targets within
  an unedited file if the destination file, resolution and source line still
  match with the same multiplicities. A single edited file can reuse
  anchors and bridges even with imports and calls when import edges,
  containment counts and trusted target IDs, resolutions, source lines
  and multiplicities stay stable. Changed declarations must have no
  trusted incoming edges or children and cannot affect fallback ranking.
  Same-line ties, dependent rewrites and changes to the area partition
  rule out this shortcut. A new file must also
  preserve the partition and match no existing import. The worker updates
  counts and restores area ordering. It selects entrypoints again if the
  path qualifies by filename or any old or new simple or qualified name
  matches an entrypoint spelling. Other isolated edits retain the existing
  entrypoints. When the reuse checks fail, the worker rebuilds the map.
  Narrowing by namespace, import, or enclosing type yields `scoped`.
  A unique name match within the candidate group remains a `unique-name` hint.
  Multiple candidates yield `ambiguous` and unknown names yield `unresolved`.
  Each reference edge
  carries its source line, byte column, usage kind, and the dotted name written at the
  site. The generic resolver is language-agnostic. Its syntax metadata
  arrives via `LanguageSpec.reference_syntax`, so a language without that metadata falls
  back to unique-name resolution. `synapse_find_references` keeps confirmed and ambiguous
  matches in separate collections, pages both with the same window, and reports
  per-language extraction coverage from the language registry.
  Indexing stamps a reference-extraction fingerprint (packaged `.scm` queries +
  extractor version + schema version) into the index; `ensure_workspace` and plain
  `synapse index` detect a mismatch with a read-only probe and force an atomic full
  rebuild, so upgraded extraction semantics never silently reuse stale relations.
- **`core.index.contract`**: declares `SCHEMA_VERSION` (the shape of the file) and
  `INDEX_WRITER_CONTRACT_VERSION` (the invariants a *writer process* maintains on every
  incremental write). A watch daemon records the latter in `watch.json`.
  Before repair, `ensure_workspace` stops a daemon with an older or unknown
  writer contract. A newer writer blocks repair and stays running.
  The contract is a declared integer
  rather than a fingerprint over the write path, so cosmetic edits do not force
  restarts, and rather than the package version, since two development builds share one
  version while implementing different contracts. Schema 6 moves the structural half of
  the contract into the file itself: `symbols.handle` is `NOT NULL` and shape-checked,
  so a writer from an older build is rejected by SQLite rather than trusted, even when
  it holds a connection opened before the migration. `core.index.integrity` owns the
  bounded read-only completeness probe and the deterministic, idempotent repair.
- **`core.provenance`**: reports which Synapse build is serving a call — version, the
  directory the package was imported from, schema/writer-contract/extractor versions,
  the reference fingerprint, and PEP 610 editability. Surfaced additively on `ensure_workspace`,
  `workspace_stats`, and `synapse status`, so a stale globally-installed tool is
  distinguishable from a live checkout. Installation identity only; no environment data.
- **`cli`**: provides global `install`, workspace `init`/`status`, project-scoped `setup`,
  `serve`, grammar, watch, doctor, and uninstall commands. Global install is the canonical
  onboarding path; project setup remains an advanced compatibility path.
- **`core.cache`** inventories the shared data store, selects expired and
  least recently used databases, then revalidates identity, size, last use
  and availability under the workspace writer lock. The manual CLI and the
  opt-in MCP maintenance thread use the same selection and deletion rules.
  Automatic passes coordinate through a global lock and a daily timestamp.
- **`cli.updates`** owns update preferences and checks. A separate opt-in
  lets the CLI launcher schedule a short-lived isolated helper with no
  MCP streams. Only a cached, parsed version can reach the handshake.
  No update logic runs inside a tool call or the indexer.
- **`cli.ignore`**: `synapse ignore init|add|remove|list|migrate|presets`, scoped with
  `--scope project|global`; delegates every write to `core.config`.
- **`cli.config`**: `synapse config ignored-dirs list|add|remove`, deprecated aliases that
  delegate to `cli.ignore` so installed agent instructions keep working.
- **`adapters`** (`src/synapse/adapters/`, packaged data): the shared instruction snippet
  templates. One project template renders per agent from an `{agent_id}` placeholder.
- **`queries`** (`src/synapse/queries/<language>/{symbols,references}.scm`, packaged data):
  the declarative tree-sitter queries; their bytes feed the reference-extraction
  fingerprint. The directory name is the registry `query_dir`, which can differ from the
  language id (`csharp` reads `queries/c_sharp/`).
- **`skills`** (`src/synapse/skills/synapse-code-context/`, packaged data): the managed
  cross-agent workflow skill installed by `synapse install`; the CI wheel gate asserts it
  ships.
- **`cli.adapters`**: the declarative agent seam. `model.py` defines the capability model,
  `registry.py` holds one data-only entry per agent, and `paths.py`, `instructions.py`,
  `skills.py`, `render.py` are agent-agnostic. Adding an agent is a registry entry plus tests —
  never a branch in generic code. Every capability (project/global MCP, project/global
  instructions, project/global skills) is independently optional, and home overrides are
  declared **per path**, because agents like Cline relocate some paths but not others.
- **`cli.config_codecs`**: format concerns in one place. JSON and YAML share a single merge
  algorithm — `dict`/`CommentedMap` are both mappings and `list`/`CommentedSeq` are both
  sequences, so shape-aware entry access is parameterised by container shape and key path
  rather than by agent. YAML is round-tripped through ruamel so user comments, key order, and
  anchor/alias pairs survive. TOML keeps a marker-block strategy because the standard library
  has no structure-preserving TOML writer.
- **`cli.installer`**: owns reversible MCP client config writes, delegating format handling to
  `cli.config_codecs`, so uninstall removes only Synapse-owned content.
- **`core.watch.daemon`**: owns detached process start, health verification, and bounded
  lifecycle waits.
- **`core.lifecycle`**: owns workspace state, lazy grammar/index initialization, query
  readiness, and daemon repair. CLI and MCP call the same lifecycle.
  Navigation readiness is the complete decision, not a daemon health check:
  `navigation_repair_reason` returns `no-index`, `not-ready`, `stale-writer`,
  `missing-grammars`, `stale-references`, `missing-relation-index`, or a handle-completeness reason
  (`incomplete-handles`, `handles-unenforced`, `unreadable-index`), checked
  cheapest-first. One read-only snapshot checks the reference fingerprint,
  handles and access indexes. Once ready, orient and inspect each open a
  fresh `SymbolIndex(..., read_only=True)` snapshot by path. This avoids
  schema setup and lets the next request see an atomically replaced database.
  Automatic repair targets the observed PID of an older or unknown writer.
  A live daemon with a newer writer contract interrupts repair and directs
  the client to restart with the updated installation.
  Only an explicit `preview=True` on a fresh POSIX workspace can return source
  before readiness. `preview_if_cold` applies first-run ignores, scans bounded
  candidates via `core.navigation.preview`, then schedules normal offline readiness.
  Safe relative file reads reject links and recheck source before projection.
  A single worker serializes background builds per process. Other navigation
  calls for that workspace join the build and recheck readiness. Graceful process
  shutdown can wait for queued work. The watch lock coordinates cross-process
  builds and the temporary database is swapped atomically. Concurrent callers
  renew their timeout on progress of the temporary database or its WAL.
  Only a forced rebuild into a new empty staging database defers the eleven
  non-unique secondary indexes and FTS maintenance triggers. The bulk
  transaction builds the external-content FTS index from the final symbol
  rows, installs its triggers and creates the secondary indexes before
  refreshing the repository map. Empty databases created in place get
  the indexes and triggers eagerly. Existing databases use the watch lock to install a
  missing file/kind index or either partial index for unresolved names
  and exceptional spellings.
  Opening a populated database for reads skips that DDL. These optional
  access indexes do not change the table layout.
  Schema 8 replaces the FTS update trigger on existing version 6 and 7
  databases. Only changes to the rowid, name, qualified name or file path
  require updating the full-text index. The reference fingerprint forces
  a one-time rebuild at navigation readiness.
  Writer 34 retains the matching declaration prefix during transactional
  reconciliation, updates changed ranges and signatures in place and
  replaces the remaining suffix in file order. It retains aligned reference
  rows when only the first differing site and subsequent IDs or coordinates
  change. A different length, an incompatible later site or an ID conflict
  falls back to replaying the suffix. This preserves order within a file.
  A bounded incoming graph sample ordered by rowid across files can select
  different witnesses depending on edit history.
  Writer 36 records indirect lookup dependencies for each file.
  A call to `s.save()` in `def run(s: Sink)` can depend on the presence
  or uniqueness of `Sink` even without a reference site named `Sink`.
  Writer 35 expanded changed names to members of surviving Python classes.
  That missed a competing type introduced by a different language.

  Both incremental writers now record exact and suffix lookups, including
  misses, on the per-file view of the shared resolution facts. Only final
  components absent from the file's direct reference names need extra rows.
  These use `dep:resolution` in `python_import_facts` and a partial index
  on the lookup key. Long names and expression fragments use fixed-length
  digests. A collision can only cause an extra file to be checked.
  The facts are replaced with the reference edges in one transaction
  and participate in worktree seed checksums. The writer fingerprint
  forces a one-time rebuild. The table layout remains at schema 8.

  Changes to Python and C# declarations invalidate both direct and indirect
  users of changed bindings. A changed C# method signature also invalidates
  users of its name. Recheck the edited files themselves, import dependents
  and package candidates separately. A common name can still select many
  callers.

  Writer 37 partitions candidates by `resolution_languages` and name
  separator. Full builds stream declarations once and group qualified
  names before building suffix tables. Small batches retain indexed
  lookups by name and filter by the same language group. Direct and
  indirect invalidation can skip unrelated language groups. Import
  paths and package checks still run separately. Changing the groups
  requires refreshing persisted reference evidence.

  Writer 44 rebuilds older indexes once under schema 8. This repairs
  generic Go sites that a previous shared process could drop on an
  edit while leaving the new reference fingerprint in the index.

  Writer 43 and extractor 29 introduced the following rules.
  Go tracks the element type of a range over a direct method result.
  Rust resolves concrete fields through module paths, checking both
  receivers for by-value dispatch. C# tracks enclosing static members,
  shadowing in nested partial types and property types for overloads.

  Writer 42 and extractor 28 introduced the following rules.
  Go tracks single local type assertions. Rust rejects bare imports with
  no matching child module before checking ancestor attributes. Explicit
  associated calls share the dependency checks for file modules. C#
  records declaration headers for attributed static methods, preserving
  the original source offsets. Overload and extension checks track
  competing names for edit invalidation.

  Writer 41 and extractor 27 introduced the following rules.
  Go package facts track the declared type of a direct field and the
  observed selectors that depend on it. Rust resolution follows bounded
  module aliases and checks local inherent blocks with matching headers.
  C# records dependencies on partial declarations, field and property
  signatures when resolving an indexed string receiver.

  Writer 40 and extractor 26 track one additional Go receiver hop
  through the declared result type of a method. Rust uses local
  inherent method declarations and follows bounded public re-exports
  through file modules, recording dependencies at each step. C#
  extension lookup recognizes explicit scalar types and rejects
  competing members, including built-ins. When resolving a name with
  multiple candidates, the resolver constructs the visible qualified
  spellings once and preserves every distinct matching declaration.

  Writer 39 and extractor 25 include Rust nested function ownership
  and explicit cross-file calls through conventional crate roots.
  Module resolution records both candidate files for a module so a
  change to either path can invalidate callers. Go package facts track
  the result of a direct factory call used to initialize a package
  variable. C# uses visible namespaces for reduced extensions and
  checks declared generic collection types for foreach receivers.
  These are structural checks on indexed files. In 0.8.0 compilers
  run only in research and test fixtures.

  Writer 38 and extractor 24 track C# local function scope and the
  declared generic arity of interface receivers. Simple value-type
  extension calls require same-namespace evidence and signature checks.
  A unique explicit constructor with matching arity can refine an
  existing type endpoint. Changes to constructor, class, struct and
  interface headers also invalidate dependent callers.

  A Go package can supply direct methods on the enclosing named receiver.
  Writer 38 also accepts an unshadowed parameter or local explicitly
  typed as T or *T and single locals initialized with T{} or &T{}.
  The selector must follow the binding in a non-generic caller.
  Its facts include unconditional owner and method keys. Conditional
  declarations veto a competing key. A change to `T.M` invalidates
  uses of `M` in the package. The resolver limits this rule to selectors
  in the body and rejects competing lexical bindings and closures.
  Generic receivers, aliases and promoted methods stay outside the rule.
  The C# registry also excludes value declarations from object creation.
  A type endpoint cannot identify a particular constructor overload.
  Ordinary inspection checks unresolved sites for each selected name. The
  partial index supports both the ordered page and the count. The nearest
  class methods and their total use `idx_symbols_file_id` to avoid scanning
  methods in other files.
  During replacement, SQLite can immediately reject a switch from WAL
  to DELETE journal mode while a reader is open. The publisher retries
  that switch for up to five seconds under the existing writer lock.
  On POSIX, the publisher takes a `BEGIN IMMEDIATE`
  lock on the old database, rechecks journal mode and holds the lock through
  the rename to prevent a late switch back to WAL.
  `ensure_navigation_ready` repairs through `_prepare_workspace` only when a reason
  exists, then re-probes before letting the call proceed. Freshness belongs in
  readiness because schema migration alone can carry relations built under older
  extraction semantics into a workspace that reports READY. Handle completeness belongs
  there for the same reason at a different layer: orientation renders a handle from the
  stable id while inspection resolves the persisted column, so a row without a usable
  handle produces a public handle that can never resolve, and neither the schema version
  nor the fingerprint can see it. After a SQLite error, navigation checks
  readiness once more and reports the failure if the index still needs repair.
  Only a competing watch lock starts the longer wait. A live writer or
  launcher gets 120 seconds without progress. Writes to the temporary
  database can renew that deadline. If both owners disappear, allow one
  second for the handoff from publication to daemon startup.

## Configuration layering

Ignore rules are **ordered, and the last matching rule wins**. Rules concatenate in layer order:
packaged defaults, then the global layer, then the project layer. A later layer can therefore
re-include what an earlier one ignored — `!node_modules/` in a workspace genuinely turns off the
built-in. `.git` is the single exception: it is pinned as a directory at any depth and no rule can
negate it, because un-ignoring it costs unboundedly and buys nothing.

Each writable layer reads from an ignore file, falling back to the legacy JSON list:

| Layer | Ignore file | Legacy fallback |
| --- | --- | --- |
| built-in | — | `core/default_ignored_directories.json` (packaged) |
| global | `~/.config/synapse/ignore` | `ignored_directories` in `~/.config/synapse/config.json` |
| project | `<workspace>/.synapseignore` | `ignored_directories` in `<workspace>/.synapse/config.json` |

When an ignore file exists it **supersedes** that layer's `ignored_directories`, which is reported
as `shadowed_project_json` and warned about rather than silently dropped. `watch.*` in the JSON is
unaffected. Any write adopts the ignore file, migrating the legacy entries into it in the same
write, so a layer never has two live sources. `synapse ignore migrate` does that explicitly.

Ignore files use gitignore syntax, compiled by `pathspec` (`GitIgnoreSpecPattern`): a bare name
matches at any depth, a trailing slash matches directories only (`build/`), a leading slash anchors
to the workspace root (`/dist`), embedded slashes anchor implicitly (`src/generated/`), globs match
file names (`*.min.js`, `test_?.py`, `[Bb]uild/`, `docs/**`), and a leading `!` re-includes. `#`
starts a comment. A line that cannot be compiled is skipped with a warning and reported in
`ignore_problems`; failing the whole file over one typo could silently un-ignore a build tree.

Paths are decided **component by component from the root down**, exactly as git decides them: the
first component that resolves to ignored wins and nothing beneath it can be re-included. That is
what makes `os.walk` pruning equivalent to evaluating full paths, and it is why `!build/keep.py` is
inert when `build/` is ignored — the same behavior git itself has.

Legacy `ignored_directories` entries map to directory-only rules (`node_modules` → `node_modules/`,
`/build` → `/build/`, `src/generated` → `/src/generated/`), so migrating never causes a file to
become newly ignored.

Because `core.config` is re-read on every crawl, an ignore change converges on the next sweep
without a reindex or daemon restart.

`.synapseignore` is meant to be committed, so the whole team indexes the same tree. On first-run
initialization, `ensure_workspace` creates one from the ecosystems it detects (marker files at the
root or one level down) before the first crawl. It publishes the file only if no competing
writer has created one. It skips projects with legacy JSON ignores or no detected ecosystem, degrades to a warning on any filesystem error, and reports what it
wrote in `EnsureWorkspaceResult.ignore_bootstrap`. Opt out with `SYNAPSE_NO_IGNORE_BOOTSTRAP=1` or
`"auto_ignore_bootstrap": false`. The file is flat — no managed marker block — because it is
version-controlled, and git already provides the history and conflict handling a managed region
would duplicate. Synapse only ever appends to it or deletes an exact line.

## Agent adoption layers

Synapse uses five global layers to make agents reach for structural context first:

1. A marker-managed global instruction describes the two-call navigation flow
   (translate the task into repository vocabulary → `synapse_orient` →
   `synapse_inspect`).
2. MCP server instructions advertise the same Synapse-first flow; no bootstrap
   call is needed because the navigation tools initialize lazily.
3. Entry-tool docstrings describe when to prefer structural tools over text search.
4. The managed `synapse-code-context` skill supplies the detailed multi-tool workflow.
5. For agents whose hooks can add context while allowing the call (Claude Code, Crush,
   Qwen Code), a suggest-only pre-shell hook (`synapse hook <codec>-pre-bash`) injects a
   Synapse reminder when shell exploration commands run inside an indexed workspace. It
   never blocks or auto-approves the command. The decision logic is shared in
   `cli/hooks/core.py`; only the wire shape differs per agent (`cli/hooks/codecs.py`).

The instruction is the mandatory trigger and does not depend on skill activation. The skill
is supplementary because implicit skill matching alone is not a reliable initialization
contract. The hook exists because advisory instructions do not reliably shape the first
tool call of a session. Project setup can still install repository instructions for shared
integrations.

## Runtime lifecycle

The supported user path is globally configured and daemon-backed per workspace:

1. `synapse install <agent>` writes a portable user MCP entry, global instruction, and skill.
2. A new MCP process resolves the workspace. A new or evicted index stays
   uninitialized until a request needs it.
3. Navigation requires local grammars. Explicit setup can install missing
   parsers. Initial indexing starts a detached polling daemon which becomes
   the incremental writer for that workspace.
4. The detached child runs `python -P -m synapse.core.watch` with an explicit
   workspace path. This avoids importing CLI diagnostics and the MCP server
   during startup. Foreground watch commands use the same supervisor.
5. The automatic daemon exits after prolonged inactivity. Its persisted
   `needs_reconcile` flag prevents a sleeping or starting workspace from
   advertising readiness. The next navigation or full-profile query wakes a
   sleeping index and waits for a successful scan. Navigation can also
   rebuild after eviction. Full-profile queries on an uninitialized workspace
   direct the caller to ensure it first.

Bare `synapse` displays global install help. Project setup, manual indexing, independent MCP
config installation, and foreground watching remain explicit advanced entry points.

### Git worktree snapshots

Cold builds and explicit rebuilds own the destination watch lock and publish
from a same-directory staging file. A successful full build in the main
checkout records a local `worktree-seed.json` checksum alongside the index.
A linked checkout can also establish a logical checksum after a verified
seed has been reconciled, or after a complete private build. The sidecar
is optional and has no effect on navigation readiness or schema migration.
It contains a physical digest for main checkouts and, where SQLite supports JSON aggregation,
a logical checksum. It records no per-file names, hashes or source text.

For a new linked checkout, `core.indexing.worktrees` validates reciprocal
Git pointers and workspace metadata. The extraction fingerprint covers the
writer contract, queries, extractor and schema. Another digest covers
the installed grammar binaries. The fast path verifies a SQLite backup
against the physical digest after normalizing mutable SQLite header fields.

On a main checkout edit, the writer tracks direct edits, removals and
callers whose reference rows changed. Revisited TypeScript callers also
contribute when import facts change. Python includes all callers whose
import dependencies were recomputed. A separate read transaction sees
the previous commit while the writer sees its pending updates. Each
file contributes a SHA-256 digest of ordered file, symbol, relation and
import rows. Global index metadata contributes a separate digest.
`core.indexing.seed_checksum` subtracts the old contributions and adds
the new ones modulo 2^256. This preserves discrepancies in previously
damaged rows. Only the affected files and metadata need to be read.
A large change can still involve the whole graph.

After commit the writer publishes the new logical checksum and drops the
physical digest. The file and SQLite commit are independent. If the
checksum is missing, incompatible or stale, the target cannot use an
unverified snapshot. The checksum detects accidental inconsistency within
the local data directory. It does not authenticate a writer who can
modify both the database and sidecar.

For incremental donors, rebuilding search indexes and resolving many
callers can cost more than parsing the entire checkout. Before copying,
Synapse lists names in directories present in the donor, without opening
files by donor-supplied paths. When paths are missing, it finds files
referencing simple or qualified names declared in those paths. If those
files account for at least 60% of the donor's relation rows, Synapse
chooses a fresh build. Each affected file contributes its row count once.
This estimate can miss changes to imports, file contents and ignore rules.
It only controls whether to attempt a copy. The clean backup path bypasses
this estimate.

For accepted incremental donors, a single transaction reads the attached donor in
read-only mode, including committed WAL changes. The destination uses a new
schema. It imports the live rows and checks their aggregate before building
secondary indexes and full-text search data. This leaves free pages,
obsolete search terms and donor triggers behind.

The normal incremental pipeline rewrites the file roots, checks every target
file and reconciles dependencies. It enables SQLite secure deletion and
rebuilds changed full-text search data to avoid carrying obsolete terms.
No lock, watcher state or usage marker is copied. A sample can rule out
reuse early but cannot exempt any file from verification.

### Concurrent watcher startup

Clients share the per-workspace handoff lock during startup. This covers
the interval between launching Python and the child acquiring the writer
lock. A contender can join an initial scan and must wait for the watch
status to report readiness. A failed launcher releases the handoff lock.
The normal writer lock, compatibility checks and startup timeouts still
apply. Unrelated workspaces use different locks.

Navigation reads one metadata record and one watch status per readiness
probe. The same status supplies both liveness and writer identity. The
public status and setup commands still build runtime diagnostics and
index summaries where requested. Navigation skips those projections and
rechecks readiness after repair.

### Polling, event hints and upgrades

A polling supervisor owns one in-memory table of POSIX file identities.
The crawler yields absolute paths, relative POSIX keys and detected languages
together. Sweeps read only path and content hash from SQLite.
The key is the relative path. Reuse requires the same device, inode,
size, nanosecond mtime and ctime, and the same content hash in SQLite.
The crawl reads ignore rules on each pass and evicts missing entries.
If a file disappears between enumeration and reading while the root still
exists, the sweep treats it as missing. A later sweep catches recreations.
The supervisor discards hints on branch transitions and when HEAD moves
during a scan. Startup, wake, branch reconciliation and periodic checks
read source bytes. On Windows ctime can indicate creation time, so the
supervisor always reads content. The explicit reconciliation API still
computes its full result. The daemon skips summary queries.

With the optional events extra and `SYNAPSE_WATCH_EVENTS=1`, the supervisor
arms a native watchfiles stream before the first sweep. A nonempty
batch wakes the reconciliation loop unless every hint is beneath an
ignored directory. The supervisor checks current ignore rules on each
batch. It scans on ambiguous paths, Git or project metadata, venv markers
and batches over 256 events. It never writes directly from hints.
A bounded native wait lets the loop
continue checking shutdown and the periodic deadline. Setup failure
leaves polling active. An error after startup triggers one immediate
sweep and polling takes over. The shared host receives the client's
choice for each new workspace. A quiet automatic event watcher at the default interval doubles its
safety delay after each unchanged scan, up to 30 seconds. The full hash
deadline limits backoff. Edits and native failures reset the interval.
For automatic native watchers at the default interval, a gap of at least
30 seconds between foreground use markers prompts a sweep on resumption.
Clients requesting events coalesce marker writes over at most five seconds.
Native navigation resolves the marker path once for locking and recording use.
Navigation requests for that workspace share the marker check and
wait. Native clients also try to lock the existing last-used marker
across server processes, retrying contention for up to 300 ms. A
missing marker, lock timeout or unsupported locking leaves process-local
coordination intact. The posting request can skip the writer wait when all
paths and content hashes match the read-only index snapshot. The check
admits up to 64 sources, 512 directory entries and 1 MiB of source with
a 15 ms soft deadline. Otherwise it waits for a sweep started after the
hint, with a 300 ms budget including verification. The watcher still
receives the hint. A timeout leaves the existing readiness checks
in force. This reduces the missed-event window without guaranteeing a
fresh result on the first request.
Single sweeps and workspaces containing
their own index use polling to avoid feedback from status writes.

Between completed sweeps an automatic watcher compares the installed
distribution version with its loaded version. On a confirmed change it
takes the idle shutdown path, including the readiness barrier on wake.
The check is local and requires no PID enumeration. Writer contract
checks still govern whether another client can reuse a live daemon.

### Shared automatic watcher

On macOS and Linux, automatic launches use `core/watch/shared.py` by
default. Set `SYNAPSE_SHARED_WATCH=0` to use the original store and
dedicated processes. The client holds the per-root handoff
lock while it registers. Clients racing on different roots elect a host
by passing an exclusively locked file descriptor across exec. Only the
lock owner can replace a stale socket. A private directory under
`/tmp` uses the effective UID and a digest of the resolved store path
to stay within the Unix socket path limit. Both endpoints check kernel
peer credentials. Control messages use bounded JSON over a single local
connection per request. No index contents travel on this socket.

The host owns one supervisor thread per active root. Two permits
cover regular work. Startup recovery and the first sweep can borrow
a single extra permit after waiting 50 ms for a regular one. This
keeps navigation responsive during large background edits. Once a
sweep succeeds with stable HEAD, subsequent polls must use the two
regular permits. A queued stop still cancels the wait.

Each supervisor publishes a fresh session ID
with its pending status before waiting for a permit. The initiating
client waits for that ID, then applies the normal readiness checks.
A stop targets the canonical root, PID and session ID together. The
session ID stays out of public status. A disconnected client leaves
registered work running. Idle retirement, SIGTERM and worker failures
release each supervisor's own lock. After a process crash, the normal
stale-lock and journal recovery paths run on demand.

Shared registration compares the reference extraction fingerprint,
which includes the writer contract, schema, extractor and packaged
queries. A stop still uses the original session identity across upgrades.
A host with incompatible settings rejects new sessions while other
workspaces are active. Once they stop, the client can retry registration
during the empty host's short shutdown window. A missing session ID on
a shared backend prevents a stop by PID, including with native events.

The shared store is isolated from PID-only clients. Both modes use the
same SQLite format and writer contract. A cold, unforced build in the
shared store can seed a private staging file using a filesystem clone
of the original store's database. Only a matching workspace, grammar
fingerprint, extractor, schema and full seed digest qualify. Lock,
journal and SQLite sidecar files disqualify a donor. The clone is
validated before reconciliation. No watch state is copied. If cloning
or verification fails, the normal worktree or cold build path applies.
The original cache stays under its own retention policy. The two
files can consume additional blocks as their contents diverge.
See the [operating
instructions](installation.md#shared-automatic-watcher).

### Branch snapshots in a running watcher

The supervisor reads the symbolic Git HEAD before and after each sweep.
Normal edits require no Git subprocess. When a watcher exits for inactivity
it records a private one-use hint in `watch.json`. This binds the hashed
branch label and local tree ID to the logical index checksum. The next
watcher reads it under the checkout lock before publishing startup status.
It checks workspace and writer identity. Only a matching logical checksum
can seed a new copy under the departing branch label. The hint is excluded
from public status and never supplies a Git command argument.

A transition between named branches qualifies for a snapshot if the sweep
finds both removed and reindexed paths or at least eight changed paths.
For fewer than 16 paths with less than 4 KiB of incoming source, an indexed
name lookup checks for references from another file to declarations in
the old paths. It includes unresolved references. A miss or unavailable
lookup uses the prepared ordinary batch. This heuristic can miss expensive
additions. It never exempts a path from reconciliation. A busy Git index,
detached HEAD or a watcher starting without a hint uses a normal sweep.

While holding the workspace writer lock, `core.indexing.branches` resolves
the local tree IDs with lazy fetching and Git transports disabled. The
branch label is hashed. Lookup prefers that label and allows another
label for the same tree within this workspace. The tree is a lookup hint.
The database can contain local edits or untracked files from the last
sweep. A physical backup or verified live-row copy establishes the
departing snapshot using the same evidence as worktree reuse.

A private copy must match its SHA-256 over the database, tree, logical
checksum, workspace, extraction fingerprint and grammar identity.
Restoration tries macOS `clonefile` or Linux `FICLONE` before falling back
to a byte copy. Both paths verify the private copy before SQLite opens it.
If the departing grammar set fails verification, a crawl supplies the
destination grammar set for a second digest check. When a watch update
changes the language set, the previous metadata supplies the grammar
identity to verify before advancing the logical checksum.

A staged incremental build applies the current crawl and ignore rules,
refreshes dependencies and updates the logical checksum. Immediately
before atomic replacement the writer rechecks every current file hash,
the tree and HEAD. A failed check discards staging and triggers a new
sweep. As with ordinary indexing, a later edit is visible on the next
sweep. Readers that encounter SQLite contention while entering WAL
reopen the database by path with a bounded retry.

The shared cache maintenance lock serializes snapshot admission with
automatic cleanup. Each checkout may retain two copies of up to 128 MiB
each. Admission counts active indexes and their sidecars against the
configured cache limit and only evicts independent snapshots. It uses
the snapshot modification time as its LRU marker. Snapshot access and
publication do not extend the watcher's idle lifetime.

## Indexing flow

Synapse crawls the workspace, hashes files, parses changed sources and maps the results
to symbols before updating the index.

## Query flow

An MCP tool receives typed input and delegates to `core`. Navigation
returns bounded evidence and coverage. [Path scope](#admission-and-fallback)
identifies the evidence used for a call path.

## Incremental indexing strategy

Synapse stores file-level hashes in SQLite and reparses changed files. Later work can add
Merkle tree summaries for directories and richer dependency invalidation.

<span id="roadmap"></span>

## Extending the architecture

For a new provider, follow the
[onboarding checks](provider-onboarding.md) and establish definition
quality before considering call or path support.

## Open questions and risks

- Wheels for `tree-sitter` and `tree-sitter-language-pack` on the newest Python may lag;
  the supported floor is Python 3.12.
- MCP v2 migration should wait until v2 is stable; dependencies pin `<2` for now.
- Grammar/core version coupling is mitigated by `tree-sitter-language-pack`; individual
  grammar packages can supply required fixes ahead of a compatible pack release.
