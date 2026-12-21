# 0.9 cycle 103 · Doctor instruction scope

**A global Codex installation now passes the explicit user check.**
Removing the global instructions from the test configuration still
produced a warning pointing to the expected user file. No project
instruction file was needed. The default Codex check continues to
look in the project.

## Installed comparison

The [cycle 102 replay](NATIVE-0.9-102.md#replay-the-fresh-install)
ran against the previous and rebuilt wheels in separate fresh homes
on macOS arm64 with Python 3.12.13 and uv 0.11.6. Both installations
had the same dependency versions and fetched 67 parser binaries.
The [updated client](native102.py) also points CODEX_HOME to a second
directory with just a copy of the MCP configuration. The workspace
contains no Codex settings or instructions.

| Codex check | Cycle 102 | Cycle 103 |
| --- | --- | --- |
| doctor, no agent | All checks passed | All checks passed |
| doctor --agent codex | Two project warnings | Same two project warnings |
| Add --scope user with full global installation | Project AGENTS.md absent | Global AGENTS.md current |
| Add --scope user with config only | Project AGENTS.md absent | Global AGENTS.md absent in the override directory |

All commands exited zero. Missing optional guidance remains a warning.
Both user checks found the selected MCP entry. The config-only
directory still had no AGENTS.md after the probe. No files appeared
in the six-file workspace. Both MCP tools returned identical handles,
source checks and path outcomes across the two installations.

## Scope and setup

[Doctor](../../src/synapse/cli/doctor.py) selects the adapter's global
instruction target for explicit user scope. The existing resolver
honors the agent's environment overrides. The same read-only
freshness check handles managed blocks, dedicated files, missing
content and local edits. Unsupported global targets report that the
check is unsupported with status ok. With scope omitted, the MCP
entry follows the adapter default and instructions remain project
scoped.

[Setup](../../src/synapse/cli/main.py) passes the installed project
path to doctor. Each row below used another empty Codex home and a
disposable Python project, with outbound IP blocked.

| Setup option | Observed result |
| --- | --- |
| --scope user | User MCP entry, project AGENTS.md current |
| --instructions-output GUIDE.md | Project GUIDE.md current, no AGENTS.md |
| --no-instructions | No instruction file or instruction check, MCP installation completed |

The last two options previously reported missing project AGENTS.md
even after following the user's choice. A standalone doctor invocation
does not remember custom output paths. The
[installation guide](../../docs/installation.md) explains the defaults.

## Verification

The previous [development wheel](NATIVE-0.9-102.md#local-release-checks)
and the new wheel both report 0.8.0. The new SHA-256 is
`912ce09adba99b77bc139f764b3a7d78073ab8061a892f5d219d546cd2d8ef55`.
Only cli/doctor.py, cli/main.py and the wheel RECORD differed.

Repeat the [clean install](NATIVE-0.9-102.md#replay-the-fresh-install)
with the updated client. For the setup controls, run the following
inside that subshell with the same isolated launcher.

```sh
for opt in user custom skip; do
  mkdir "$b/$opt" "$b/$opt-config"
  cd "$b/$opt"
  cp "$b/project/demo.py" .
  case "$opt" in
    user) set -- --scope user ;;
    custom) set -- --instructions-output GUIDE.md ;;
    skip) set -- --no-instructions ;;
  esac
  isolated /usr/bin/env CODEX_HOME="$b/$opt-config" "$synapse" setup codex --offline --path . "$@" > "$b/final-$opt.log"
  isolated "$synapse" watch stop --workspace .
  grep -E 'Repository instructions|\] instructions:|complete' "$b/final-$opt.log"
  test ! -f "$b/$opt-config/AGENTS.md"
  case "$opt" in
    user) test -f "$b/user-config/config.toml"; grep -F "[ok] instructions: Project instructions current at $b/user/AGENTS.md" "$b/final-user.log" ;;
    custom) test ! -e AGENTS.md; grep -F "[ok] instructions: Project instructions current at $b/custom/GUIDE.md" "$b/final-custom.log" ;;
    skip) test ! -e AGENTS.md; if grep -F "] instructions:" "$b/final-skip.log"; then exit 1; fi ;;
  esac
done
```

The [doctor tests](../../tests/cli/test_doctor.py) cover missing,
current, stale and edited content, the Kiro frontmatter, an unsupported
Cursor target and setup overrides. The [setup tests](../../tests/cli/test_setup.py)
check both configuration scopes. Ruff, strict mypy and the lock
check passed. The Python 3.12 release suite passed 3,022 tests with
24 skipped and 93.32% coverage. The Python 3.14 CLI, MCP and
navigation research run passed 1,086 tests with 19 skipped. Both
runs emitted one AnyIO pytest deprecation warning.

The package version and MCP contract are unchanged. [Cycle 104](NATIVE-0.9-104.md)
rehearsed the release locally without publishing.
