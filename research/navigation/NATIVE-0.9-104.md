# 0.9 cycle 104 · Local release rehearsal

**Hold the tag for one project setup issue.** The versioned 0.9.0
wheel installed cleanly and upgraded a running 0.8.0 installation.
The saved project MCP command still worked. Repeating Codex project
setup through the upgraded CLI incorrectly reported a conflict when
uv changed the interpreter alias. Global installation was unaffected.

## Candidate and release checks

The input snapshot used feat/0.9.0 at 7e2f74c plus 43 modified tracked
files and 94 untracked research files from cycles 64–103. Of 1,215
input files, 1,121 were tracked. There were no deletions. The copy
used the working bytes of each tracked file and only the reviewed
reports, scripts, tests and patches under research/navigation/ from
the untracked list. No symlinks, Git metadata, private .ai files,
developer environments, caches or prior build outputs were included.
The cycle 104 scripts and report were written after the snapshot.

In the disposable tree only, change the package version to 0.9.0,
move Unreleased under a dated 0.9.0 heading and run uv lock offline.
Only the root package version changed in the lock. The
[workflow](../../.github/workflows/release.yml) version check used
GITHUB_REF_NAME=v0.9.0 as a local variable. Its extraction step
produced 4,191 bytes matching the original notes including the
breaking change to dedicated instruction files. No Git tag was created.

| Check on macOS arm64, Python 3.12.13, uv 0.11.6 | Result |
| --- | --- |
| Locked dev environment in a separate copy | Ruff lint and format passed. Strict mypy passed on 259 files. |
| Release test job | 3,022 passed, 24 skipped, one AnyIO pytest deprecation warning, 93.32% coverage against 85% required |
| Source distribution | 1,217 files. Every input matched, plus the workflow's release-notes.md and generated PKG-INFO. All ten backend files present. |
| Wheel built from sdist | All 272 package files matched the sdist and cycle 103 wheel, including 117 Python modules, 135 query files, both snippets and the skill. |
| Fresh venv smoke | pip check, help, install and init previews, 68 grammar checks, index and version succeeded. 650 files indexed, 13,614 symbols. |

The old wheel came from git archive v0.8.0 at 99a123c and matched
[cycle 82](NATIVE-0.9-82.md). SHA-256 values for this rehearsal follow.
The sdist includes research and will change when the new files land.

| Artifact | SHA-256 |
| --- | --- |
| 0.8.0 wheel | `5328467f2f7d8c6bf334f9b213fdc1f7cccab58d2046aa4d5e3786081c34a143` |
| 0.9.0 wheel | `9c04fc0e3c07deed2b124b9d88a0aca5c2bce59ff9e1ab3a4209e507ab5633ae` |
| 0.9.0 source | `859fae9f615c867e9268c6048aa6943e04256564725e8e89d39fcf8f6fc4a265` |

## Fresh installation and upgrade

The [launcher](host104.sh) isolated each home and blocked outbound
IP and checkout reads. It installed by package name from local wheels.
For upgrades only 0.8.0 was available at first. Adding the new wheel
and running uv tool upgrade exercised a real version transition
without a forced reinstall. The [client](native104.py) checked all
installed package files, the configured server and the same mixed
project as [cycle 102](NATIVE-0.9-102.md). It ran without optional
language tools and without workspace trust.

- All 12 handles matched across 0.8.0, upgraded 0.9.0 and fresh 0.9.0.
  Both MCP tools returned structural evidence. Five paths were found.
  The TSX call inside JSX remained an inconclusive miss.
- Both 0.9.0 installations returned current Python source after a
  save and passed all 11 user-scope doctor checks. Seven Codex files
  matched byte for byte, including local notes and a personal skill
  file. No project files were added by global setup.
- Immediately after the upgrade, status showed a 0.9.0 runtime with
  the prior 0.8.0 watcher. By the end of each run, the watcher had a
  new PID and reported 0.9.0. Writer contract 43 remained current.
  Restart existing MCP clients after upgrading.

## Project setup conflict

Two independent upgrades reproduced this sequence in disposable
projects. The original managed TOML block launched the tool environment's
bin/python. After upgrade, the synapse launcher used bin/python3.
Both paths were in the same bin directory, referred to the same file
and returned identical sys.prefix, Synapse import path and version.
The [renderer](../../src/synapse/cli/adapters/render.py) uses
sys.executable for a pinned server. The [installer](../../src/synapse/cli/installer.py)
compares the complete managed TOML block literally.

- Both project and user diagnostics passed. Launching the exact saved
  project command listed the two tools and located hello in demo.py.
- The setup preview succeeded. The actual setup exited 2 with
  `Synapse MCP block already exists`. The lower-level MCP install
  preview caught the conflict. Running setup with the originally
  pinned interpreter succeeded. All nine captured files were unchanged.
- In a separate control, editing both managed instruction blocks
  produced the expected scope-specific modified warnings. Install
  and setup exited 2 and preserved the edited bytes. No force was used.

[Cycle 105](NATIVE-0.9-105.md) resolved this conflict and aligned
preview with writes. The project arm of the launcher now requires
the fixed behavior. With the original candidate it exits at the
MCP install preview.

## Reproduction

Use a private Mac with the two locally built wheels in PREVIOUS/old
and PREVIOUS/package, Python 3.12, an environment with the
[cycle 91 wheel cache](NATIVE-0.9-91.md) and 67 parser binaries.
The dependency wheels are local fixtures reassembled from uv's
cache. Keep the candidate and the old wheel in separate directories.
The commands leave temporary homes for inspection.

```sh
(
set -eu
base=$(mktemp -d /private/tmp/release104.XXXXXX)
echo "$base"
mkdir "$base/old"
cp "$PREVIOUS"/old/*.whl "$base/old/"
mkdir -p "$base/inputs/wheels"
cp "$PREVIOUS"/package/*.whl "$base/inputs/wheels/"
uv pip install --offline --link-mode=copy --target "$base/resolved" --python "$(uv python find 3.12)" "$base"/inputs/wheels/*.whl
cp -R "$(.venv/bin/python -c 'from tree_sitter_language_pack import cache_dir; print(cache_dir())')" "$base/inputs/grammars"
.venv/bin/python -I research/navigation/pack91.py prepare "$base"
for arm in fresh upgrade project; do
  sh research/navigation/host104.sh "$base" "$arm" > "$base/$arm.log" 2>&1
done
cmp "$base/fresh/fresh.json" "$base/upgrade/after.json"
cmp "$base/fresh/agent.json" "$base/upgrade/agent.json"
.venv/bin/python -I research/navigation/pack91.py check "$base"
)
```

## Remaining release actions

Cycle 105 completed the project setup comparison. Review and
land the intended source, tests and research. Prepare the real version,
lock and upgrade notes together and rebuild from the clean release
commit. Run the [CI matrix](../../.github/workflows/ci.yml) including
Ubuntu, Windows and the dependency audit before tagging. This run
did not exercise remote publishing, a live Codex client, other operating
systems or optional analyzers. Keep the [five-family limitations](NATIVE-0.9-102.md#five-optional-integrations)
in the release guidance. Working package metadata, release notes and
Git refs were left unchanged.
