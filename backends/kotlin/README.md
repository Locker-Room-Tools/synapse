# Kotlin navigation

For Kotlin/JVM modules, including mixed Java/Kotlin sources, use
[Gradle or Maven setup](../../docs/installation.md#install-for-a-gradle-or-maven-project).
Run `synapse backend install kotlin --project .` after reviewing and trusting
the project. This runs the build offline. For mixed projects the same
command enables direct definitions in both directions between top-level
Kotlin functions and static Java methods. The explicit options below cover
other host-supplied inputs.

Choose one Kotlin source set for definition lookup or one Kotlin caller
file with one Java source and one external class-only JAR for path checks. For Kotlin-to-Java paths an embedding host can supply up to eight
Kotlin caller files and eight Java target files. Activation is explicit.
Use a trusted external JDK, Kotlin distribution and private build directory.
The compiler plugin uses Kotlin's experimental IR API. The tested versions
are Kotlin 2.3.20-release-208 and OpenJDK 25.0.1 on macOS.

## CLI setup

On POSIX, set `JAVA_HOME` to a trusted full JDK and `KOTLIN_HOME` to a
trusted Kotlin distribution with `build.txt` and `lib/`. Install the
grammars and build the bundled compiler plugin offline.

```sh
synapse grammars install
synapse backend install kotlin
synapse backend list kotlin
```

The installer checks the declaration protocol in the new JAR before
replacing the installed plugin. It prints the absolute plugin path and its lowercase SHA-256
on separate lines. Use them as `PLUGIN` and `PLUGIN_SHA` below. Rebuild
the plugin after upgrading from a version without Kotlin source lookup.

### Kotlin definitions

Set `ROOT` to the canonical absolute path of a trusted project.
Select saved Kotlin files with workspace-relative paths (8 MiB total).
The compiler checks all of them together. No Java source or target JAR
is required. Keep this selection separate from the Java options below.

```sh
SYNAPSE_TRUSTED_WORKSPACE="$ROOT" synapse serve --workspace "$ROOT" \
  --kotlin-source Parcel.kt --kotlin-source Fees.kt \
  --kotlin-plugin "$PLUGIN" "$PLUGIN_SHA"
```

For example, save this caller in `Parcel.kt`.

```kotlin
package demo
fun quote(s: String): Int = fee(s)
```

Save the overloads in `Fees.kt`.

```kotlin
package demo
fun fee(x: Int): Int = 1
fun fee(s: String): Int = 2
```

Find `quote` with `synapse_orient`. Pass its handle to `synapse_inspect`
with `mode="definition"`, `line=2` and `column=29`. Expect the String
overload on line 3 of `Fees.kt` with provider `kotlinc`. The compiler
supplies the destination. Synapse checks the source position and current
index before returning it.

This mode covers direct calls between plain top-level functions with
a simple name after `fun`. Members, aliases, external dependencies,
Gradle and Android discovery are outside this scope. Invalid inputs
or ambiguous calls can prevent publication for the whole source set.

### Kotlin to Java paths

Obtain
`SOURCE_SHA` and `JAR_SHA` independently from the approved Java build.
Use a canonical absolute workspace path and an external JAR built with
`javac -proc:none -g:none` from the exact approved target. Include only
class files, without a manifest. Keep the toolchain and plugin outside
the project. Never derive approvals from the project or an MCP request.

```sh
SYNAPSE_TRUSTED_WORKSPACE="$ROOT" synapse serve --workspace "$ROOT" \
  --kotlin-caller src/Parcel.kt --kotlin-target src/Rates.java "$SOURCE_SHA" \
  --kotlin-jar "$JAR" "$JAR_SHA" --kotlin-plugin "$PLUGIN" "$PLUGIN_SHA"
```

For a top-level `fun quote(s: String): Int = Rates.price(s)` calling
`public static int price(String s)`, find both handles with `synapse_orient`.
Pass them in caller-first order to `synapse_inspect` with `mode="path"`.
Check for `status="found"`, `coverage.scope="verified-backend-calls"`
and `coverage.provider="kotlinc"`. A missing tool, wrong root or mismatched
pin at startup leaves structural navigation available. Restart with fresh
approvals after a rebuild. The CLI does not run Gradle or discover Android
projects. Position lookup for Java targets requires a Python host.

## Embedding host

Set JDK_BIN and KOTLIN_HOME to canonical absolute paths and export them.
Set OUTPUT to a new directory outside the checkout. The build script
expects a POSIX host and a local compiler distribution with lib and
build.txt. It does not download tools.

```sh
sh backends/kotlin/build.sh "$OUTPUT"
```

The host must independently approve the exact canonical root using
SYNAPSE_TRUSTED_WORKSPACE. Pin the helper, each Java source and its origin
JAR by lowercase SHA-256 from the trusted build. Keep the toolchain
installation stable throughout the session. Never obtain approvals,
executable paths or digests from an MCP request or project configuration.

```python
from synapse.core.watch import kotlin_workspace
from synapse.mcp.server import run

monitor = kotlin_workspace(
    root,
    java=jdk_bin / "java",
    kotlin_home=kotlin_home,
    plugin=output / "synapse-kotlin.jar",
    plugin_sha256=approved_plugin_digest,
    caller="src/Parcel.kt",
    source="src/Rates.java",
    source_sha256=approved_java_digest,
    classpath=(support_jar, rates_jar),
    origin=rates_jar,
    archive_sha256=approved_rates_digest,
)
run(root, approved_monitors=(monitor,))
```

The server owns the unstarted monitor's lifetime. Supply unique,
canonical absolute class-only JARs in compiler order and canonical
root-relative UTF-8 source names. The origin must be on the classpath.
Each capture rereads the source files, plugin and archives. Recreate
the monitor for a new approval, toolchain, file set or classpath order.

For a larger set, pass optional tuples to the same factory. For example,
to add a second caller and target, include these arguments.

```python
monitor = kotlin_workspace(
    ...,
    extra_callers=("src/Returns.kt",),
    extra_sources=(("src/Refund.java", approved_refund_digest),),
)
```

By default one approved origin JAR owns all Java targets. Kotlin files
compile together. The multi-file protocol checks the full compiler path
of each private source copy. A missing input, stale approval or shadowed
target withdraws the whole generation.

The v0.9.3 plugin supports multiple independently compilable Java files
in one archive. For unmarked plugins the host keeps that protocol, with
one source and a private output directory per javac invocation. A Java
reference to another target can therefore fail compilation. Single-source
arguments are unchanged.

For joint Java compilation, Java dependencies or a second archive, run
the build script above and approve the new JAR digest. This also applies
to unmarked development builds after v0.9.3. The host checks the approved
copy for `META-INF/synapse-kotlin-declarations` (version 2) before launch.
It rejects unknown versions and unsupported options without probing the
compiler or retrying failed compilation with different arguments.

## Two target archives

To assign some extra sources to a second JAR, include its canonical path,
trusted SHA-256 and a nonempty tuple of unique names from `extra_sources`.
The primary `source` and all remaining extra sources belong to `origin`.

```python
monitor = kotlin_workspace(
    ...,
    classpath=(support_jar, refunds_jar, rates_jar),
    origin=rates_jar,
    archive_sha256=approved_rates_digest,
    extra_sources=(("src/Refund.java", approved_refund_digest),),
    secondary_origin=(refunds_jar, approved_refunds_digest, ("src/Refund.java",)),
    java_dependencies=((support_jar, support_digest),),
)
```

Both archives must appear exactly once. In this mode every other JAR
requires a dependency approval in classpath order. Use just the two
archives when there are no dependencies. Target class entries must be
disjoint from each other and from dependencies, even for identical bytes.
Each generated class must match its designated JAR and Kotlin must
select that exact entry.

By default both sets of Java sources compile together. For two separate
builds where the refunds JAR depends on the rates JAR, add
`secondary_depends_on_primary=True` to the example above. The primary
task sees only its own sources and approved external dependencies. After
its classes match the approved rates JAR, a second javac task compiles
only the refund sources. By default it keeps Kotlin classpath order with the
refund JAR removed. Both tasks use separate output directories and an
empty source search path. A reverse dependency fails the first task.
Changing the build mode or any approval requires a new monitor.

## Separate Java settings

For one-way builds, rebuild and pin the helper and optionally supply
`java_builds` in primary, secondary order. This example adds a library
used only to compile refunds.

```python
from synapse.core.semantics import KotlinJavaBuild

monitor = kotlin_workspace(
    ...,
    classpath=(support_jar, tax_jar, refunds_jar, rates_jar),
    origin=rates_jar,
    archive_sha256=approved_rates_digest,
    extra_sources=(("src/Refund.java", approved_refund_digest),),
    secondary_origin=(refunds_jar, approved_refunds_digest, ("src/Refund.java",)),
    secondary_depends_on_primary=True,
    java_dependencies=((support_jar, support_digest), (tax_jar, tax_digest)),
    java_builds=(
        KotlinJavaBuild((support_jar,), release=17),
        KotlinJavaBuild((tax_jar, rates_jar), release=21, parameters=True),
    ),
)
```

Each task selects its own ordered subset of approved dependencies.
Only the secondary task includes the primary archive, exactly once.
Neither task can include its own archive or duplicate entries. The
positive integer release goes to javac as `--release`. The chosen JDK
must support it. The boolean enables `-parameters` when true. Recreate
the monitor after any change. Omitting `java_builds` retains the JDK
defaults for release and parameter metadata.

## External Java dependencies

By default javac sees just the JDK and approved sources. To add
dependencies, rebuild and pin the helper and supply an ordered tuple of
canonical paths and trusted SHA-256 digests. For example, the following
arguments approve both a direct dependency and its parent class library.

```python
monitor = kotlin_workspace(
    ...,
    classpath=(bridge_jar, parent_jar, rates_jar),
    origin=rates_jar,
    java_dependencies=((bridge_jar, bridge_digest), (parent_jar, parent_digest)),
)
```

With this option approve every non-target classpath entry in order.
Supply the entire dependency closure explicitly.
Both compilers use the same private dependency copies. Only Kotlin
receives the complete classpath. Duplicate classes across dependencies follow
compiler order. A dependency sharing a class entry with a target rejects
the build. Any changed dependency, even a shadowed one, invalidates the
generation. A new approval requires a new monitor.

## Look up a Java target from Kotlin

An embedding host with an indexed workspace can look up a direct static
Java call inside a plain top-level Kotlin function. Keep the approved
monitor running for the whole read. If the host owns its lifetime, use
`with monitor.watch():` around the serving loop. The MCP server already
manages monitors passed to `run`.

```python
import json

from synapse.core.navigation import inspect_kotlin_java_call_target

request = monitor.current()
if request is not None:
    result = json.loads(
        inspect_kotlin_java_call_target(index, monitor, request, caller, line, column)
    )
```

Supply the Kotlin function handle and the invoked name's first byte.
Line and UTF-8 byte column are one-based. Preserve the handle from the
intended file. Another file may have a valid call at identical coordinates.
The monitor must publish kotlinc evidence for the exact trusted root.
Use the separate Java entry point for javac publications.

A success contains `h`, `file`, `line`, `source` and `truncated`. Use the
handle to distinguish declarations sharing a line. Source covers at most
five lines from the declaration. The encoded reply fits 1,024 bytes.
The lookup reads published evidence without starting or waiting for a
compiler. If the monitor has no current generation or the reply contains
only `gap`, retain structural navigation. Discard withdrawn requests and
capture a new generation after recovery. A gap does not prove absence.
Kotlin member callers are outside this lookup's scope.

## Evidence limits

- Each javac task disables annotation processing and debug information.
  Each Java source must declare one top-level class. Its methods
  must be static, nongeneric, return int and take one java.lang.String
  or java.lang.Integer. Unsupported signatures reject the build. The
  generated class must match the approved archive entry byte for byte.
- The IR visitor examines direct calls in plain top-level functions
  with spaces or tabs between `fun` and the name. It skips nested bodies
  and does not descend into arguments of calls. Coverage is partial.
  The selected virtual file path and digest, javac declaration key,
  identifier spelling and indexed owner/site must all agree.
- The monitor reserves both Kotlin and Java for path requests.
  It does not provide general Java-to-Java or Kotlin-to-Kotlin paths.
  Do not combine it with another owner of either language.
- No build discovery, scripts, module path, processors, manifest
  classpaths, runtime dispatch or external build authentication.
  Compiler operations use private copies and the shared cancellable
  helper timeout.
