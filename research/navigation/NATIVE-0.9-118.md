# 0.9 cycle 118 · Multi-project upgrade

**Restarting both MCP clients can still leave an older shared watcher
running.** The [published 0.8.0 wheel](https://pypi.org/project/locker-room-tools-synapse-mcp/0.8.0/#files)
and the [cycle 117 candidate](NATIVE-0.9-117.md) reproduced the
[multi-project conflict](NATIVE-0.9-116.md#installed-results).
Stopping each workspace through the CLI allowed both projects to
upgrade without deleting their indexes or signalling the shared PID.

## Installed checks

The [replay](native118.py) used two Python projects on macOS arm64 with
separate installation directories and one private data root per arm.
Both wheels ran under Python 3.14.4. The workspace paths, files and
indexes stayed in place across the change. Neither project was trusted.
Each stdio server advertised exactly `synapse_orient` and `synapse_inspect`.

| Observation | Both old clients open | Both old clients closed before startup |
| --- | --- | --- |
| Old shared PID, distinct session IDs | Confirmed | Still present after closing both clients |
| First 0.9 startup on the left | Refused before initialization, exit 2 | Same refusal |
| Right project | Original session served an edit | Original session remained active |
| Both projects after CLI stops and restart | First inspect with each old handle returned current source | Same result |
| Editing each project again | Both refreshed under one new PID | Both refreshed under one new PID |

The new server stopped the left session. The old host rejected
registration while the right project was active. Both indexes retained
their original fingerprints at that point. After recovery both
fingerprints matched the new runtime and SQLite integrity checks passed.
In the rolling arm, both old servers tried to inspect the upgraded
workspaces. Both reported writer 44 versus 43. The new PID and session
IDs survived both attempts and the next edits.

This checks normal navigation with different installed versions.
It does not cover an explicit administrative stop by an old CLI,
an in-place replacement of a running environment, or Windows watchers.

## User recovery

Close the clients using Synapse. With the updated CLI and the same
data directory, run `synapse watch stop --workspace PATH` for every
active project, then reopen the clients. The command also succeeded
for the already stopped left workspace. A shared process exits after
its last session. Avoid killing it or removing the cache.
The [upgrade guide](../../docs/installation.md#upgrading-from-080)
and changelog now include these steps.

## Replay

Set `OLD` to the published wheel, `NEW` to the candidate wheel and
`box` to a new directory outside the checkout. Use the same offline
uv cache and installed grammars as the [previous replay](NATIVE-0.9-117.md#replay).
The [launcher](host91.sh) blocks outbound IP and access to the
checkout, isolates the home and installs both versions offline.

```sh
mkdir -p "$box/inputs/wheels" "$box/inputs/previous" "$box/research/navigation"
cp "$OLD" "$box/inputs/previous/"
cp "$NEW" "$box/inputs/wheels/"
uv pip install --offline --link-mode=copy --target "$box/resolved" --python .venv/bin/python "$NEW"
cp -R "$(.venv/bin/python -c 'from tree_sitter_language_pack import cache_dir; print(cache_dir())')" "$box/inputs/grammars"
.venv/bin/python -I research/navigation/pack91.py prepare "$box"
cp research/navigation/native9[34].py "$box/research/navigation/"
sh research/navigation/host91.sh "$box" upgrade native118
.venv/bin/python -I research/navigation/pack91.py check "$box"
```

The driver verifies the published wheel digest. The input inventory
contained the two wheels, 35 dependencies and 67 grammar files.

## Public release decision

**Hold the public tag.** The two-project recovery works and the
candidate is ready for integration. The remaining work is release
engineering. Further languages, new agent experiments and additional
plugin clients can stay on the [roadmap](../ROADMAP.md).

The checkout still points at `7e2f74c`, the cycle 63 checkpoint.
At the start of this check, 69 tracked changes and 132 new files were
outside that commit. The count excludes the new driver and report.
GitHub returned no push or pull request runs for that SHA. The
[main revision](https://github.com/Locker-Room-Tools/synapse/commit/b3d67c473e400ce8f51a5de3833ef9b69a6931e0)
had successful CI and site runs. Those runs cover a different tree.
The development checkout still declares 0.8.0. All version changes,
builds and integration tests used disposable copies.

### Integration rehearsal

A dry merge of the complete development snapshot with `b3d67c4`
found one conflict in `CHANGELOG.md`. Both sides added notes under
Unreleased. Keep the 0.9 upgrade, feature and fix sections and the
incoming site and CLI changes. README and CLI help merged automatically.
Both affect the wheel. The [release workflow](../../.github/workflows/release.yml)
checks its SHA-256 against the [plugin pin](../../plugins/synapse/requirements.txt)
before publication.

| Wheel | SHA-256 |
| --- | --- |
| Published 0.8.0 | `5328467f2f7d8c6bf334f9b213fdc1f7cccab58d2046aa4d5e3786081c34a143` |
| Branch 0.9.0 rehearsal, plugin 0.9.6 | `4b0b70e69c7a1d447e1c020915fe02f35fee57e152c1abf58154e4a0fb7c7c8a` |
| Integration rehearsal with main | `6f976cb704c0a5ad9f6623fb6c4d763f8b0c00129e86fd25c04f52c2b60900e9` |

The wheel comparison found changes to `synapse/cli/main.py`, METADATA
and RECORD. The unmodified 0.9.6 pin failed the release workflow's
hash check on the combined tree. The incoming README contributes
to METADATA. A digest computed before integration cannot protect
the final distribution. The development bundle stays on its matching
0.9.6 pin until the project actually integrates main.

### Local evidence

- The branch release rehearsal used Python 3.12.13 with the dev extra.
  All 3,061 executed tests passed, with 24 skips and one warning.
  Coverage reached 93.41% against the 85% floor. Ruff, formatting and
  mypy passed. The driver also passed strict mypy with the source path.
- The [cycle 112 matrix](NATIVE-0.9-112.md#test-matrix) predates the
  latest Go and watcher changes. Its other Python versions cannot
  stand in for the final commit.
- Both [native clients](clients111.py) discovered exactly the two
  tools in isolated profiles on macOS with plugin 0.9.6. Codex
  0.177.4 warned about optional PATH aliases under a temporary home.
  Claude Code 2.1.337 connected. No model request was sent. The
  initial offline bootstrap lacked the PyPI cache entry for 0.8.0.
  Repeating with network access for installation passed, including
  the separate empty-cache offline reuse check.
- In the temporary integration tree, keeping both sets of notes,
  repinning the wheel and setting both manifests to 0.9.7 made the
  release pin check pass after rebuilding. The digest stayed the same.
  Actionlint, Ruff, formatting and 31 CLI and plugin tests passed there.
  The full suite and the two native client checks above used the
  branch candidate. The rehearsal did not change the live manifests.
- A fresh branch wheel install passed the CLI previews and dependency
  check, verified 68 grammars and indexed 661 files with 13,835 symbols.
  The source archive and RECORD were checked again with the final notes.
  A local pip-audit run against the locked dev and events environment
  reported no known vulnerabilities in audited dependencies. It skipped
  the editable project itself. The initial offline cache lacked an audit
  dependency, so the check ran with registry access.

### Before tagging

1. Review the intended additions, integrate main and reconcile notes.
   Set version 0.9.0, regenerate the lock and extract notes in the
   actual release tree. Rebuild the final wheel and sdist. Use the
   resulting wheel digest and update both plugin versions together.
   Recheck that the wheel is unchanged by the pin update.
2. Run the [release checklist](../../.agents/skills/release/SKILL.md)
   on that exact source. Require [CI](../../.github/workflows/ci.yml)
   for Ubuntu on Python 3.12–3.14, the Windows shards, dependency audit,
   package and native Codex and Claude Code checks. Include the site
   checks from main for the changed documentation. Confirm the final
   reviewed commit is the one being tagged.
3. At assessment time the public 0.9.0 package endpoint returned 404.
   After the tag workflow publishes, verify the public wheel digest and
   the GitHub release. Exercise fresh plugin installs through both public
   catalogs before announcing them. Local package constraints cannot
   exercise the public download path.

[Cycle 119](NATIVE-0.9-119.md) covers the integration rehearsal. No remote branch, tag or release was created.
