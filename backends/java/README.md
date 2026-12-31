# Explicit javac provider

For a trusted multi-module project, see [Gradle and Maven setup](../../docs/installation.md#install-for-a-gradle-or-maven-project).
The explicit monitor below remains available for host-supplied inputs.

## Verify a Java call from the CLI

Install the Synapse wheel and Java grammar first. Set and export
`JAVA_HOME` to the absolute path of a trusted full JDK (tested with JDK 25).
Run `synapse backend install java` in a trusted environment. It compiles
the bundled source with annotation processing disabled, checks that the
helper starts and prints its absolute class file path on stdout. It needs
no checkout, network access or project build. It never searches PATH for a JDK.

The command replaces `backends/java/SynapseJavac.class` under the Synapse
data directory only after success. Keep that directory private and outside
the workspace. Rerun after changing JDK or upgrading Synapse, then restart
the server. Installation grants no workspace access. You can still pass
your own compatible class file to `--java-helper`.

This POSIX example creates a small project and grants access to it.

```sh
set -eu
JDK_BIN="$(cd "${JAVA_HOME:?Set JAVA_HOME}/bin" && pwd -P)"
WORK="$(mktemp -d)"
WORK="$(cd "$WORK" && pwd -P)"
ROOT="$WORK/project"
mkdir -p "$ROOT/src/nested"
HELPER="$(synapse backend install java)"
cat > "$ROOT/src/App.java" <<'JAVA'
class App {
  int quote(byte n) { return Fees.pick(n); }
}
JAVA
cat > "$ROOT/src/nested/Fees.java" <<'JAVA'
class Fees {
  static int pick(Byte n) { return 22; }
  static int pick(int n) { return 11; }
}
JAVA
SYNAPSE_TRUSTED_WORKSPACE="$ROOT" synapse serve --workspace "$ROOT" \
  --java-executable "$JDK_BIN/java" --java-helper "$HELPER" \
  --java-source-dir src
```

The last command starts an MCP stdio server and waits for a client.
Use that command, its expanded paths and the grant in your MCP client.
For a real project, grant only the reviewed canonical root. Keep the
executable and compiled helper outside it under host control. Never
take either path or the grant from repository configuration.

1. Call `synapse_orient` with `{"terms":["quote","pick"]}`. Decode
   `matches` with `match_fields`. Take the handle for `quote` and the
   handle for `pick` on line 3 of Fees.java.
2. Call `synapse_inspect` with `{"mode":"path","symbols":["<quote>","<pick>"]}`
   using those handles. Retry briefly if `coverage.reason` is `pending`.
   Expect `status="found"`, `coverage.scope="verified-backend-calls"`,
   `coverage.provider="javac"` and one hop with `res="backend"`.
   Java widens byte to int before boxing. The line 2 overload should
   return `not-found` for this project.
3. Restart without the grant or with a missing helper. The server
   warns on stderr and stays structural. The path scope becomes
   `indexed-exact-scoped-calls`. Inspect the caller alone with
   `focus="source"` to read the call. A structural gap leaves the
   destination unknown.

To find the overload without supplying a destination, call `synapse_inspect`
with `{"mode":"definition","symbols":["<quote>"],"line":2,"column":35}`.
Column 35 is the first UTF-8 byte of `pick` in the saved caller above.
Expect `definition.file="src/nested/Fees.java"` and `definition.line=3`.
Retry briefly for `definition_rejected="pending"`. A rejection leaves the
target unresolved. This mode requires a trusted javac monitor and a fixed
method call. It reads published evidence without starting a compilation.

### Source selection and refresh

With an exact root grant and the helper installed, you can shorten the
command above to `synapse serve --workspace "$ROOT" --java-source-dir src`.
Export `SYNAPSE_TRUSTED_WORKSPACE="$ROOT"` and the same absolute `JAVA_HOME`
first. Keep the same Synapse data directory. Each explicit tool path overrides
its own default, even if invalid. The server never installs missing tools.

Choose one source selection with `--workspace`.

- `--java-source-dir src` approves one workspace-relative subdirectory.
  The server checks the exact root grant before walking the directory.
  At startup it collects regular files with the case-sensitive `.java`
  suffix recursively, sorted by workspace-relative path. This includes
  hidden and generated sources even when structural indexing ignores
  them. Choose a narrow tree such as `src/main/java`. Only indexed
  declarations can supply handles.
- `--java-source src/App.java --java-source src/nested/Fees.java` selects
  just those two files. Repeat the flag for each approved file.

Use UTF-8 sources and forward slashes in relative paths. Mixing forms
or repeating the directory option is a CLI error. Absolute paths, `.`,
`..` components, extra separators and trailing slashes are invalid
directory selections. A missing, unreadable or empty selection, a linked
directory or any symlink or junction in the tree leaves the session
structural. No other project is selected.

Membership stays fixed for the session. The monitor rechecks the bytes
at the selected paths. Edits invalidate previous evidence and trigger
background analysis. Deleting a selected file can make verification
unavailable until it is restored. New files are outside the approved
list even if they appear in structural search. Restart the server after
adding, removing or renaming files to select the new set.

This selects one plain Java compilation using the JDK defaults, with no external
classpath, project discovery, Android, framework inference, mixed builds
or build tool execution. Do not combine with `--approve-manifest`.
After successful startup, compiler errors or changing inputs can yield
`unavailable` or `stale` in verified mode. Ordinary source reads remain
available. Doctor launches a separate session without the Java options.

## Embedding host setup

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
or JDK. Recompile helpers that predate multiple JAR support before using
an ordered classpath. Keep the host JDK stable throughout the session.

## Go to a fixed call target from an embedding host

Synapse 0.9.6 adds an opt-in lookup for Python hosts. It reads a published
snapshot, returns at most five lines within 1,024 JSON bytes
and adds no CLI option or MCP tool.

Suppose an editor already has the enclosing method handle and a cursor
on the first byte of a called name. Use the existing read-only index
and approved Java monitor for the same root. Capture the published
snapshot with the request while the monitor is running. If it is absent,
report that verification is unavailable. Keep that snapshot through the
lookup so a later publication cannot silently answer an earlier request.

```python
import json
from synapse.core.navigation import inspect_java_call_target

request = workspace.current()
if request is not None:
    result = json.loads(inspect_java_call_target(index, workspace, request, caller, line, column))
    if "gap" in result:
        print("No verified destination", result["gap"])
    else:
        print(result["h"], result["file"], result["line"], result["source"])
        if result["truncated"]:
            print("Partial declaration source")
```

Both coordinates are one-based. Convert the prefix before the invoked
identifier on its line to UTF-8 bytes and add one to its byte length.
For example, consider `Fees.pick(b)` with overloads for `int` and `Byte`. With
`byte b`, Java widens to `int` before considering boxing to `Byte`.
Use the byte column of the `p` in `pick`. The lookup returns the `int` overload.

The 0.9.5 path reader needs a proposed destination. A host that tries
the boxed overload first checks two paths, then inspects the chosen
method for source. A position lookup accepts no proposed target and
returns bounded source in the same response. It still needs the exact
position and a current publication. A gap supplies only a reason and
proves no absence. Do not retry at a neighboring byte or reuse a previous
target after an edit. The lookup excludes constructors, virtual dispatch, deferred
calls and initializers outside methods.

## Inline Java targets in inspect (opt-in pilot)

On a build containing this pilot, an embedding host can enable inline
targets when it first registers a dedicated server. Use the approved
`workspace` above for one canonical root. Keep the grant in the host
environment and pass that root as `workspace_path` on requests.

```python
from mcp.server.fastmcp import FastMCP

from synapse.mcp.profiles import ToolProfile
from synapse.mcp.server import register_tools

server = FastMCP("synapse")
register_tools(server, ToolProfile.DEFAULT, workspace=workspace, inline_java=True)
with workspace.watch():
    server.run(transport="stdio")
```

Omit `inline_java` to keep structural replies. A host calling core directly
can pass `inline_java=workspace` to `inspect_symbols`. Neither an MCP
argument nor a repository setting can enable the pilot. Only a directly
bound Java monitor qualifies. The host owns analysis and shutdown.
Inspect checks published inputs synchronously and never launches javac
or waits for a publication.

Inspect one Java method with default mode and focus. A complete source
view with one eligible line of two ambiguous references can gain a
top-level `javac_calls` array in source order. Each `use` is a one-based
[line, UTF-8 byte column] pair. The other keys are `h`, `file`, `line`,
`source` and `truncated` for the target method. Check truncation before
interpreting the excerpt. The calls establish individual fixed targets.
Their order says nothing about data flow or execution order.

The pilot examines at most 32 caller candidates and returns up to 12
lines per target, with a 1,024-byte limit per serialized target before
adding `use`. Both must fit alongside the complete original reply.
One additional reference on that line may keep its structural target
when javac independently confirms the same target and caller at the
same byte. Only the two ambiguous uses receive excerpts. An unresolved
extra, three ambiguous uses, more than three references, omitted
outgoing sites, ownership gaps, changed inputs, withdrawal or insufficient
space leave the structural reply unchanged.
An absent array is inconclusive. The graph and structural resolution
labels stay unchanged even when both targets are present.

## Upgrading from v0.9.4

Updating the Python package leaves the external helper unchanged. Both
the v0.9.4 and current helpers report `synapse-javac/1` for ordinary
inputs. That handshake alone cannot confirm duplicate-entry checks.

| Host input | Protocol | Duplicate class entry within one JAR |
| --- | --- | --- |
| Direct `javac_workspace`, including `dependency=jar` | 1 | The v0.9.4 helper can accept it. Rebuild to reject it during analysis. |
| `gradle_workspace` with `options.release: null` | 1 | The updated host rejects it before starting either helper. |
| `gradle_workspace` with a matching integer release | 2 | The updated host rejects it before launch. Valid exports require the rebuilt helper for `--release`. |

Even byte-identical duplicate entries are rejected by the current helper,
including in a shadowed JAR. The same class name in **different** JARs
remains valid and classpath order determines precedence.

For clean class-only inputs on protocol 1, an approved v0.9.4 helper
remains usable. To enforce the new checks on direct builds or enable
protocol 2, compile the current source as shown above and approve the new
class file through the host's trusted process. Stop the old monitor and
create a new one with that helper. The monitor holds the helper bytes
captured at construction. Replacing the file alone cannot upgrade it.

An unchanged approved Gradle export can keep its digest after a helper
upgrade. If a JAR needs correction, obtain a clean build from its trusted
producer. For Gradle, revoke the old export before changing inputs,
then capture and approve the new export before recreating the monitor. Changing
the release setting also requires a fresh export and approval.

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
build. The host owns the build, the export file and its approval. This API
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

Use this workspace with the [fixed call lookup](#go-to-a-fixed-call-target-from-an-embedding-host)
inside the same watch session. A matching `options.release` needs no
extra lookup argument. If the export, a selected source or a JAR
changes, discard the pending answer. Even after restoring the approved bytes,
capture a fresh `workspace.current()` for a new request. The old snapshot
stays stale. The [Gradle regression test](../../tests/core/navigation/test_java_call_target.py)
checks both overloads against the compiled class and exercises recovery.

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
filtered sources under `src`, unique ordered JARs as described below, and four
declared build outputs are supported. These outputs include the class,
generated source and header directories and the previous compilation
data file. Use the same JDK for source and target, UTF-8, `-proc:none`,
and the [supported options](../../src/synapse/core/semantics/gradle.py).
The required `options.release` field may be null or an integer equal to
the trusted JDK feature version. For example, with JDK 25 set Gradle's
`compileJava.options.release.set(25)` to request `--release 25`. Rebuild
the helper first. The host requires the release-aware handshake and
passes the exact value to javac. Null keeps the original protocol and
omits the flag. Older helpers remain usable for that case.

Other release levels, raw release flags in compiler arguments, compiler
argument providers, annotation processors, module inference, directory
dependencies, incremental or forked tasks and extra flags are rejected.

### Approved Gradle archives

A dependency can change the selected workspace method even when no
project source changes. In the [external JAR test](../../tests/core/navigation/test_java_call_target.py),
`Fees.pick(Input.VALUE)` selects `pick(int)` for a primitive `byte` field
and `pick(Byte)` for a boxed `Byte` field. Replacing the JAR at the same
path, size and modification time invalidates the old approval. Restore
the pinned bytes to recover the original selection, or explicitly rebuild
and approve a fresh export before using the replacement.

Use class-only JARs by default. With an explicit matching release and
a rebuilt helper, a Gradle export may also use a multi-release JAR under
these constraints.

- Keep the original, pinned archive bytes and order. The JDK selects
  versioned classes. Repacking or flattening can change its choice.
- Use one canonical `META-INF/MANIFEST.MF` of at most 8192 bytes with
  `Manifest-Version: 1.0` and `Multi-Release: true`. Only one main
  section with printable ASCII attributes, CRLF lines and a final blank
  line is supported. Folded lines, repeated keys and any `Class-Path`
  attribute fail validation, even if it names an approved dependency.
- Besides directories and ordinary classes, only versioned classes under
  `META-INF/versions/N/` (decimal N from 9) and the versioned descriptor
  `META-INF/versions/9/module-info.class` are supported. The descriptor
  stays on the classpath. Module inference remains disabled.
- Duplicate entry names, ambiguous paths, additional resources, signature
  files and unmarked version directories containing classes are rejected.
  The plain `javac_workspace` interface still excludes manifests.

The rebuilt helper rechecks private archive copies before setting the compiler
classpath.

Keep the inventory small. Reads enumerate `src` and recheck the record,
scripts, source bytes and JARs. The host must revoke selection for changes
outside those inputs, including plugins, properties or external settings.
Checks cannot make concurrent filesystem changes atomic.
