# 0.9 cycle 109 · Plugin release checks

**Both plugins can navigate a project once connected.** Codex needs
an absolute root on each call. Its first model request can precede
server readiness. Claude Code kept the project directory. Keep the
[direct installation](../../docs/installation.md#global-install)
available for managed instructions and the Claude Code shell hook.

## Clients and project selection

On macOS arm64, install plugin 0.9.2 in disposable profiles from the
unpacked 0.9.0 candidate using the [local catalogs](NATIVE-0.9-107.md).
Use a separate temporary Git project, a second root and a linked worktree
nested in the first. Block external IP traffic. Local HTTP fixtures
received requests from the clients and returned scripted responses.
These tests exercise client routing and tool availability. They cannot measure
whether a model chooses the right arguments on its own.

| Client | Check | Observed |
| --- | --- | --- |
| Codex CLI 0.177.4 | App server, both tools without a root | Both returned a specific request for absolute `workspace_path`. |
| Codex CLI 0.177.4 | App server, explicit project roots | Both tools worked. Only the exact host grant enabled backend evidence. |
| Claude Code 2.1.337 | Stream JSON after MCP connected, no path arguments | Both tools and the skill loaded. Orientation and inspection returned the expected sources in three distinct directories. |
| OpenCode 2.3.0 | Separate direct `synapse install opencode --offline`, CLI on PATH | Initial list empty. The same running server reported Synapse connected after two seconds and logged two tools. This check covered registration only. |

For Claude, use a Python function named `hello` with different return
values in each file. Request orientation and feed its handles to inspection.
The first project returned only `demo.py` (42), the second only
`second.py` (3). Starting in `wt/nested` returned the worktree's
`demo.py` (42), `linked.py` (15) and `nested/nested.py` (1).
An immediate request while MCP was pending had no Synapse tools.
Allow the connection to finish before checking the tool inventory.

## Cold and warm Codex requests

Run `codex exec --ephemeral` in the fixture against a loopback Responses
endpoint. Use a disposable home, cached managed Python 3.12 and grammars.
The plugin's uv process did not inherit `UV_FIND_LINKS` or `UV_OFFLINE`
from Codex. For this unpublished wheel only, a temporary uv wrapper
supplied the local wheel directory and disabled indexes and networking.
Do not count attempts without that fixture as startup measurements.

For each pair remove the runtime from the disposable profile, keep the
client running for three seconds after the first request by delaying the
fixture response, check the installed receipt, then run again. Compare
the first request body in each process.

| First model request | Plugin skill listed | Synapse tool namespace with path instruction |
| --- | ---: | ---: |
| Runtime absent at launch | 3/3 | 0/3 |
| Runtime installed | 3/3 | 3/3 |

The namespace description began with the instruction to pass the
absolute project root on every call. Five additional consecutive warm
requests showed the instruction too. One earlier warm probe lacked
the namespace. Registration and skill discovery alone are insufficient.
These observations do not establish a fixed delay or a production rate.

## Path evidence

Follow the [Codex thread protocol](NATIVE-0.9-108.md) with the
[language fixtures](native91.py). For each pair, start the host with
one canonical root in `SYNAPSE_TRUSTED_WORKSPACE`, test both projects
and reverse the grant in a fresh process. Check source first, then
`mode="path"` with `focus="source"`. Retry pending generations.
The following results came from actual plugin calls with the optional
tools staged separately.

| Codex fixture | Trusted provider and verified hop | Other root, structural only |
| --- | --- | --- |
| Python Start → Leaf | Pyright 1.1.414 | Found |
| TSX render → blue in a separate TS file | TypeScript 6.0.3 | Not found |
| Rust run → choose | rust-analyzer 1.92.0 with the library below | Found |
| C# Start → Leaf using a static import | Roslyn 5.9.0 | Not found |

Claude Code reproduced both TSX outcomes without path arguments.
[Cycle 108](NATIVE-0.9-108.md) covered Go and a saved edit in Codex.
A structural miss leaves the call unresolved. A structural hit alone
does not demonstrate that a backend ran.

### Rust on macOS

Use real decoder files in the [managed layout](../../docs/installation.md#optional-tool-directories).
A linked decoder directory failed selection as intended. With regular
files, passing the toolchain library directory in `DYLD_LIBRARY_PATH`
to Codex still produced structural evidence. The standalone analyzer
without that directory reported a missing `librustc_driver` and tried
`../lib` relative to the binary. Staging the matching dylib from the
Rust 1.92.0 sysroot under `managed/rust/lib/` in this disposable home
yielded a verified hop without the variable. This location is shared
between slots. Check version compatibility and packaging before adopting
it for upgrades. The test did not change client environment forwarding.

## Packaging and limits

The wheel rebuilt from the staged sdist matched the
[release pin](../../plugins/synapse/requirements.txt) and passed the
release inventory check (135 queries, nine adapter files, one skill).
In a new home with cached parsers, run a copy of the launcher from a
directory with spaces against local wheels. Set the copy's minimum
to the pinned 0.8.0 wheel, then restore the candidate pin. Both launches
completed MCP initialization and listed exactly the two default tools.
Repeat with a new uv cache and no wheels, then restore the older minimum.
Both starts succeeded and preserved the 0.9.0 receipt. This tests the
runtime transition with a synthetic older plugin, complementing the
[client catalog upgrade](NATIVE-0.9-107.md).

CLI and MCP tests passed (762 passed, 19 skipped, one existing warning).
Ruff, formatting, mypy and Git whitespace checks passed. Package metadata,
lockfile and repository refs stayed unchanged. No public install, live
model, Ubuntu or Windows run was performed. Keep those checks open for
[cycle 110](NATIVE-0.9-110.md).
