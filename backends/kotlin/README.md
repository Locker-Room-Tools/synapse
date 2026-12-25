# Explicit Kotlin-to-Java monitor

An embedding host can supply up to eight Kotlin caller files and eight
Java target files. The default selector, CLI and installers do not activate Kotlin.
Use a trusted external JDK, Kotlin distribution and private build directory.
The compiler plugin uses Kotlin's experimental IR API. The tested versions
are Kotlin 2.3.20-release-208 and OpenJDK 25.0.1 on macOS.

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

All Java classes must come from the same approved origin JAR. Kotlin files
compile together. The multi-file protocol checks the full compiler path
of each private source copy. Rebuild and approve the new plugin before
adding Kotlin callers. The single-caller protocol is unchanged. A missing
input, stale approval or shadowed target withdraws the whole generation.

## Evidence limits

- Each Java source must compile independently against the JDK with
  annotation processing disabled and no debug information. It must
  declare one class. Its methods must be static, nongeneric, return int
  and take one java.lang.String or java.lang.Integer. Unsupported
  signatures reject the build. The generated class must match the
  approved archive entry byte for byte.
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
