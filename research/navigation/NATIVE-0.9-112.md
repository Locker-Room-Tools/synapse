# 0.9 cycle 112 · Candidate inventory

**The local rehearsal passed. Hold the release for a reviewed commit
and native CI results.** The checkout on `feat/0.9.0` still points to
`7e2f74c`. Its Git index, refs, Python version, lock and changelog stayed
unchanged. No remote branch, release or tag was created.

## Candidate boundary

The test snapshot had 1,121 tracked files and 121 reviewed additions.
The additions comprised 106 research files, eleven plugin files,
two catalogs, the launcher attributes and the plugin tests. There were
55 tracked edits after cleanup and no deletions. The final package
recheck also included this report and the updated research links. A
local patch against the branch tip reproduced the complete working
tree in a second disposable index, including file modes.
Neither snapshot included the private handoff, caches, virtual environments,
local databases, Git metadata or symlinks.

Two issues surfaced only after staging the new files in a disposable
clone. The mirrored skill used Markdown hard breaks with trailing spaces.
Both copies now use a list with the same wording.
An empty context line in [the cycle 80 patch](coalesce80.patch) contained
one space. The cleaned patch passed `git apply --check` and produced
byte-identical Python with `patch -p1`. The complete staged diff passed
`git diff --cached --check`.

The skill was the only changed package file compared with the
[cycle 108 wheel](NATIVE-0.9-108.md). The [pin](../../plugins/synapse/requirements.txt)
now matches the new wheel. Both manifests moved to plugin 0.9.3.
This is separate from the Python release number. The plugin launchers,
server APIs and approval boundaries are unchanged.

## Release rehearsal

On macOS arm64 with uv 0.11.6, use an independent local clone of
the branch with no checkout. Review `git ls-files --others --exclude-standard`
in the source worktree. Copy the tracked working files and approved
additions into the clone, preserving modes. Stage there and check out
the staged index into empty test and build directories. Check for
missing tracked files, unintended additions, case collisions and links
before building. Only `plugins/synapse/launch` was executable. The
[attributes](../../.gitattributes) supplied LF for it and CRLF for
`launch.cmd` on checkout.

In the disposable copy run `uv version --frozen 0.9.0` and `uv lock`.
Only the editable root version changed in the lock. Move the Unreleased
text under a dated 0.9.0 heading in that copy. Follow the
[release workflow](../../.github/workflows/release.yml) with
`GITHUB_REF_NAME=v0.9.0` for the local version, notes, build, inventory,
pin and fresh install steps. Keep test environments separate from build
inputs. Give the CLI smoke test its own data directory and temporary paths.

| Check | Result |
| --- | --- |
| Source archive, final recheck | 1,243 inputs plus extracted release notes and generated PKG-INFO. All input bytes and file modes matched, including all ten backend files. |
| Wheel | 272 package files and five metadata entries. Every package file matched the source archive, including 135 query files. RECORD hashes and lengths verified. |
| Wheel SHA-256 | `20d36818c97c7a619cf6664425e4c1a77aa879f4325b14b19841a4a5a14648cf` for both the direct build and the wheel built from the sdist. |
| Fresh install | Dependency check, CLI help, Codex install preview, init preview, 68 grammar checks, indexing and version passed. The test snapshot indexed 656 files and 13,732 symbols. |
| Plugin install | [Full launcher and client replay](clients111.py) passed. Codex 0.177.4 and Claude Code 2.1.337 each discovered exactly the two default tools through their local catalogs. |
| Additional checks | Ruff, formatting, strict mypy, actionlint and lock checks passed. The CI dependency audit reported no known vulnerabilities in the locked local environment and skipped the editable root. |

## Test matrix

The [release test job](../../.github/workflows/release.yml) uses the dev
extra. The [CI suite](../../.github/workflows/ci.yml) adds events. All
runs below used isolated copies and the same release metadata.

| Python | Extras | Passed | Skipped | Coverage |
| --- | --- | ---: | ---: | ---: |
| 3.12.13 | dev | 3,045 | 24 | 93.35% |
| 3.12.13 | dev, events | 3,049 | 20 | 93.36% |
| 3.13.13 | dev, events | 3,049 | 20 | 93.36% |
| 3.14.4 | dev, events | 3,049 | 20 | 93.20% |

The coverage floor is 85%. The additional cycle 84–89 and packaging
research checks passed 58 tests. The suites reported the existing
AnyIO pytest deprecation warning.

## Remaining release work

1. Review the intended additions and land the complete candidate. The
   push and pull request history for the current HEAD had no runs.
   The [native plugin job](NATIVE-0.9-111.md#native-command-resolution)
   exists only in the working changes at this checkpoint. Obtain Ubuntu
   and Windows results on the actual revision, including the audit.
2. Follow the [release checklist](../../.agents/skills/release/SKILL.md)
   for the actual version, lock and notes. Recheck the wheel digest on
   the final clean source, especially after README or package edits.
3. Keep the [publication order](NATIVE-0.9-111.md#release-decision).
   Verify the public wheel, catalogs and clean client installs before
   announcing plugin availability. This rehearsal covered local delivery.

[Cycle 113](NATIVE-0.9-113.md) checked handle and file selection
independently of release publication.
