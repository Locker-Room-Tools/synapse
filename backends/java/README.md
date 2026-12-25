# Explicit javac provider

The embedding host supplies a full JDK and builds the helper outside
the project. This is a core API. The CLI, agent installers and default
project selector do not discover or install Java tools.

Compile [SynapseJavac.java](SynapseJavac.java) with the same trusted JDK
that will run it. Set JDK_BIN and HELPER_DIR to canonical absolute paths
outside the workspace. Use a private, empty helper directory.

```sh
"$JDK_BIN/javac" -proc:none -d "$HELPER_DIR" backends/java/SynapseJavac.java
```

The host must independently grant the exact canonical root using
`SYNAPSE_TRUSTED_WORKSPACE`. Never derive that grant, the executable,
helper, source list or dependency paths from an MCP request or an
untrusted checkout. For a host with trusted Path values, construct
the monitor as follows.

```python
from synapse.core.watch import javac_workspace

workspace = javac_workspace(
    root,
    java=jdk_bin / "java",
    helper=helper_dir / "SynapseJavac.class",
    sources=("Parcel.java", "Rates.java"),
    classpath=(api_jar, support_jar),
)
```

The caller owns `with workspace.watch():` around its serving lifetime.
Pass the workspace to the existing path reader or caller-owned tool
registration. Reads may be unavailable while javac runs. Recreate the
monitor to change the source list, classpath order or membership, helper
or JDK. Recompile the helper before using multiple JARs. Keep the host JDK
installation stable throughout the session.

## Input and evidence limits

- Supply nonempty, unique, canonical root-relative UTF-8 Java files.
  Linked paths are rejected. Only these files belong to the build.
  Supply an ordered tuple of unique canonical absolute paths to class-only
  JARs. The existing `dependency=jar` spelling is equivalent to
  `classpath=(jar,)`. Omit both for an empty classpath. Supplying a
  dependency alongside a nonempty classpath fails. Manifests, resources, nested
  archives and source entries are unsupported. No dependency discovery,
  build scripts, annotation processing, module path or generated sources.
- The helper runs the JDK compiler API on private copies with an empty
  source path. It analyzes without generating or executing project
  bytecode. The protocol uses input ordinals and UTF-16 offsets. The
  adapter checks the source spelling before emitting UTF-8 spans. A
  mismatched position, including an unsupported escaped spelling, can
  withhold the entire generation.
- Only method invocations with a source declaration and enclosing method
  or constructor are considered. Static, private, final and final-class
  methods can supply call candidates. Abstract, potentially virtual and
  deferred uses supply declaration evidence only. Constructor targets,
  method references and external destinations have no edges here.
  The shared binder still decides whether a candidate enters a path.
- Source and JAR copies are passed as process arguments. Keep the input set small
  enough for the platform command line and the existing helper timeout.
  Each capture reads and hashes every JAR, including shadowed entries.

## Explicit Gradle JavaCompile export

An embedding host can select one completed task from a trusted local
build. The host owns the build, the export file and its approval. Synapse
never launches Gradle. Supply the canonical workspace grant described
above, a stable full JDK and the matching external helper.

```python
from synapse.core.watch import gradle_workspace

workspace = gradle_workspace(
    root,
    java=jdk_bin / "java",
    helper=helper_dir / "SynapseJavac.class",
    task=":compileJava",
    export=active_file,
    digest=approved_sha256,
)
```

Use a private, canonical regular file outside the project. Pin the
lowercase SHA-256 of the approved file bytes through a separate trusted
channel. Never take the executable, helper, task, export location or
approval from a project or MCP request. Publish by atomic replacement.
Remove the file before changing the intended build and leave it absent
if export fails. Restoring the approved bytes lets the monitor recover.
For new inputs, task selection, classpath order or source membership,
retire the old monitor and bind a newly approved export.

The UTF-8 JSON object has six required fields.

| Field | Host responsibility |
| --- | --- |
| `format` | `synapse-gradle/1` |
| `root` | Canonical absolute workspace path |
| `completed` | Array of successful task paths including the selected task exactly once |
| `data` | One [JavaCompile record](../../src/synapse/core/semantics/gradle.py) for that exact task |
| `scripts` | Object mapping `settings.gradle` and `build.gradle` to SHA-256 of their bytes |
| `inventory` | Sorted root-relative names using `/` separators of all Java files under `src`, including excluded files |

The host must capture one stable build and verify that the export is
complete. Only clean single-project tasks with explicit
filtered sources under `src`, unique ordered class-only JARs, and four
declared build outputs are supported. These outputs include the class,
generated source and header directories and the previous compilation
data file. Use the same JDK for source and target, UTF-8, `-proc:none`,
and the [supported options](../../src/synapse/core/semantics/gradle.py).
Release overrides, compiler argument providers, annotation processors,
module inference, directory dependencies, incremental or forked tasks
and extra flags are rejected.

Keep the inventory small. Reads enumerate `src` and recheck the record,
scripts, source bytes and JARs. The host must revoke selection for changes
outside those inputs, including plugins, properties or external settings.
Checks cannot make concurrent filesystem changes atomic.
