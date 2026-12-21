# 0.9 cycle 121 · Release documentation

[PR #76](https://github.com/Locker-Room-Tools/synapse/pull/76) now
includes the final documentation pass. The [release notes](../../CHANGELOG.md)
lead with upgrade steps, highlight the change to global instruction
replacement and group verified path behavior by language.

## Installation

The homepage and [Quick start](../../docs/index.md) use the same install
options. Plugin buttons appear once the published release list contains
stable 0.9.0. Each plugin selection carries over to the guide and hides
the direct CLI registration step. The [installation guide](../../docs/installation.md)
covers switching clients, first connection, upgrades and recovery.
The verified path instructions keep their experimental status and retain
the old fragment identifiers for links from earlier reports.

## Checks

- Node 24, 25 published releases. Static checks and all ten site tests
  passed. The CLI options remained available without plugin buttons.
- A temporary release list with 0.9.0 added passed the same tests.
  The generated commands matched the installation guide.
- Chromium at 390 and 1,280 pixels. Checked the four install choices,
  deep links, CLI registration visibility, release text and legacy anchors.
- Recheck the [PR jobs](https://github.com/Locker-Room-Tools/synapse/pull/76/checks)
  on the latest revision. The simulated release uses local input only.

[Cycle 122](../NEXT.md#09-cycle-122--public-release) covers the release
decision and public verification. No tag or package was published here.
