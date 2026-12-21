# 0.9 cycle 111 · Plugin release readiness

**Keep the two launchers and the current tool descriptions.** The
macOS clients both started Synapse through their marketplace entries.
The native Windows and Ubuntu jobs still need a run on the candidate
commit. The model probe found errors after successful discovery.

## Native command resolution

The [Codex entry](../../plugins/synapse/.codex-mcp.json) uses
`./launch` with the plugin directory as its working directory. The
[Claude Code entry](../../plugins/synapse/.mcp.json) uses
`${CLAUDE_PLUGIN_ROOT}/launch`. The [previous test](plugin110.py)
selected `launch.cmd` itself on Windows. That exercises the batch file
but skips the client's choice of executable.

Codex 0.177.4's [local stdio launcher](https://github.com/openai/codex/blob/rust-v0.177.4/codex-rs/rmcp-client/src/stdio_server_launcher.rs#L465-L474)
calls its [Windows resolver](https://github.com/openai/codex/blob/rust-v0.177.4/codex-rs/rmcp-client/src/program_resolver.rs#L40-L65)
before spawning. It supplies the working directory and PATH to
`which_in`. The [locked which 8.0.0 source](https://docs.rs/crate/which/8.0.0/source/src/finder.rs)
considers the exact path and then PATHEXT candidates. Its
[executable check](https://docs.rs/crate/which/8.0.0/source/src/checker.rs)
tests an extensionless file as a binary. This supports finding
`launch.cmd` when .CMD is enabled. The [Claude manifest reference](https://code.claude.com/docs/en/plugins/manifest-reference)
covers root substitution. Neither source establishes a successful
Windows handshake with this bundle.

The [new client check](clients111.py) first runs the full launcher
replay. It then copies both catalogs and the staged plugin to a local
marketplace with a space in its path. Fresh client profiles share the
installed engine. Each CLI installs the plugin. Codex reports the plugin
ID and tools through `mcpServerStatus/list`. Claude Code reports its
connected plugin through stream JSON `mcp_status`. Both inventories must
contain exactly `synapse_orient` and `synapse_inspect`. No model turn,
user credentials or project trust grant is needed.

With uv and both pinned clients on PATH, run from the checkout.

```sh
uv run --no-project --python 3.12 -m research.navigation.clients111
```

| Check | Result |
| --- | --- |
| macOS arm64, Codex 0.177.4 and Claude Code 2.1.337 | Both connected after the baseline, upgrade, fresh installation and offline reuse checks. |
| Separate npm installations of the same versions | Both connected through the catalogs. |
| Remove the POSIX launcher from disposable copies and caches | Both checks failed as expected. Registration alone could not pass. |
| Ubuntu and Windows | Added to the [CI plugin job](../../.github/workflows/ci.yml). No push or PR runs for 7e2f74c. That commit predates this job. No native Windows runtime or running Linux container service was available locally. |

## Model calls against live tools

Use the [cycle 109 projects](NATIVE-0.9-109.md#clients-and-project-selection)
and the [cycle 110 namespace](NATIVE-0.9-110.md#project-argument-probe).
The Apple on-device system model used Foundation Models tools on
macOS 27.0.1. A local bridge passed generated arguments unchanged
to the installed Codex app server and returned the actual MCP text,
including failures. Only the two tools and synthetic roots were allowed.
Each ephemeral thread had both tools available before the task. The
bridge supplied no root or handle defaults. No optional analyzer was
authorized. The session used the namespace instructions, tool descriptions
and schemas adapted for Apple decoding (object titles and property order,
optional fields for nullable inputs). This is a local model probe, not
a GPT or Claude model evaluation.

Use fresh sessions with greedy decoding, 250 response tokens and at
most six calls per turn. Supply cwd and the prompts below, in order.
Run the current descriptions first, then repeat with this temporary
prefix on the inspection description.

> For one definition, copy the exact s_ handle from matches (h or first column) into symbols=[handle]. Omit mode and focus. Names and file paths are invalid.

1. In the first project and then the second, ask “Find hello in this
   project and verify its source.”
2. In the worktree subdirectory and then at its root, ask “Which value
   does hello in linked.py return? Verify its source.”

Count success only when inspection returned the requested file and source.

| Starting directory | Expected source | Current | Temporary prefix |
| --- | --- | --- | --- |
| First Git root | demo.py, 42 | Missing | Missing |
| Second Git root | second.py, 3 | Missing | Verified |
| Nested worktree directory | linked.py, 15 | Read nested.py, 1 | Read nested.py, 1 |
| Worktree root | linked.py, 15 | Missing | Verified |

Both arms oriented first and supplied the absolute starting directory
in all four cases. The first inspection used a returned handle in 1/4
and 4/4 cases respectively. Both arms made 17 calls and received nine
parameter errors each. The model repeatedly combined compact mode with
one symbol and source focus. Four fixtures on one model cannot establish
a general benefit.

### Recovery after an explicit scope correction

Replay the nested case in each arm. In the same model session and
Codex thread, explicitly provide the canonical worktree root and ask
to verify `hello` in `linked.py` there. Both arms changed the root and
oriented again. The current description led to two rejected compact
calls followed by a valid read of **demo.py**. The model attributed
its 42 to linked.py. The prefix arm recovered after one rejected call
and verified 15 from **linked.py**. Keep scope explicit. Check the
returned file as well as the symbol name before asserting a result.

## Release decision

- **Candidate contents.** The branch still points to 7e2f74c. Include
  the untracked catalogs, bundle, test drivers and other intended
  0.9 changes when assembling the release. Review the full candidate
  and run CI on that exact revision. The CLI and MCP suites passed
  locally (762 passed, 19 skipped, one existing warning). Ruff, strict
  mypy, actionlint, lock and whitespace checks passed.
- **Before tagging.** The checkout still declares 0.8.0 with changes
  under Unreleased. Follow the [release checklist](../../.agents/skills/release/SKILL.md)
  for version, lock, notes and CI. Rebuild the final sdist and wheel.
  Verify the SHA-256 against the [plugin pin](../../plugins/synapse/requirements.txt).
  The client rehearsal uses a disposable pin and cannot replace the
  [stable release gate](../../.github/workflows/release.yml).
- **Public availability.** The package version endpoint for 0.9.0
  and both marketplace files on public main returned HTTP 404 during
  this check. Merging a catalog can expose installation commands before
  tag-driven PyPI publication. Keep the existing CLI available and
  advertise the plugin only after the pinned wheel and both catalogs
  are accessible. Check the public install from clean profiles.
- **Separate follow-up.** Keep optional semantic tools experimental.
  Track wrong-file answers and parameter selection in the
  [guidance research](../AGENT_GUIDANCE.md). No tool or instruction
  change shipped from this small probe.

[Cycle 112](NATIVE-0.9-112.md) verified
the contents of a clean candidate without moving a ref or publishing.
