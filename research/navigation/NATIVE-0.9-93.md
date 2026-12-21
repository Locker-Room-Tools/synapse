# 0.9 cycle 93 · Offline grammar requirements

**Retain the full grammar cache for general offline installation.**
The priority cache used 6.79 MiB versus 171.80 MiB for the full
pack, a 96.05% reduction. Both gave the same structural results on our six-file
fixture. One additional Java file then stopped navigation for the
whole project until the missing parser was supplied. Keep explicit
installation and the current language coverage for 0.9.0.

## Cache size and setup

The [installed client](native93.py) compared fresh private environments
in a fixed order on macOS arm64 with Python 3.14.4. The development
wheel had the [cycle 92 digest](NATIVE-0.9-92.md#reproduction).
Outbound IP and checkout reads were denied during consumption.
The table counts uncompressed dylib bytes in the language pack
cache before the Java test. It excludes Python packages, filesystem
allocation overhead and optional analyzers.

| Cache | Files | Bytes | Codex offline install | C# | TS | TSX | Mixed |
| --- | ---: | ---: | --- | --- | --- | --- | --- |
| Empty | 0 | 0 | 67 missing | yes | no | no | no |
| TypeScript only | 1 | 1,787,792 | 66 missing | yes | yes | no | no |
| Priority families | 5 | 7,119,920 | 62 missing | yes | yes | yes | yes |
| Full | 67 | 180,148,928 | installed | yes | yes | yes | yes |

A yes means that doctor passed and both MCP tools returned structural
evidence for the project. The installed CLI could start a server
directly even when `synapse install codex --offline` exited 2 before
creating an MCP entry. That command checks the entire supported
registry, independently of the files in the current project.

The priority cache contained Go (232,664 bytes), Python (862,768),
Rust (2,399,360), TypeScript (1,787,792) and TSX (1,837,336).
The C# parser came from tree-sitter-c-sharp 0.24.0 in all four
environments. Its installed binding added 7,354,688 bytes outside
the pack. The full pack had 67 files and 70 names from
`downloaded_languages()`. Separate single-file checks showed that
bash also reports shell, commonlisp reports lisp and groovy reports
gradle. The nu binary reports nushell. Count files for delivery.

## Workspace readiness and parsing

Each session advertised only orient and inspect. The driver supplied
no project grant. Every successful orientation checked the indexed
file count, language coverage and both symbol handles. Inspection
checked caller source and a path with source requested. Every path
used `indexed-exact-scoped-calls`, reported non-exhaustive coverage
and hit no limits.

- The mixed project contained one file for each of C#, Go, Rust,
  Python, TypeScript and TSX. Priority and full caches returned
  identical handle pairs and path outcomes. C#, Go, Rust, Python
  and TypeScript found the direct call and its source. In the JSX
  expression the TSX caller source contained `tsxLeaf()`, but the
  path was `not-found` in both caches. A parsed file can still lack
  a proven call.
- With an empty pack, even a C# query on the mixed project returned
  a tool error naming go, python, rust, tsx and typescript. With only
  TypeScript cached it named the other four. A standalone TSX file
  still required tsx. The independent C# project worked throughout.
- Doctor checked the project's files. On fresh copies of the mixed
  project it indexed six files with either sufficient cache. With
  either insufficient cache it exited 1 at the first missing parser
  (go here). The [navigation preflight](../../src/synapse/core/lifecycle.py)
  instead collected all missing names required by the workspace.

## Adding a language

In each session the driver opened a separate C# project, saved both
handles and added a Java file. The first immediate orientation still
listed only C# in coverage and marked both Java names unmatched.
That snapshot described the previous index. It could not answer
whether the new file contained a declaration.

The first observed change came 5.12–5.63 seconds after the write
with shared polling and a half-second sampling interval. The full
cache admitted Java and preserved the C# handles. In the three other environments the
workspace watcher stopped with a missing Java grammar error. Both
orientation for Java and source inspection by the old C# handle
reported the missing grammar. Doctor failed at indexing. No parser
appeared automatically.

Copying only the Java binary from the private inputs restored both
languages in the same MCP session. Doctor indexed two files, the
C# handles round-tripped and the C# path was found. Java source
showed `javaLeaf()` but the structural path was `not-found` with
both the complete and repaired caches. This was a controlled cache
copy. The supported [installation workflow](../../docs/installation.md#first-request-in-a-repository)
still uses explicit grammar installation.

## Bounds and next step

These small projects exercised shared polling on one Mac. The test
did not measure event-driven refresh, real repository coverage,
cross-platform delivery or compressed transfer size. No production
behavior changed. The [mixed repository replay](NATIVE-0.9-94.md) compared real
snapshots against the complete cache.

## Reproduction

Use the [cycle 91 prerequisites](NATIVE-0.9-91.md#reproduction) and
the local grammar cache for tree-sitter-language-pack 1.28.1. The
[launcher](host91.sh) still locates host runtimes. This replay needs
no optional helper packages. [Dependency wheels](pack91.py) rebuilt
from uv's cache are test inputs only. Use a fresh directory per run.

```sh
(
set -eu
umask 077
b=$(mktemp -d /private/tmp/gram93.XXXXXX)
inputs="$b/inputs"
logs="$b"
mkdir -p "$inputs/wheels"
uv build --offline --wheel --out-dir "$inputs/wheels"
shasum -a 256 "$inputs"/wheels/*.whl
uv pip install --offline --link-mode=copy --target "$b/resolved" --python .venv/bin/python "$inputs"/wheels/*.whl
cp -R "$(.venv/bin/python -c 'from tree_sitter_language_pack import cache_dir; print(cache_dir())')" "$inputs/grammars"
.venv/bin/python -I research/navigation/pack91.py prepare "$b"
for arm in empty ts priority full; do
  sh research/navigation/host91.sh "$b" "$arm" native93 > "$logs/$arm.log" 2> "$logs/$arm.err" || {
    tail -8 "$logs/$arm.log"
    tail -14 "$logs/$arm.err" |cut -c1-215
    exit 1
  }
  grep -E '^(cache|after poll|doctor cold-doctor)' "$logs/$arm.log"
done
for arm in priority full; do
  grep '^evidence mixed' "$logs/$arm.log" > "$logs/$arm.mixed"
done
diff -u "$logs/priority.mixed" "$logs/full.mixed"
.venv/bin/python -I research/navigation/pack91.py check "$b"
)
```
