# 0.9 cycle 105 · Project setup after upgrade

**The project setup blocker from [cycle 104](NATIVE-0.9-104.md#project-setup-conflict)
is resolved on macOS.** Repeating setup preserved the pinned MCP command,
both instruction files and the managed skill without force. The working
tree still targets 0.8.0. All 0.9.0 builds used disposable copies.

## Reproduction and decision

The original 0.8.0 installation pinned the tool environment's
`bin/python`. After `uv tool upgrade`, the 0.9.0 console script rendered
`bin/python3`. Both names referred to the same file. Running each with
`-I` produced identical `sys.prefix`, Synapse import path and package
version. Launching the saved command over stdio exposed both tools and
found `hello` in `demo.py`.

| Operation | Original candidate | Fixed candidate | Edited launch arguments |
| --- | --- | --- | --- |
| `setup codex --offline --path . --dry-run` | would install | unchanged | exit 2 |
| `mcp install codex --workspace . --dry-run` | exit 2 | unchanged | exit 2 |
| `setup codex --offline --path .` | exit 2 | unchanged | exit 2 |
| Setup through the saved interpreter | unchanged | unchanged | untested |

[Setup](../../src/synapse/cli/main.py) now previews the MCP merge before
grammar installation or indexing. The write reads the config again.
The [installer](../../src/synapse/cli/installer.py) keeps the exact
match fast path. For a differing managed TOML block it considers only
the sibling `python` or `python3` in the active virtual environment's
`bin` directory. Both names must identify the same file. The entire
rendered block and parsed server entry must match that alternative,
including any settings after the closing marker. The installer never
runs a command from the config to establish equivalence.

The exception excludes portable commands, explicitly selected Python
paths and unmanaged tables. A shared base interpreter across different
environments is insufficient. [Installer tests](../../tests/cli/test_installer.py)
cover both directions, separate environments, different binaries,
missing aliases, explicit overrides, arguments, roots, settings and
unmanaged entries. [Setup tests](../../tests/cli/test_setup.py) cover
preflight ordering, conflicts and a forced preview without writes.

## Versioned comparison

Use the [cycle 104 reproduction](NATIVE-0.9-104.md#reproduction) with
the rebuilt wheels. The [project arm](host104.sh) now requires both
previews and the actual setup to report unchanged. It compares all
nine files before and after the operations and runs the pinned
interpreter as a control. The original candidate predates these
assertions. The comparison used local wheel and parser fixtures,
isolated homes and outbound IP denial on macOS arm64.

- Project and user doctor checks found current instructions. Repeating
  global install and project setup preserved all nine files, including
  local notes and a personal skill file. The saved project command
  still returned the expected symbol over stdio.
- In the disposable fixture, changing `serve` to `other` reproduced
  a real conflict on all three CLI paths. Each preserved the edited
  bytes. After restoring the config, editing both instruction blocks
  produced separate project and global warnings. Setup and install
  exited 2, leaving both edits intact.
- Fresh 0.9.0, 0.8.0 and upgraded 0.9.0 agreed on all 12 handles.
  Five paths were found. The TSX call inside JSX remained inconclusive.
  The two 0.9.0 installations matched on seven global agent files,
  refreshed Python source after a save and passed 11 doctor checks.
  The upgraded host initially saw the 0.8.0 watcher and finished with
  a new 0.9.0 watcher.

## Build and checks

The snapshot contained 1,121 tracked files and 97 untracked research
files before this report and handoff update. The disposable lock changed
only the root version. The local release workflow checks extracted
4,448 bytes of notes including the breaking change. The sdist contained
1,220 files including the generated notes and package metadata. All
272 wheel package files matched the source archive. Only
`cli/installer.py` and `cli/main.py` changed in the package since cycle 104.

- Python 3.12.13 versioned copy with dev dependencies, 3,033 passed,
  24 skipped, 93.36% coverage. Ruff checks, formatting and mypy passed.
- Python 3.14.4 working tree CLI and MCP suites, 750 passed, 19 skipped.
  Both runs reported the existing AnyIO pytest plugin deprecation warning.

## Remaining release work

[Cycle 106](NATIVE-0.9-106.md) reviewed
the intended release files and upgrade guidance. Rebuild from the
eventual release commit. Ubuntu and Windows CI, dependency audit,
live Codex and publication were outside this local run. Optional
analyzers were disabled in the host comparison. Keep the
[existing limits](NATIVE-0.9-102.md#five-optional-integrations) explicit.
