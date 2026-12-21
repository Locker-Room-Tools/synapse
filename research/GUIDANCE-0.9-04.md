# 0.9 cycle 4 · Guidance delivery and safe upgrades

**Decision.** Keep the v0.8.0 guidance text and both default MCP tools.
Protect edits during explicit installs and removals. Do not refresh
copied guidance from the package updater. Test one inspect description
change in [cycle 5](benchmarks/GUIDANCE05.md).
The [track 9 plan](AGENT_GUIDANCE.md) covers the other experiments.

## Historical files

The [replay](benchmarks/guidance04.py) exported each tag's source into
a temporary directory. A separate process loaded its adapter code and
created files under a fresh home and repository per agent. Switching
back to the worktree simulated changing the installed package. The
test did not invoke an updater. Each check used the adapter helpers
with their default paths, independently of MCP configuration.

| Copy | Supported | Unsupported | Current from 0.7.0 | Stale from 0.7.0 | Current from 0.8.0 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Global instructions | 16 | 6 | 16 | 0 | 16 |
| Project instructions | 21 | 1 | 0 | 21 | 21 |
| Global skill | 20 | 2 | 0 | 20 | 20 |
| Project skill | 17 | 5 | 0 | 17 | 17 |
| Total | 74 | 14 | 16 | 58 | 74 |

Each supported cell counts one adapter and scope. Several agents
can share one physical file. The replay prints individual results in
the order above. For v0.7.0 the following groups give the full matrix.
C means current, S means stale and a dash means unsupported. Every
supported v0.8.0 cell was current.

| Adapters | Global | Project | Global skill | Project skill |
| --- | --- | --- | --- | --- |
| claude-code, gemini, copilot, windsurf, cline, kiro, qwen, kimi, droid, crush, amp, zed, antigravity, goose | C | S | S | S |
| codex, opencode | C | S | S | – |
| hermes | – | S | S | – |
| cursor, roo | – | S | S | S |
| continue | – | S | – | – |
| openclaw | – | – | S | – |
| copilot-vscode | – | S | – | S |

Hermes, Windsurf, Goose and OpenClaw have no project MCP target.
A project asset in the registry does not make `setup` available.
The [installation matrix](../docs/installation.md#supported-agents)
lists paths. Cursor's project rule and two skills were tested on
disk. Actual delivery in Cursor remains unknown.

Dry runs preserved file bytes and modification times. An explicit
refresh converged in one pass. A second install reported current
guidance and left bytes and modification times unchanged. A separate
v0.5.0 Codex fixture upgraded both marked instruction blocks and the
marker-only global skill. The [original Codex rehearsal](AGENT_GUIDANCE.md#installation-detection-and-safe-refresh)
also showed that global reinstall leaves project instructions stale.
Restarting a client alone still exposes whatever text is on disk.

## Ownership and compatibility

The v0.8.0 Codex reinstall lost a paragraph inside a recognized section.
Kiro global install replaced an unrelated steering file without explicit
force. Both failures are now covered by [CLI tests](../tests/cli/test_global_install.py).

| State | Read-only evidence | Install and removal behavior |
| --- | --- | --- |
| Unsupported or skipped | Missing registry target or opt-out | Skip. A missing file alone cannot distinguish an opt-out. |
| Absent | No target at the resolved path | Preview creation. Removal does nothing. |
| Unmanaged | User text without a block or a skill without trusted ownership | Append in shared files. Preserve dedicated files and skills unless explicitly adopted. |
| Current | Recognized rendering, including dedicated frontmatter, or matching manifest and desired hashes | Reapplying the same adapter is a no-op. A shared block can switch its doctor command to another registered adapter. |
| Stale | Known prior rendering or intact older skill bundle | Preview update. Refresh only the requested scope. |
| Modified | Unknown section text, extra notes, changed frontmatter or mismatched hashes | Preserve on removal. Stop install by default. Review dedicated files and skills before any explicit force. |
| Ambiguous | Conflicting headings, broken marker pairs or unsafe instruction file links | Keep the file and require manual review. |

The [instruction helper](../src/synapse/cli/adapters/instructions.py)
checks normalized line endings and known release templates. Heading
boundaries locate candidates. Text outside a replacement stays intact.
Uninstall removes the block and its separator. Unknown historical
variants can require manual migration. Even explicit force cannot
replace an unverified section in a shared file. For a dedicated rule
file, explicit force still permits replacement. Removing implicit
global force deliberately changes Kiro and Cline compatibility.

The [skill installer](../src/synapse/cli/adapters/skills.py) checks
manifest hashes or pinned v0.5.0 hashes for legacy files. It validates
destinations during preview and before removal. A legacy marker alone
cannot authorize deletion. Local manifests are trusted metadata, not
signed release attestations. These checks assume stable local paths.
They do not protect against a concurrent writer swapping a file.

Project setup now checks selected guidance before indexing or writing
configuration. Doctor reports freshness of the default project
instruction path. The matrix above is an offline experiment. Doctor
does not scan every scope, and uninstall can still remove other
selected assets while preserving an edited section. Use
`--keep-instructions` when another agent needs a shared block.

## What reached the client

Codex CLI 0.177.4 rendered a fixed request via `codex debug prompt-input`
in an isolated trusted Git fixture with a local MCP entry. Each row
used a fresh process. For each text part, replace the temporary home
with `/fixture/home`, count `o200k_base` tokens, subtract the request
text and compare with the empty configuration of guidance files.
The deltas include client wrappers. Two full replays agreed.

| Installed guidance | Observed in rendered input | Extra text tokens |
| --- | --- | ---: |
| Neither snippet, no skill | No Synapse guidance text | 0 |
| Project only | Project once | 662 |
| Global only | Global once | 386 |
| Both | Both once | 1,039 |
| Global and stale project | Global and v0.7.0 project once | 969 |
| Both and global skill | Both and one catalog entry | 1,075 |
| Same files after restart | Same | 1,075 |
| Explicit skill mention | Same after subtracting prompt | 1,075 |

No full workflow body appeared in this debug view. An agent could
still load it later. The probe did not show either MCP tool name or
the server instructions in the configuration-only control. Their
delivery in live Codex sessions, warm session caching and billed tokens
remain unknown. No solver ran.

A separate local stdio client received the server instructions at
initialization and identical two-tool listings twice in one session.
The schema-only projection cost **743** tokens. The existing gateway's
serialized instructions and schemas cost **1,394** before the question.
Do not add these to the Codex deltas. For the next A/C comparison
hold delivery fixed in the gateway and charge the actual serialized
setup in each arm. These measurements establish no behavioral saving.

## Reproduce

From the worktree with local release tags, the dev environment, Codex
CLI and cached tiktoken 0.14.0 and vocabulary, run

```sh
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.benchmarks.guidance04
.venv/bin/python -m pytest -q tests/cli
```

Measured on macOS, Python 3.14.4. The replay emits status counts and
token deltas only. No prompts, user configuration or fixture files
are retained. The source of the two snippets, skill and MCP text
still matches v0.8.0 at `99a123c`.
