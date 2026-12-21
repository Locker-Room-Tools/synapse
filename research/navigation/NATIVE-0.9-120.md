# 0.9 cycle 120 · Release pull request

[PR #76](https://github.com/Locker-Room-Tools/synapse/pull/76) targets
main at `b3d67c4`. Before pushing, all 1,304 files matched the
[cycle 119 inventory](NATIVE-0.9-119.md). No tag or package was published.

## Platform findings

The [initial run](https://github.com/Locker-Room-Tools/synapse/actions/runs/50918031162)
exposed differences between the local rehearsal and the hosted runners.

- Windows converted LF to CRLF in the instruction link fixture. Writing
  the fixture as bytes keeps the assertion sensitive to any change in
  the linked file, including its line endings.
- Path tests expected caller excerpts on every OS. The core and MCP
  checks now require a found path with hops, excerpts on POSIX and an
  empty source list with `unsupported-platform` on every Windows hop.
  Superseded generations still have to discard all evidence.
- The Ubuntu plugin check sent three messages and closed stdin without
  waiting for either reply. The baseline server processed `tools/list`
  but its reply was missing. The [launcher check](plugin110.py) now
  waits for initialization before listing tools and keeps the pipe open
  through the reply. The 270-second deadline still bounds the exchange.
- The temporary Windows profile lacked a usable grammar cache.
  The launcher and both native clients now share a private profile with
  explicit local application data and grammar cache paths.

## Verification

The macOS replay used prepared grammars and Python 3.12.13. All 52
targeted tests passed. Ruff and mypy passed. Both clients listed both
tools and the candidate wheel matched the release pin.

In the [second run](https://github.com/Locker-Room-Tools/synapse/actions/runs/50918675639),
Codex 0.177.4 and Claude Code 2.1.337 each listed both tools on
Ubuntu and Windows after the 0.8.0 upgrade, clean installation and
offline reuse checks. The Windows CLI and MCP group passed 754 tests
and the navigation group passed 320. The [site build](https://github.com/Locker-Room-Tools/synapse/actions/runs/50918675637)
passed all ten tests.

The [PR checks](https://github.com/Locker-Room-Tools/synapse/pull/76/checks)
cover Ubuntu on Python 3.12–3.14, seven Windows test groups, the
dependency audit, wheel installation, plugin discovery and the website
build. Deployment is excluded on pull requests. Confirm the results on
the final head before merging.

Three pre-existing Dependabot alerts (26–28) concern `css-what` 7.0.0
in the website lockfile. Track the site dependency upgrade separately.
The Python dependency audit does not cover npm packages.

## Next step

[Cycle 121](../NEXT.md#09-cycle-121--public-release) covers the release
decision. The local plugin test uses a wheel constraint. Verify the
public wheel and both catalogs after publication.
