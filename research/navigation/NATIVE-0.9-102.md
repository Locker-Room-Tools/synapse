# 0.9 cycle 102 · Release readiness

**The default install works on the tested host. Hold the release tag.**
A fresh global Codex installation served six source types without
optional language tools. The remaining setup issue is diagnostic.
Even with explicit user scope, doctor checks the project's instruction
file. [Cycle 103](NATIVE-0.9-103.md) fixed this diagnostic.

## What a user gets

The [replay](native102.py) followed the [global
installation](../../docs/installation.md#global-install) in a new
home on macOS 27.0.1 arm64, uv 0.11.6 and Python 3.12.13. It supplied
the local wheel instead of the published package name. Only uv's
tool bin directory was on PATH. The tool install resolved 36 packages.
An explicit Codex install downloaded 67 parser binaries (180,148,928
unpacked bytes). The C# binding came from the Python installation.
Both previews left the configuration absent.

The launcher blocked checkout and developer cache reads. After
setup it also blocked outbound IP. A standalone client launched
the exact generated command, `synapse serve`, in the test project.
No Codex UI was involved. The first request had no workspace
argument. The server advertised only orient and inspect, with no
verification grant. All six callers returned current source. Five
structural paths were found. The call inside JSX returned the
[expected inconclusive miss](NATIVE-0.9-93.md). The path search
did not claim exhaustive coverage. The project retained exactly its
six files. A second index pass reused all six and reported 14 symbols.

### Diagnostic gap

| Installed CLI after global setup | MCP configuration | Instructions |
| --- | --- | --- |
| doctor | No agent check | No agent check |
| doctor --agent codex | Project entry absent | Project file absent |
| doctor --agent codex --scope user | Global entry found | Project file absent |

All three commands exited zero. The first had no warnings. The
generated global AGENTS.md contained Synapse guidance and the
managed skill was present. A second CODEX_HOME with only a copy
of config.toml gave exactly the same instruction warning as the
complete installation. The [doctor implementation](../../src/synapse/cli/doctor.py)
passes scope to the MCP check, while the instruction check always
uses the project target. The current [documentation](../../docs/installation.md#supported-agents)
distinguishes global and project paths. A missing project file is
normal after global setup. Keep the existing project check by default
for Codex. Make explicit user scope meaningful without modifying files.

## Five optional integrations

[Cycle 97](NATIVE-0.9-97.md) measured the following **direct pairs**
on prepared hosts with known endpoints. This cycle compared package
bytes and exercised the default installation. It did not repeat the
semantic benchmarks. The fixture distribution favors Go and Rust.

| Family | Structural → verified | Tested host requirement and limit |
| --- | ---: | --- |
| [Go](NATIVE-0.9-98.md) | 44 → 48 of 48 | Approved executable and matching SDK. A portable build needs host SDK selection. Building offline took six module files. |
| [Rust](NATIVE-0.9-101.md) | 4 → 46 of 46 | Analyzer, SCIP decoder and protobuf together, matching toolchain and rust-src, Node and a populated Cargo cache. Restart after cache repairs. |
| [C#](NATIVE-0.9-99.md) | 11 → 14 of 14 | Complete Roslyn output with MSBuild host, compatible SDK and one restored target. Building the helper needed 18 archives. Evaluation can write under obj. |
| [TS and TSX](NATIVE-0.9-100.md) | 2 → 9 of 14 | Node, TypeScript 6.0.3 and matching calls.cjs. Five member pairs remain unresolved. The labelled benchmark used TypeScript. |
| [Python](NATIVE-0.9-100.md) | 14 → 14 of 14 | Node, Pyright 1.1.414 and the server interpreter with required imports. Restart after environment changes. |
| Total | 75 → 131 of 136 | No structural hit lost. Two negative searches hit depth limits. |

Keep verification experimental and explicitly trusted. The host
supplies tools and restores project dependencies separately. The
[staging fixture](host88.py) is research code. The wheel contains
no tool installer, language executables or automatic trust grant
for these integrations. Keep additional languages, TypeScript
service reuse and package trimming outside this release decision.

## Local release checks

- The wheel built from the sdist matched cycle 97 byte for byte,
  SHA-256 `26597f4ec9682e7943e67d9ae34b38172c54d6962a68c81c8737d950e97a4613`.
  All 272 package files matched the sdist and checkout, including
  117 Python modules, 135 query files, both instruction snippets
  and the managed skill. All ten backend source and build files
  in the sdist matched cycle 97. The initial sdist added nine files,
  changed six and removed none, entirely under docs/ and research/.
  Subsequent reports and drivers also change that archive.
- A separate fresh Python 3.12 venv passed uv pip check, help, install
  and init previews, grammar verification, indexing and version checks
  using the cached parsers. Indexing the sdist's src/ stored 117 files
  and 3,267 symbols.
- Lock check, repository Ruff lint and format, and strict mypy passed.
  The locked Python 3.12.13 dev suite passed 3,015 tests, skipped 24
  and reached 93.30% coverage. The worktree Python 3.14.4 suite passed
  3,019, skipped 20 and reached 93.12%. Both exceeded 85% and emitted
  one AnyIO pytest deprecation warning.

**Before tagging.** The tested working tree includes uncommitted
runtime and helper changes. Review and land the intended changes,
including tests. The [release workflow](../../.github/workflows/release.yml)
would reject v0.9.0 today. Both project metadata and the lock still
say 0.8.0 and the notes are under Unreleased. At release time, cut
the versioned notes including the instruction replacement change,
update the version and lock together and recheck clean artifacts
and CI. Linux and Windows jobs, publisher provenance and publication
were outside this run. No version, tag, production code or MCP API
changed.

## Replay the fresh install

Use a Mac with the pinned Python and uv, a warm build cache and
network access for explicit dependency and grammar installation.
The temporary directory holds the new home and logs. The script
copies only the two standalone test clients alongside the wheel.
The client now checks the corrected cycle 103 behavior. Use the
original cycle 102 client and wheel to reproduce the warning.

```sh
(
set -eu
b=$(mktemp -d /private/tmp/ship102.XXXXXX)
echo "$b"
uv lock --offline --check
uv build --offline --out-dir "$b/package"
mkdir -p "$b/inputs" "$b/home" "$b/tmp" "$b/project"
cp "$b"/package/*.whl "$b/inputs/"
mkdir -p "$b/research/navigation"
cp research/navigation/native93.py "$b/research/navigation/"
cp research/navigation/native102.py "$b/"
uv=$(command -v uv)
py=$(uv python find 3.12)
checkout=$(git rev-parse --show-toplevel)
profile="(version 1)(allow default)
(deny file-read* (subpath \"$(dirname "$checkout")\") (subpath \"$HOME/.cache/uv\")
 (subpath \"$HOME/Library/Caches/tree-sitter-language-pack\") (subpath \"$HOME/.local/share/synapse\"))
(deny file-write* (subpath \"$HOME\") (subpath \"$b/inputs\"))"
cd "$b/project"
isolated() {
  /usr/bin/env -i HOME="$b/home" TMPDIR="$b/tmp" PATH="$b/home/.local/bin" \
    UV_PYTHON="$py" UV_PYTHON_DOWNLOADS=never UV_CACHE_DIR="$b/uv-cache" \
    /usr/bin/sandbox-exec -p "$profile" "$@"
}
synapse="$b/home/.local/bin/synapse"
python="$b/home/.local/share/uv/tools/locker-room-tools-synapse-mcp/bin/python"
isolated "$uv" --no-config tool install "$b"/inputs/*.whl
isolated "$python" -I -c 'from tree_sitter_language_pack import downloaded_languages,cache_dir; print(cache_dir()); assert not downloaded_languages()'
isolated "$synapse" --version
isolated "$synapse" --help > "$b/help"
isolated "$synapse" install codex --dry-run
isolated "$synapse" init --path . --dry-run
test ! -e "$b/home/.codex/config.toml"
isolated "$synapse" install codex
test ! -e "$b/home/.local/share/synapse/workspaces-shared-v1"
profile="$profile (deny network-outbound (remote ip \"*:*\"))
(deny file-read* (subpath \"$b/release-venv\") (subpath \"$b/uv-cache\"))"
isolated "$python" -I -u "$b/native102.py"
isolated "$synapse" grammars install
isolated "$synapse" index .
isolated "$synapse" --version
isolated "$synapse" watch stop --workspace .
)
```
