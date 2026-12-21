# Security Policy

## Supported versions

Synapse is pre-1.0. Only the latest released version on the current `0.x` line receives
security fixes. Upgrade before reporting an issue if you are on an older release.

## Reporting a vulnerability

Report privately — do not open a public issue.

Use [GitHub Security Advisories](https://github.com/Locker-Room-Tools/synapse/security/advisories/new)
("Report a vulnerability" on the repository's Security tab). If you cannot use that, email
<dskrl@outlook.com>.

Please include the Synapse version, your OS and Python version, and the smallest
reproduction you can manage. Expect an initial response within a week.

## Threat model

Synapse indexes source code on the machine it runs on, so the boundaries worth attacking
are narrow and worth stating explicitly:

- **Local-first.** Source code stays local. Indexing, watch, queries and MCP
  tool execution never check the network. Missing parsers produce a setup error.
- **Downloads and updates.** Grammar installation fetches parser binaries.
  Explicit update checks and separately authorized automatic checks request
  public release metadata from PyPI without sending workspace information.
  Background mode allows the CLI to start an isolated update helper on MCP
  launch. It runs outside the server and can only report a version. Upgrading
  with uv through the direct CLI requires interactive confirmation.
- **Plugin setup.** Installing a trusted plugin authorizes its launcher to
  prepare a shared environment under `~/.local/share/synapse/plugin-runtimes`.
  Before serving requests, uv may download managed Python, the SHA-256
  pinned Synapse wheel and wheel dependencies. Missing grammars may also
  be downloaded. The launcher checks a local file digest on reuse. This
  detects changes to an environment under normal user control. An actor
  able to replace both the files and their receipt can bypass this check.
  The pin covers the Synapse wheel. Python, dependencies and grammars
  rely on their respective installers and upstream sources.
- **Cleanup.** Global background cleanup requires opt-in. It can remove inactive
  SQLite indexes across workspaces. It never deletes working files.
- **Local data.** The SQLite index, watch state, and logs live under the workspace data
  directory and the user config directory. Managed Python, parser caches
  and plugin environments have separate user-level storage.
- **Untrusted input.** Indexed source files, `.synapse/config.json`, and MCP tool arguments
  are all untrusted input. Path traversal, writes outside the workspace, and code execution
  from parsing a file are in scope.

When reporting, say which of those boundaries your finding crosses — it makes triage much
faster.

Out of scope: vulnerabilities in tree-sitter grammars themselves (report those upstream),
and anything that requires an attacker to already have local code-execution as your user.
